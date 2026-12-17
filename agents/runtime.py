"""Agent runtime: hosts agents as A2A services. AGENT_ROLE selects what this
container serves: one agent name, 'all' (local), 'orchestrator' or 'mcp'.

A2A: GET /a2a/{agent}/.well-known/agent.json (agent card) and
POST /a2a/{agent} JSON-RPC 'message/send' returning a completed Task."""
from __future__ import annotations

import uuid

from fastapi import Request

from agents.billing_insurance.agent import BillingInsuranceAgent
from agents.clinical_docs.agent import ClinicalDocsAgent
from agents.concierge.agent import ConciergeAgent
from agents.core.base import Caller
from agents.lab_results.agent import LabResultsAgent, handle_critical_event
from agents.operations.agent import OperationsAgent
from agents.pharmacy_safety.agent import PharmacySafetyAgent, handle_prescription_event
from agents.triage.agent import TriageAgent
from common.app_factory import create_app
from common.auth import authenticate
from common.config import env
from common.errors import AppError
from starlette.concurrency import run_in_threadpool

AGENTS = {a.name: a for a in (ConciergeAgent(), TriageAgent(), ClinicalDocsAgent(), LabResultsAgent(),
                              PharmacySafetyAgent(), BillingInsuranceAgent(), OperationsAgent())}
ROLE = env("AGENT_ROLE", "all")
SERVED = list(AGENTS) if ROLE == "all" else [ROLE] if ROLE in AGENTS else []

# Any replica on the shared 'agents' subscription can handle any agent event.
app = create_app("agents" if ROLE == "all" else f"agent-{ROLE}", None, title="Smart Hospital agents (A2A)",
                 subscription="agents", handlers={
                     "CriticalLabValueDetected": lambda e, s: handle_critical_event(e),
                     "PrescriptionIssued": lambda e, s: handle_prescription_event(e)})


def _agent(name: str):
    if name not in SERVED:
        raise AppError("NOT_FOUND", "Agent not served here")
    return AGENTS[name]


@app.get("/a2a/{name}/.well-known/agent.json", tags=["a2a"])
def card(name: str):
    return _agent(name).card()


@app.get("/a2a", tags=["a2a"])
def cards():
    return [AGENTS[n].card() for n in SERVED]


@app.post("/a2a/{name}", tags=["a2a"])
async def message_send(name: str, request: Request):
    agent = _agent(name)
    user = authenticate(request)
    payload = await request.json()
    if payload.get("method") != "message/send":
        return {"jsonrpc": "2.0", "id": payload.get("id"), "error": {"code": -32601, "message": "method not found"}}
    parts = payload["params"]["message"]["parts"]
    data = next((p["data"] for p in parts if p.get("kind") == "data"), {})
    caller = Caller(sub=user.sub, role=user.role, token=user.token, patient_id=user.patient_id, doctor_id=user.doctor_id)
    output = await run_in_threadpool(agent.run, data, caller)
    state = {"ok": "completed", "blocked": "rejected", "failed": "failed"}[output["status"]]
    return {"jsonrpc": "2.0", "id": payload.get("id"), "result": {
        "kind": "task", "id": uuid.uuid4().hex, "contextId": payload["params"]["message"].get("messageId"),
        "status": {"state": state}, "artifacts": [{"artifactId": uuid.uuid4().hex,
                                                    "parts": [{"kind": "data", "data": output}]}]}}
