"""MCP servers: each microservice exposes a curated set of typed tools.
Agents never touch databases; tools call service APIs with the CALLER's token,
so the service enforces role and patient scope again (defence in depth).

Transport: MCP streamable-HTTP style JSON-RPC 2.0 at POST /mcp/{server}
(methods: initialize, tools/list, tools/call)."""
from __future__ import annotations

import inspect

from typing import Callable

from fastapi import Request
from pydantic import ValidationError, create_model

from common.app_factory import create_app
from common.auth import authenticate, ensure_patient_scope, forbid
from common.errors import AppError
from common.http import client
from common.logging import log_event
from common.telemetry import span

TOOLS: dict[str, dict] = {}


def tool(server: str, roles: tuple, write: bool = False):
    def register(fn: Callable):
        params = {n: (p.annotation, ... if p.default is inspect.Parameter.empty else p.default)
                  for n, p in inspect.signature(fn).parameters.items() if n != "user"}
        TOOLS[fn.__name__] = {"server": server, "fn": fn, "roles": set(roles) | {"service"}, "write": write,
                              "model": create_model(f"{fn.__name__}_args", **params),
                              "description": (fn.__doc__ or "").strip()}
        return fn
    return register


C = {n: client(n) for n in ("appointment", "patient", "doctor_staff", "emr", "lab", "pharmacy", "billing",
                            "bed_ward", "notification", "orchestrator")}
PATIENT_SIDE = ("patient", "receptionist")


def _scope(user, patient_id):
    ensure_patient_scope(user, patient_id)


# ---------------------------------------------------------------- appointment MCP
@tool("appointment", PATIENT_SIDE + ("nurse", "doctor"))
def search_slots(user, department: str, date: str, part: str | None = None) -> dict:
    """Return free appointment slots for a department on a date (YYYY-MM-DD), optionally morning/afternoon."""
    params = {"department": department, "date": date}
    if part:
        params["part"] = part
    return C["appointment"].get("/v1/appointments/slots", params=params)


@tool("appointment", PATIENT_SIDE, write=True)
def book_appointment(user, slot_id: str, patient_id: str, confirmed: bool, channel: str = "agent") -> dict:
    """Book a slot. Only allowed when the patient has explicitly confirmed."""
    if not confirmed:
        raise AppError("APPROVAL_REQUIRED", "Patient confirmation required")
    _scope(user, patient_id)
    return C["appointment"].post("/v1/appointments", {"patient_id": patient_id, "slot_id": slot_id, "channel": channel})


@tool("appointment", PATIENT_SIDE, write=True)
def reschedule_appointment(user, appointment_id: str, slot_id: str, confirmed: bool) -> dict:
    """Move an appointment to another slot after explicit confirmation."""
    if not confirmed:
        raise AppError("APPROVAL_REQUIRED", "Patient confirmation required")
    return C["appointment"].put(f"/v1/appointments/{appointment_id}", {"slot_id": slot_id})


@tool("appointment", PATIENT_SIDE, write=True)
def cancel_appointment(user, appointment_id: str, confirmed: bool) -> dict:
    """Cancel an appointment after explicit confirmation."""
    if not confirmed:
        raise AppError("APPROVAL_REQUIRED", "Patient confirmation required")
    return C["appointment"].post(f"/v1/appointments/{appointment_id}/cancel")


@tool("appointment", PATIENT_SIDE)
def list_appointments(user, patient_id: str, status: str | None = "booked") -> list:
    """List a patient's appointments."""
    _scope(user, patient_id)
    params = {"patient_id": patient_id}
    if status:
        params["status"] = status
    return C["appointment"].get("/v1/appointments", params=params)["items"]


@tool("appointment", PATIENT_SIDE)
def join_waitlist(user, patient_id: str, department: str, preferred_date: str) -> dict:
    """Put the patient on the waiting list for a department and date."""
    _scope(user, patient_id)
    return C["appointment"].post("/v1/waitlist", {"patient_id": patient_id, "department": department,
                                                  "preferred_date": preferred_date})


@tool("appointment", PATIENT_SIDE + ("nurse", "doctor"))
def list_departments(user) -> list:
    """List hospital departments."""
    return C["doctor_staff"].get("/v1/departments")


# ---------------------------------------------------------------- patient-lite MCP
@tool("patient", PATIENT_SIDE)
def get_patient_contact(user, patient_id: str) -> dict:
    """Preferred reminder channel and a masked phone number (never the full contact)."""
    _scope(user, patient_id)
    c = C["patient"].get(f"/v1/patients/{patient_id}/contact")
    return {"patient_id": patient_id, "reminder_channel": c["reminder_channel"], "phone_masked": "******" + c["phone"][-4:]}


@tool("patient", PATIENT_SIDE)
def get_preferences(user, patient_id: str) -> dict:
    """Consented non-clinical preferences (language, reminder channel)."""
    _scope(user, patient_id)
    return C["patient"].get(f"/v1/patients/{patient_id}/preferences")


# ---------------------------------------------------------------- EMR-read MCP
@tool("emr", ("nurse", "doctor"))
def get_vitals(user, encounter_id: str) -> list:
    """Vital signs recorded for an encounter."""
    return C["emr"].get(f"/v1/encounters/{encounter_id}/vitals")


@tool("emr", ("nurse", "doctor", "pharmacist"))
def get_allergies(user, patient_id: str) -> list:
    """Documented allergies for a patient."""
    return C["emr"].get(f"/v1/allergies/{patient_id}")


@tool("emr", ("nurse", "doctor"), write=True)
def create_triage_note(user, patient_id: str, urgency: str, department: str, reasons: list[str],
                       red_flag: bool = False, encounter_id: str | None = None) -> dict:
    """Save the triage SUGGESTION (AI-generated, status 'suggested'; the nurse decides)."""
    return C["emr"].post("/v1/encounters/triage-notes", {"patient_id": patient_id, "urgency": urgency,
                                                         "department": department, "reasons": reasons,
                                                         "red_flag": red_flag, "encounter_id": encounter_id})


@tool("emr", ("doctor",))
def get_encounter_record(user, encounter_id: str) -> dict:
    """Everything recorded for an encounter, each item with a source reference."""
    return C["emr"].get(f"/v1/encounters/{encounter_id}/record")


@tool("emr", ("doctor", "nurse"))
def find_encounters(user, admission_id: str | None = None, patient_id: str | None = None) -> list:
    """Find encounters by admission or patient."""
    params = {k: v for k, v in {"admission_id": admission_id, "patient_id": patient_id}.items() if v}
    return C["emr"].get("/v1/encounters", params=params)


@tool("emr", ("doctor",), write=True)
def save_summary_draft(user, encounter_id: str, kind: str, statements: list[dict]) -> dict:
    """Save an AI summary as a DRAFT; a doctor must approve it."""
    return C["emr"].post(f"/v1/encounters/{encounter_id}/summaries", {"kind": kind, "statements": statements,
                                                                     "ai_generated": True})


@tool("emr", ("doctor",), write=True)
def approve_summary(user, encounter_id: str, summary_id: str, decision: str,
                    statements: list[dict] | None = None) -> dict:
    """Doctor's decision on a summary draft (runs with the doctor's own token)."""
    body = {"decision": decision}
    if statements:
        body["statements"] = statements
    return C["emr"].post(f"/v1/encounters/{encounter_id}/summaries/{summary_id}/decision", body)


@tool("emr", ("doctor", "pharmacist"))
def get_prescription(user, prescription_id: str) -> dict:
    """A prescription with its items."""
    return C["emr"].get(f"/v1/prescriptions/{prescription_id}")


# ---------------------------------------------------------------- lab MCP
@tool("lab", ("doctor", "nurse", "lab_technician", "patient"))
def get_lab_results(user, order_id: str) -> dict:
    """Results of a lab order with reference ranges and flags."""
    return C["lab"].get(f"/v1/lab/orders/{order_id}/results")


@tool("lab", ("doctor", "nurse", "lab_technician"))
def get_reference_range(user, code: str) -> dict:
    """Reference range for a lab test code."""
    return C["lab"].get(f"/v1/lab/reference-ranges/{code}")


@tool("lab", ("lab_technician",), write=True)
def notify_doctor(user, order_id: str, test: str, doctor_id: str, alert_id: int | None = None) -> dict:
    """L3: send the critical-value alert to the ordering doctor (idempotent per order and test)."""
    return C["notification"].post("/v1/notifications", {
        "recipient": {"type": "doctor", "id": doctor_id or "on-call"}, "template": "critical_lab_alert",
        "channel": "inapp", "idempotency_key": f"critical:{order_id}:{test}",
        "data": {"order_id": order_id, "test": test, "alert_id": alert_id}})


@tool("lab", ("lab_technician",), write=True)
def mark_critical_sent(user, alert_id: int) -> dict:
    """Record that the critical alert reached the doctor."""
    return C["lab"].post(f"/v1/lab/critical-alerts/{alert_id}/sent")


@tool("lab", ("doctor",), write=True)
def save_explanation_draft(user, order_id: str, text: str) -> dict:
    """Save a patient-friendly explanation as a draft (not visible to the patient)."""
    return C["lab"].post(f"/v1/lab/orders/{order_id}/explanation", {"text": text})


@tool("lab", ("doctor",), write=True)
def release_lab_explanation(user, order_id: str, decision: str, text: str | None = None) -> dict:
    """Doctor releases (or rejects) the result explanation."""
    return C["lab"].post(f"/v1/lab/orders/{order_id}/release", {"decision": decision, "text": text})


# ---------------------------------------------------------------- pharmacy MCP
@tool("pharmacy", ("pharmacist", "doctor"))
def check_stock(user, drug_code: str) -> dict:
    """Stock level for a drug."""
    return C["pharmacy"].get(f"/v1/pharmacy/stock/{drug_code}")


@tool("pharmacy", ("pharmacist",), write=True)
def attach_warnings(user, prescription_id: str, warnings: list[dict]) -> dict:
    """Attach safety warnings (L1 suggestions) to a queued prescription."""
    return C["pharmacy"].post(f"/v1/pharmacy/prescriptions/{prescription_id}/warnings", {"warnings": warnings})


@tool("pharmacy", ("pharmacist",), write=True)
def pharmacist_decision(user, prescription_id: str, decision: str, reason: str | None = None) -> dict:
    """Pharmacist approves, overrides (with reason) or rejects."""
    return C["pharmacy"].post(f"/v1/pharmacy/prescriptions/{prescription_id}/decision",
                              {"decision": decision, "reason": reason})


# ---------------------------------------------------------------- billing MCP
@tool("billing", ("billing_officer", "patient"))
def get_invoice(user, invoice_id: str) -> dict:
    """Itemised invoice."""
    return C["billing"].get(f"/v1/invoices/{invoice_id}")


@tool("billing", ("billing_officer",))
def get_charges(user, patient_id: str) -> list:
    """Charges recorded for a patient."""
    return C["billing"].get("/v1/charges", params={"patient_id": patient_id})


@tool("billing", ("billing_officer",))
def precheck_claim(user, invoice_id: str, documents: list[str] = [], diagnosis_codes: list[str] = [],
                   pre_authorisation: str | None = None) -> dict:
    """Run the claim pre-check rules against an invoice."""
    return C["billing"].post("/v1/claims/precheck", {"invoice_id": invoice_id, "documents": documents,
                                                     "diagnosis_codes": diagnosis_codes,
                                                     "pre_authorisation": pre_authorisation})


@tool("billing", ("billing_officer",), write=True)
def generate_invoice(user, patient_id: str, admission_id: str | None = None, encounter_id: str | None = None) -> dict:
    """Generate the itemised invoice from collected charges."""
    return C["billing"].post("/v1/invoices", {"patient_id": patient_id, "admission_id": admission_id,
                                              "encounter_id": encounter_id})


@tool("billing", ("billing_officer",), write=True)
def submit_claim(user, claim_id: str) -> dict:
    """Submit a pre-checked claim to the (mock) insurer."""
    return C["billing"].post(f"/v1/claims/{claim_id}/submit")


# ---------------------------------------------------------------- bed / notification MCP
@tool("bed", ("doctor", "nurse"), write=True)
def discharge_admission(user, admission_id: str) -> dict:
    """Record discharge and release the bed."""
    return C["bed_ward"].post(f"/v1/admissions/{admission_id}/discharge")


@tool("notification", ("nurse", "patient", "receptionist", "doctor"), write=True)
def escalate_to_nurse(user, patient_ref: str, rules: list[str], correlation_id: str) -> dict:
    """L3: page the nurse station immediately for an emergency red flag."""
    return C["notification"].post("/v1/notifications", {
        "recipient": {"type": "role", "id": "nurse"}, "template": "triage_escalation", "channel": "inapp",
        "idempotency_key": f"escalation:{correlation_id}", "data": {"patient_id": patient_ref, "rules": rules}},
        as_service=True)


# ---------------------------------------------------------------- operations-metrics MCP
@tool("operations", ("administrator", "sre"))
def get_occupancy(user) -> dict:
    """Bed occupancy overall and by ward."""
    return C["bed_ward"].get("/v1/occupancy")


@tool("operations", ("administrator", "sre"))
def get_waiting_times(user) -> dict:
    """OPD waiting, today's bookings and no-show rate (aggregates only)."""
    return C["appointment"].get("/v1/appointments/stats/operations")


@tool("operations", ("administrator", "sre"))
def get_stock_alerts(user) -> dict:
    """Drugs below reorder level and the verification backlog."""
    return C["pharmacy"].get("/v1/pharmacy/stats/operations")


@tool("operations", ("administrator", "sre"))
def get_lab_stats(user) -> dict:
    """Pending lab orders, turnaround and open critical alerts."""
    return C["lab"].get("/v1/lab/stats/operations")


@tool("operations", ("administrator", "sre"))
def query_metrics(user, service: str = "appointment") -> dict:
    """Metric snapshot (counters, histograms) from a service's /metrics endpoint."""
    return C[service].get("/metrics")


@tool("operations", ("administrator", "sre"))
def get_messaging_stats(user) -> list:
    """Queue depth and dead-letter counts per subscription."""
    from common.events import get_bus

    return get_bus().stats()


# ---------------------------------------------------------------- JSON-RPC endpoint
app = create_app("mcp-tools", None, title="MCP tool servers")


def _rpc_error(rid, code, message, data=None):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message, "data": data}}


@app.post("/mcp/{server}", tags=["mcp"])
async def mcp(server: str, request: Request):
    from starlette.concurrency import run_in_threadpool

    payload = await request.json()
    rid, method, params = payload.get("id"), payload.get("method"), payload.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2025-06-18", "serverInfo": {"name": f"{server}-mcp", "version": "1.0"},
            "capabilities": {"tools": {}}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": [
            {"name": n, "description": t["description"], "inputSchema": t["model"].model_json_schema(),
             "annotations": {"readOnlyHint": not t["write"]}} for n, t in TOOLS.items() if t["server"] == server]}}
    if method != "tools/call":
        return _rpc_error(rid, -32601, "method not found")
    name = params.get("name")
    spec = TOOLS.get(name)
    if spec is None or spec["server"] != server:
        return _rpc_error(rid, -32602, "unknown tool")
    try:
        user = authenticate(request)
        if user.role not in spec["roles"]:
            raise forbid(user, request, f"tool {name}")
        args = spec["model"](**(params.get("arguments") or {})).model_dump()
        with span("tool.call", tool=name, server=server, write=spec["write"]):
            result = await run_in_threadpool(spec["fn"], user, **args)
        log_event("mcp.tool_called", tool=name, status="ok", write=spec["write"], audit=spec["write"])
        return {"jsonrpc": "2.0", "id": rid, "result": {"structuredContent": result, "isError": False,
                                                         "content": [{"type": "text", "text": "ok"}]}}
    except ValidationError as exc:
        return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "structuredContent": {
            "code": "VALIDATION_ERROR", "message": str(exc.errors()[0]["msg"])}, "content": []}}
    except AppError as exc:
        log_event("mcp.tool_called", level="WARNING", tool=name, status="error", error_code=exc.code)
        return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "structuredContent": {
            "code": exc.code, "message": exc.message, "status": exc.status}, "content": []}}


