"""Agent foundations: MCP tool client (allow-listed), A2A client, and the base
agent that adds telemetry (agent.run spans, sh.agent.* metrics), output
guardrails and audit logging to every agent."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

import httpx
from opentelemetry.trace import SpanKind

from agents.guardrails import DISCLAIMER, SAFE_REDIRECTS, TOOL_ALLOWLIST, check_output
from common.auth import service_token
from common.config import agent_url, env_float, service_url
from common.context import get_correlation_id, token_var
from common.errors import AppError
from common.http import _TRANSPORT
from common.logging import log_event
from common.telemetry import inc, inject_headers, observe, span


@dataclass
class Caller:
    sub: str
    role: str
    token: str
    patient_id: str | None = None
    doctor_id: str | None = None

    @classmethod
    def service(cls, name: str = "agents") -> "Caller":
        return cls(sub=name, role="service", token=service_token(name))


@dataclass
class AgentResult:
    reply: str
    data: dict = field(default_factory=dict)
    citations: list = field(default_factory=list)
    proposed_action: dict | None = None   # L2: needs human approval
    memory: dict | None = None            # short-term conversation state
    escalate: bool = False
    ai_generated: bool = True
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict:
        return self.__dict__.copy()


TOOL_SERVER = {}


def _server_for(tool: str) -> str:
    if not TOOL_SERVER:
        from agents.mcp_servers.server import TOOLS

        TOOL_SERVER.update({n: t["server"] for n, t in TOOLS.items()})
    return TOOL_SERVER[tool]


class ToolClient:
    """Calls MCP tools over JSON-RPC with the caller's identity; enforces the agent's allow-list."""

    def __init__(self, agent: str, caller: Caller):
        self.agent, self.caller = agent, caller

    def call(self, tool: str, **arguments):
        if tool not in TOOL_ALLOWLIST.get(self.agent, set()):
            inc("sh.agent.guardrail_blocks", agent=self.agent, rule="tool_not_allowed")
            raise AppError("GUARDRAIL_BLOCKED", f"Tool {tool} is not allowed for {self.agent}")
        server = _server_for(tool)
        started = time.perf_counter()
        with span("tool.call", kind=SpanKind.CLIENT, tool=tool, agent=self.agent, server=server) as s:
            headers = inject_headers({"authorization": f"Bearer {self.caller.token}",
                                      "x-correlation-id": get_correlation_id()})
            body = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments}}
            try:
                with httpx.Client(transport=_TRANSPORT["transport"], timeout=env_float("TOOL_TIMEOUT_SECONDS", 15)) as c:
                    resp = c.post(f"{service_url('mcp')}/mcp/{server}", json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise AppError("DEP_UNAVAILABLE", "tool server unavailable") from exc
            result = resp.json().get("result") or {}
            s.set_attribute("status", "error" if result.get("isError") else "ok")
            s.set_attribute("duration_ms", round((time.perf_counter() - started) * 1000, 1))
        if resp.status_code >= 400 or "error" in resp.json():
            raise AppError("DEP_UNAVAILABLE", f"tool {tool} failed")
        if result.get("isError"):
            err = result.get("structuredContent", {})
            raise AppError(err.get("code", "INTERNAL"), err.get("message", "tool error"), status=err.get("status"))
        return result.get("structuredContent")


class BaseAgent:
    name = "base"
    description = ""
    autonomy = "L1"
    skills: list[str] = []

    def card(self) -> dict:
        """A2A agent card."""
        return {"name": self.name, "description": self.description, "version": "1.0",
                "url": f"{agent_url(self.name)}/a2a/{self.name}", "capabilities": {"streaming": False},
                "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
                "skills": [{"id": s, "name": s} for s in self.skills],
                "x-autonomy": self.autonomy, "x-tools": sorted(TOOL_ALLOWLIST.get(self.name, []))}

    def handle(self, request: dict, caller: Caller, tools: ToolClient) -> AgentResult:  # pragma: no cover
        raise NotImplementedError

    def run(self, request: dict, caller: Caller) -> dict:
        started = time.perf_counter()
        status = "ok"
        with span("agent.run", agent=self.name, intent=request.get("intent", "default"), role=caller.role) as s:
            token = token_var.set(caller.token)
            try:
                result = self.handle(request, caller, ToolClient(self.name, caller))
                guard = check_output(result.reply, self.name, allowed_patient=caller.patient_id
                                     if caller.role == "patient" else None)
                if guard.blocked:
                    status = "blocked"
                    result = AgentResult(reply=SAFE_REDIRECTS[guard.rule], data={"blocked_rule": guard.rule})
            except AppError as exc:
                status = "blocked" if exc.code == "GUARDRAIL_BLOCKED" else "failed"
                log_event("agent.failed", level="WARNING", agent=self.name, error_code=exc.code)
                result = AgentResult(reply=_friendly(exc), data={"error_code": exc.code})
            except Exception as exc:
                status = "failed"
                log_event("agent.failed", level="ERROR", agent=self.name, error_code="INTERNAL", exc_info=exc)
                result = AgentResult(reply="Sorry, something went wrong. A member of staff can help you.",
                                     data={"error_code": "INTERNAL"})
            finally:
                token_var.reset(token)
            s.set_attribute("status", status)
        inc("sh.agent.runs", agent=self.name, status=status)
        observe("sh.agent.duration_ms", (time.perf_counter() - started) * 1000, agent=self.name)
        out = result.to_dict()
        out["status"] = status
        return out


def _friendly(exc: AppError) -> str:
    if exc.code == "AUTH_FORBIDDEN":
        return "You don't have permission for that request."
    if exc.code in ("NOT_FOUND",):
        return f"I couldn't find that record ({exc.message})."
    if exc.code in ("CONFLICT", "DB_CONFLICT"):
        return f"That couldn't be completed: {exc.message}."
    if exc.code == "VALIDATION_ERROR":
        return f"Some details are missing or invalid: {exc.message}."
    return "The service is busy right now. Please try again shortly or ask a member of staff."


# ---------------------------------------------------------------- A2A client

def a2a_send(agent: str, request: dict, caller: Caller) -> dict:
    """Delegate a task to another agent (A2A JSON-RPC message/send)."""
    body = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "message/send",
            "params": {"message": {"role": "user", "messageId": uuid.uuid4().hex,
                                   "parts": [{"kind": "data", "data": request}]}}}
    headers = inject_headers({"authorization": f"Bearer {caller.token}", "x-correlation-id": get_correlation_id()})
    with span("a2a.send", kind=SpanKind.CLIENT, agent=agent):
        try:
            with httpx.Client(transport=_TRANSPORT["transport"], timeout=env_float("A2A_TIMEOUT_SECONDS", 60)) as c:
                resp = c.post(f"{agent_url(agent)}/a2a/{agent}", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise AppError("DEP_UNAVAILABLE", f"agent {agent} unavailable") from exc
    if resp.status_code >= 400:
        raise AppError("DEP_UNAVAILABLE", f"agent {agent} returned {resp.status_code}")
    task = resp.json()["result"]
    return task["artifacts"][0]["parts"][0]["data"]
