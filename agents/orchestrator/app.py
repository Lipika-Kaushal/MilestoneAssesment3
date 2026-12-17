"""Orchestrator Agent: a LangGraph graph that runs input guardrails, routes to
the right agent over A2A, applies output guardrails, pauses for human approval
(interrupt), executes approved actions with the APPROVER's identity, and
audits every step. It routes only and never changes clinical data itself.

    input_guard -> (escalate | blocked | route) -> agent -> output_guard
      -> (approval -> execute | execute) -> audit -> END
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta
from typing import TypedDict

from fastapi import Depends
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from agents.core.base import Caller, ToolClient, a2a_send
from agents.guardrails import EMERGENCY_GUIDANCE, SAFE_REDIRECTS, check_input, check_output, red_flags
from common.app_factory import create_app
from common.auth import ROLES, require_role
from common.config import env_int
from common.context import get_correlation_id
from common.db import ServiceDB, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.logging import log_event
from common.privacy import patient_ref
from common.telemetry import inc, observe, span

SERVICE = "agent-orchestrator"
Base = make_base()


class Approval(Base):
    __tablename__ = "approvals"
    approval_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(40), index=True)
    agent: Mapped[str] = mapped_column(String(32))
    action_type: Mapped[str] = mapped_column(String(32))
    approver_role: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[str] = mapped_column(String(256))
    patient_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    requested_by: Mapped[str] = mapped_column(String(64))
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SessionMemory(Base):
    """Short-term memory: conversation and workflow state per chat session."""
    __tablename__ = "sessions"
    session_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner: Mapped[str] = mapped_column(String(64))
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("orchestrator", Base)

# Which agents each role may reach (deny by default).
ROLE_AGENTS = {
    "patient": {"concierge", "billing_insurance"},
    "receptionist": {"concierge"},
    "nurse": {"triage"},
    "doctor": {"triage", "clinical_docs", "lab_results"},
    "pharmacist": {"pharmacy_safety"},
    "billing_officer": {"billing_insurance"},
    "administrator": {"operations", "concierge"},
    "lab_technician": set(),
    "sre": {"operations"},
}
INTENT_RULES = [
    ("operations", r"brief|occupancy|surge|operations|bed status|waiting times"),
    ("pharmacy_safety", r"\bRX-|prescription|interaction|dispens"),
    ("billing_insurance", r"\bINV-|bill|invoice|claim|insurance|payment"),
    ("lab_results", r"\bORD-|lab|result|report"),
    ("clinical_docs", r"summary|discharge|document"),
    ("triage", r"triage|symptom|pain|fever|cough|rash|bleed|breath|dizz|vomit"),
    ("concierge", r"book|appointment|reschedul|cancel|slot|doctor|visiting|hours|parking|where|department|faq"),
]


def classify_intent(text: str, role: str) -> str | None:
    allowed = ROLE_AGENTS.get(role, set())
    for agent, rx in INTENT_RULES:
        if agent in allowed and re.search(rx, text, re.I):
            return agent
    return "concierge" if "concierge" in allowed else (next(iter(allowed)) if len(allowed) == 1 else None)


class ChatState(TypedDict, total=False):
    thread_id: str
    session_id: str
    caller: dict
    message: str
    request: dict
    agent: str | None
    red_flag: list
    blocked_rule: str | None
    result: dict
    needs_approval: bool
    approval: dict | None
    decision: dict | None
    executed: dict | None
    reply: str


def _caller(state) -> Caller:
    return Caller(**state["caller"])


def input_guard(state: ChatState) -> dict:
    c = state["caller"]
    text = state["message"]
    flags = red_flags(text) if c["role"] in ("patient", "nurse", "receptionist") or state.get("agent") == "triage" else []
    if flags:
        inc("sh.agent.guardrail_blocks", agent="orchestrator", rule="red_flag")
        return {"red_flag": flags}
    guard = check_input(text, c["role"], c.get("patient_id"))
    return {"red_flag": [], "blocked_rule": guard.rule if guard.blocked else None}


def escalate(state: ChatState) -> dict:
    caller = _caller(state)
    tools = ToolClient("orchestrator", caller)
    pid = state["request"].get("patient_id") or caller.patient_id
    tools.call("escalate_to_nurse", patient_ref=patient_ref(pid) or "unknown", rules=state["red_flag"],
               correlation_id=get_correlation_id())
    log_event("agent.red_flag_escalated", rules=state["red_flag"], patient_ref=patient_ref(pid), audit=True)
    return {"reply": EMERGENCY_GUIDANCE, "result": {"escalated": True, "red_flags": state["red_flag"]}}


def blocked(state: ChatState) -> dict:
    return {"reply": SAFE_REDIRECTS[state["blocked_rule"]], "result": {"blocked_rule": state["blocked_rule"]}}


def route(state: ChatState) -> dict:
    role = state["caller"]["role"]
    agent = state.get("agent") or classify_intent(state["message"], role)
    if agent not in ROLE_AGENTS.get(role, set()):
        inc("sh.auth.failures", reason="forbidden", service=SERVICE)
        log_event("access.denied", level="WARNING", user_role=role, reason=f"agent {agent}", audit=True,
                  error_code="AUTH_FORBIDDEN")
        return {"agent": None, "reply": "That assistant is not available for your role."}
    return {"agent": agent}


def call_agent(state: ChatState) -> dict:
    request = {**state["request"], "message": state["message"], "correlation_id": get_correlation_id()}
    result = a2a_send(state["agent"], request, _caller(state))
    return {"result": result, "reply": result["reply"]}


def output_guard(state: ChatState) -> dict:
    c = state["caller"]
    guard = check_output(state["reply"], "orchestrator", c.get("patient_id") if c["role"] == "patient" else None)
    if guard.blocked:
        return {"reply": SAFE_REDIRECTS[guard.rule], "needs_approval": False}
    return {"needs_approval": bool(state["result"].get("proposed_action"))}


def wait_for_approval(state: ChatState) -> dict:
    """Pause until a human with the right role decides (LangGraph interrupt)."""
    action = state["result"]["proposed_action"]
    approval_id = state.get("approval", {}) and state["approval"].get("approval_id")
    if not approval_id:
        approval_id = _create_approval(state["thread_id"], state["agent"], action, state["caller"]["sub"])
    with span("approval.wait", agent=state["agent"], role=action["approver_role"]):
        decision = interrupt({"approval_id": approval_id, "approver_role": action["approver_role"],
                              "summary": action["summary"]})
    return {"approval": {"approval_id": approval_id, **action}, "decision": decision}


def execute(state: ChatState) -> dict:
    decision = state.get("decision")
    if not state.get("needs_approval") or not decision:
        return {}
    executed = execute_action(state["approval"], decision)
    return {"executed": executed, "reply": state["reply"] + f" Decision: {decision['decision']}."}


def write_audit(state: ChatState) -> dict:
    c = state["caller"]
    log_event("agent.workflow_completed", agent=state.get("agent") or "orchestrator", user_role=c["role"],
              thread_id=state["thread_id"], escalated=bool(state.get("red_flag")),
              blocked_rule=state.get("blocked_rule"), approval=bool(state.get("needs_approval")), audit=True)
    return {}


def build_graph():
    g = StateGraph(ChatState)
    for name, fn in [("input_guard", input_guard), ("escalate", escalate), ("blocked", blocked), ("route", route),
                     ("agent", call_agent), ("output_guard", output_guard), ("approval", wait_for_approval),
                     ("execute", execute), ("audit", write_audit)]:
        g.add_node(name, fn)
    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", lambda s: "escalate" if s.get("red_flag") else
                            "blocked" if s.get("blocked_rule") else "route",
                            {"escalate": "escalate", "blocked": "blocked", "route": "route"})
    g.add_edge("escalate", "audit")
    g.add_edge("blocked", "audit")
    g.add_conditional_edges("route", lambda s: "agent" if s.get("agent") else "audit", {"agent": "agent", "audit": "audit"})
    g.add_edge("agent", "output_guard")
    g.add_conditional_edges("output_guard", lambda s: "approval" if s.get("needs_approval") else "execute",
                            {"approval": "approval", "execute": "execute"})
    g.add_edge("approval", "execute")
    g.add_edge("execute", "audit")
    g.add_edge("audit", END)
    return g.compile(checkpointer=InMemorySaver())


GRAPH = build_graph()


# ---------------------------------------------------------------- approvals

def _create_approval(thread_id: str, agent: str, action: dict, requested_by: str) -> str:
    with db.session() as s:
        existing = s.query(Approval).filter_by(thread_id=thread_id, status="pending").first()
        if existing:
            return existing.approval_id
        a = Approval(approval_id="APR-" + uuid.uuid4().hex[:8].upper(), thread_id=thread_id, agent=agent,
                     action_type=action["type"], approver_role=action["approver_role"], payload=action["payload"],
                     summary=action["summary"][:256], patient_ref=patient_ref(action["payload"].get("patient_id")),
                     requested_by=requested_by)
        s.add(a)
        log_event("approval.requested", agent=agent, action=action["type"], approver_role=action["approver_role"],
                  patient_ref=a.patient_ref)
        return a.approval_id


def execute_action(approval: dict, decision: dict) -> dict:
    """Carry out an approved action through the service API with the approver's token."""
    approver = Caller(**decision["approver"])
    tools = ToolClient("orchestrator", approver)
    p, kind, verdict = approval["payload"], approval["type"], decision["decision"]
    if kind == "approve_summary":
        return tools.call("approve_summary", encounter_id=p["encounter_id"], summary_id=p["summary_id"],
                          decision="approve" if verdict == "approve" else "reject",
                          statements=decision.get("edits"))
    if kind == "release_lab_explanation":
        return tools.call("release_lab_explanation", order_id=p["order_id"],
                          decision="approve" if verdict == "approve" else "reject", text=decision.get("text"))
    if kind == "pharmacist_review":
        mode = "reject" if verdict == "reject" else ("override" if p.get("major_warnings") else "approve")
        return tools.call("pharmacist_decision", prescription_id=p["prescription_id"], decision=mode,
                          reason=decision.get("reason"))
    if kind == "submit_claim":
        return tools.call("submit_claim", claim_id=p["claim_id"]) if verdict == "approve" else {"submitted": False}
    if kind == "discharge_billing":
        if verdict != "approve":
            return {"invoiced": False}
        inv = tools.call("generate_invoice", patient_id=p["patient_id"], admission_id=p["admission_id"],
                         encounter_id=p.get("encounter_id"))
        pre = tools.call("precheck_claim", invoice_id=inv["invoice_id"], documents=decision.get("documents", []),
                         diagnosis_codes=decision.get("diagnosis_codes", []))
        return {"invoice_id": inv["invoice_id"], "total": inv["total"], "claim_precheck": pre}
    raise AppError("VALIDATION_ERROR", f"Unknown action {kind}")


def decide(approval_id: str, decision: str, approver, reason=None, edits=None, extra=None) -> dict:
    with db.session() as s:
        a = s.get(Approval, approval_id)
        if a is None:
            raise not_found("Approval")
        if a.approver_role != approver.role:
            raise AppError("AUTH_FORBIDDEN", f"Only a {a.approver_role} can decide this approval")
        if a.status != "pending":
            raise AppError("CONFLICT", f"Approval is {a.status}")
        if decision in ("reject",) or (a.action_type == "pharmacist_review" and a.payload.get("major_warnings")):
            if not (reason and len(reason.strip()) >= 5):
                raise AppError("VALIDATION_ERROR", "A reason is required for this decision")
        snapshot = row_dict(a)
    payload = {"decision": decision, "reason": reason, "edits": edits, **(extra or {}),
               "approver": {"sub": approver.sub, "role": approver.role, "token": approver.token,
                            "patient_id": approver.patient_id, "doctor_id": approver.doctor_id}}
    config = {"configurable": {"thread_id": snapshot["thread_id"]}}
    if snapshot["thread_id"].startswith("DC-"):
        result = _discharge_resume(snapshot, payload)
    elif GRAPH.get_state(config).next:
        result = GRAPH.invoke(Command(resume=payload), config).get("executed")
    else:  # checkpoint lost (restart): execute directly from the stored request
        result = execute_action({"type": snapshot["action_type"], "payload": snapshot["payload"]}, payload)
    wait_ms = (utcnow() - datetime.fromisoformat(snapshot["created_at"])).total_seconds() * 1000
    with db.session() as s:
        a = s.get(Approval, approval_id)
        a.status = "approved" if decision == "approve" else "rejected"
        a.decided_by, a.reason, a.decided_at = approver.sub, reason, utcnow()
        a.result = json.loads(json.dumps(result or {}, default=str))
        out = row_dict(a)
    inc("sh.agent.approvals", agent=snapshot["agent"], outcome=out["status"])
    observe("sh.agent.approval_wait_ms", wait_ms, agent=snapshot["agent"])
    log_event("approval.decided", agent=snapshot["agent"], outcome=out["status"], wait_ms=round(wait_ms),
              user_role=approver.role, audit=True)
    return out


def expire_approvals() -> int:
    limit = utcnow() - timedelta(minutes=env_int("APPROVAL_TIMEOUT_MIN", 240))
    n = 0
    with db.session() as s:
        for a in s.query(Approval).filter(Approval.status == "pending", Approval.created_at < limit):
            a.status = "expired"
            n += 1
            inc("sh.agent.approvals", agent=a.agent, outcome="expired")
            log_event("approval.expired", level="WARNING", agent=a.agent, error_code="APPROVAL_EXPIRED",
                      approver_role=a.approver_role)
            s.add(Base.FailedWork(kind="approval", reference=a.approval_id, error_code="APPROVAL_EXPIRED",
                                  payload=json.dumps({"agent": a.agent, "escalate_to": a.approver_role})))
    return n


# ---------------------------------------------------------------- discharge chain (sequential)

class DischargeState(TypedDict, total=False):
    thread_id: str
    caller: dict
    admission_id: str
    draft: dict
    doctor_decision: dict
    doctor_approval_id: str
    discharged: dict
    stopped: str
    billing: dict


DISCHARGE = StateGraph(DischargeState)


def _dc_draft(state):
    caller = Caller(**state["caller"])
    draft = a2a_send("clinical_docs", {"admission_id": state["admission_id"], "kind": "discharge"}, caller)
    if not draft.get("proposed_action"):
        raise AppError("VALIDATION_ERROR", draft["reply"])
    return {"draft": draft}


def _dc_doctor_approval(state):
    action = state["draft"]["proposed_action"]
    aid = _create_approval(state["thread_id"], "clinical_docs", action, state["caller"]["sub"])
    decision = interrupt({"approval_id": aid, "approver_role": "doctor"})
    return {"doctor_decision": decision, "doctor_approval_id": aid}


def _dc_finalise(state):
    decision = state["doctor_decision"]
    action = state["draft"]["proposed_action"]
    execute_action({"type": action["type"], "payload": action["payload"]}, decision)
    if decision["decision"] != "approve":
        return {"stopped": "summary rejected"}
    doctor = Caller(**decision["approver"])
    tools = ToolClient("orchestrator", doctor)
    discharged = tools.call("discharge_admission", admission_id=state["admission_id"])
    log_event("saga.admission.step", step="summary_approved_and_discharged", admission_id=state["admission_id"])
    return {"discharged": discharged}


def _dc_billing_approval(state):
    if state.get("stopped"):
        return {}
    d = state["discharged"]
    action = {"type": "discharge_billing", "approver_role": "billing_officer",
              "payload": {"patient_id": d["patient_id"], "admission_id": d["admission_id"],
                          "encounter_id": state["draft"]["data"]["encounter_id"]},
              "summary": f"Generate invoice and claim pre-check for {d['admission_id']}"}
    aid = _create_approval(state["thread_id"] + ":billing", "billing_insurance", action, state["caller"]["sub"])
    decision = interrupt({"approval_id": aid, "approver_role": "billing_officer"})
    return {"billing": execute_action(action, decision)}


for _n, _f in [("draft", _dc_draft), ("doctor_approval", _dc_doctor_approval), ("finalise", _dc_finalise),
               ("billing", _dc_billing_approval)]:
    DISCHARGE.add_node(_n, _f)
DISCHARGE.add_edge(START, "draft")
DISCHARGE.add_edge("draft", "doctor_approval")
DISCHARGE.add_edge("doctor_approval", "finalise")
DISCHARGE.add_edge("finalise", "billing")
DISCHARGE.add_edge("billing", END)
DISCHARGE_GRAPH = DISCHARGE.compile(checkpointer=InMemorySaver())


def _discharge_resume(snapshot, payload):
    thread = snapshot["thread_id"].removesuffix(":billing")
    config = {"configurable": {"thread_id": thread}}
    if not DISCHARGE_GRAPH.get_state(config).next:
        return execute_action({"type": snapshot["action_type"], "payload": snapshot["payload"]}, payload)
    final = DISCHARGE_GRAPH.invoke(Command(resume=payload), config)
    return {k: final.get(k) for k in ("discharged", "billing", "stopped") if final.get(k)}


# ---------------------------------------------------------------- API

app = create_app(SERVICE, db, title="Orchestrator Agent", periodic=[expire_approvals])
ANY = tuple(r for r in ROLES if r != "service")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=40)
    agent: str | None = None
    context: dict = Field(default_factory=dict)  # ids such as order_id, encounter_id, invoice_id


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str | None = Field(default=None, max_length=256)
    edits: list[dict] | None = None
    documents: list[str] = Field(default_factory=list)
    diagnosis_codes: list[str] = Field(default_factory=list)


class DischargeIn(BaseModel):
    admission_id: str


def _caller_dict(user) -> dict:
    return {"sub": user.sub, "role": user.role, "token": user.token, "patient_id": user.patient_id,
            "doctor_id": user.doctor_id}


@app.post("/v1/chat", tags=["chat"])
def chat(body: ChatIn, user=Depends(require_role(*ANY, allow_service=False))):
    session_id = body.session_id or "S-" + uuid.uuid4().hex[:12]
    with db.session() as s:
        mem = s.get(SessionMemory, session_id)
        if mem and mem.owner != user.sub:
            raise AppError("AUTH_FORBIDDEN", "Not your session")
        memory = (mem.state if mem else {}) or {}
    thread_id = f"{session_id}:{uuid.uuid4().hex[:6]}"
    request = {**body.context, "memory": memory.get("agent_memory")}
    state = GRAPH.invoke({"thread_id": thread_id, "session_id": session_id, "caller": _caller_dict(user),
                          "message": body.message, "request": request, "agent": body.agent},
                         {"configurable": {"thread_id": thread_id}})
    pending = GRAPH.get_state({"configurable": {"thread_id": thread_id}}).next
    result = state.get("result") or {}
    with db.session() as s:
        mem = s.get(SessionMemory, session_id) or SessionMemory(session_id=session_id, owner=user.sub)
        mem.state = {"agent_memory": result.get("memory") if "memory" in result else memory.get("agent_memory"),
                     "last_agent": state.get("agent")}
        mem.updated_at = utcnow()
        s.merge(mem)
    approval = None
    if pending:
        with db.session() as s:
            a = s.query(Approval).filter_by(thread_id=thread_id, status="pending").first()
            approval = row_dict(a) if a else None
    return {"session_id": session_id, "agent": state.get("agent"), "reply": state.get("reply"),
            "data": result.get("data"), "citations": result.get("citations", []),
            "escalated": bool(state.get("red_flag")), "blocked_rule": state.get("blocked_rule"),
            "approval": approval, "ai_generated": True, "disclaimer": result.get("disclaimer")}


@app.get("/v1/approvals", tags=["approvals"])
def list_approvals(status: str = "pending", user=Depends(require_role(*ANY))):
    with db.session() as s:
        q = s.query(Approval).filter_by(status=status)
        if user.role != "administrator":
            q = q.filter_by(approver_role=user.role)
        return [row_dict(a) for a in q.order_by(Approval.created_at)]


@app.get("/v1/approvals/{approval_id}", tags=["approvals"])
def get_approval(approval_id: str, user=Depends(require_role(*ANY))):
    with db.session() as s:
        a = s.get(Approval, approval_id)
        if a is None or (user.role not in (a.approver_role, "administrator")):
            raise not_found("Approval")
        return row_dict(a)


@app.post("/v1/approvals/{approval_id}/decision", tags=["approvals"])
def approval_decision(approval_id: str, body: DecisionIn, user=Depends(require_role(*ANY, allow_service=False))):
    return decide(approval_id, body.decision, user, reason=body.reason, edits=body.edits,
                  extra={"documents": body.documents, "diagnosis_codes": body.diagnosis_codes})


@app.post("/v1/workflows/discharge", status_code=202, tags=["workflows"])
def start_discharge(body: DischargeIn, user=Depends(require_role("doctor", allow_service=False))):
    """Sequential agent chain: Clinical Documentation -> doctor approval -> discharge ->
    Billing (officer approval) -> Notification (via PatientDischarged / InvoiceGenerated events)."""
    thread_id = "DC-" + uuid.uuid4().hex[:10]
    DISCHARGE_GRAPH.invoke({"thread_id": thread_id, "caller": _caller_dict(user), "admission_id": body.admission_id},
                           {"configurable": {"thread_id": thread_id}})
    with db.session() as s:
        a = s.query(Approval).filter_by(thread_id=thread_id, status="pending").first()
        return {"workflow_id": thread_id, "status": "waiting_for_doctor_approval", "approval": row_dict(a) if a else None}


@app.get("/v1/workflows/{workflow_id}", tags=["workflows"])
def workflow_status(workflow_id: str, user=Depends(require_role("doctor", "billing_officer", "administrator"))):
    st = DISCHARGE_GRAPH.get_state({"configurable": {"thread_id": workflow_id}})
    values = st.values or {}
    return {"workflow_id": workflow_id, "next": list(st.next), "discharged": bool(values.get("discharged")),
            "billing": values.get("billing"), "stopped": values.get("stopped")}


@app.get("/v1/agents", tags=["agents"])
def agents(user=Depends(require_role(*ANY))):
    return {"role": user.role, "agents": sorted(ROLE_AGENTS.get(user.role, set()))}

