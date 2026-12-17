"""Lab Results Agent (AG-4). Critical alert to the doctor is L3 (immediate);
the patient-friendly explanation is L2 (doctor releases it)."""
from __future__ import annotations

from agents.core import llm
from agents.core.base import AgentResult, BaseAgent, Caller, ToolClient
from agents.guardrails import check_output
from common.logging import log_event


def explain(results: list[dict]) -> str:
    """Plain-language explanation without diagnosis (deterministic template)."""
    lines = []
    for r in results:
        if r["flag"] == "normal":
            lines.append(f"{r['name']} is within the usual range ({r['low']:g}-{r['high']:g} {r['unit']}).")
        else:
            direction = "higher" if "high" in r["flag"] else "lower"
            lines.append(f"{r['name']} is {direction} than the usual range ({r['low']:g}-{r['high']:g} {r['unit']}).")
    lines.append("A result outside the range does not by itself mean you are ill. Your doctor will explain what "
                 "these results mean for you.")
    return " ".join(lines)


class LabResultsAgent(BaseAgent):
    name = "lab_results"
    description = "Flags abnormal results, alerts critical values, drafts patient-friendly explanations."
    autonomy = "L3 for critical alerts; L2 for patient explanations"
    skills = ["review_results", "critical_alert"]

    def handle(self, req, caller, tools):
        order_id = req.get("order_id")
        if not order_id:
            return AgentResult("Which lab order (ORD-...) should I review?")
        res = tools.call("get_lab_results", order_id=order_id)
        abnormal = [r for r in res["results"] if r["flag"] != "normal"]
        critical = [r for r in abnormal if r["flag"].startswith("critical")]
        text = explain(res["results"])
        polished = llm.complete(self.name, "Rewrite this lab explanation in simpler words for a patient. Keep every "
                                           "number. Do NOT diagnose or suggest treatment.", text)
        if polished and not check_output(polished, self.name).blocked and all(
                str(r["low"]).rstrip("0").rstrip(".") in polished for r in res["results"]):
            text = polished
        tools.call("save_explanation_draft", order_id=order_id, text=text)
        summary = ", ".join(f"{r['test_code']} {r['flag']}" for r in abnormal) or "all within range"
        return AgentResult(
            f"Order {order_id}: {summary}. {len(critical)} critical. A patient explanation draft is waiting for "
            "your release.",
            data={"order_id": order_id, "abnormal": [r["test_code"] for r in abnormal],
                  "critical": [r["test_code"] for r in critical], "explanation_draft": text},
            citations=[r["source"] for r in res["results"]] + ["KB-LAB#LAB-REF-03"],
            proposed_action={"type": "release_lab_explanation", "approver_role": "doctor",
                             "payload": {"order_id": order_id, "patient_id": res["patient_id"]},
                             "summary": f"Release result explanation for {order_id}"})


def handle_critical_event(event: dict) -> None:
    """L3: on CriticalLabValueDetected, alert the ordering doctor at once and record delivery."""
    d = event["data"]
    tools = ToolClient("lab_results", Caller.service("agent-lab-results"))
    tools.call("notify_doctor", order_id=d["order_id"], test=d["test"], doctor_id=d.get("doctor_id") or "on-call",
               alert_id=d.get("alert_id"))
    if d.get("alert_id"):
        tools.call("mark_critical_sent", alert_id=d["alert_id"])
    log_event("agent.critical_alert_sent", agent="lab_results", order_id=d["order_id"], patient_ref=event.get("patient_ref"))
