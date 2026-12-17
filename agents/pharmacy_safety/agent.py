"""Pharmacy Safety Agent (AG-5, L1): interaction, allergy, dose and stock
warnings, each citing a knowledge-base source. The pharmacist decides."""
from __future__ import annotations

from itertools import combinations

from agents.core.base import AgentResult, BaseAgent, Caller, ToolClient
from data import synthetic

ALLERGY_ALIASES = {"penicillin": "penicillin", "amoxicillin": "penicillin", "nsaid": "nsaid", "ibuprofen": "nsaid",
                   "aspirin": "nsaid", "sulfa": "sulfa", "sulfonamide": "sulfa"}


def check(items: list[dict], allergies: list[str], stock: dict | None = None) -> list[dict]:
    """Deterministic safety rules (unit tested)."""
    warnings = []
    codes = [i["drug_code"] for i in items]
    for a, b in combinations(codes, 2):
        hit = synthetic.INTERACTIONS.get((a, b)) or synthetic.INTERACTIONS.get((b, a))
        if hit:
            warnings.append({"kind": "interaction", "severity": hit[0], "message": hit[1], "source": hit[2],
                             "drugs": [a, b]})
    classes = {ALLERGY_ALIASES.get(x.lower(), x.lower()) for x in allergies}
    for i in items:
        name, _cat, _p, _s, _r, allergy_class, max_mg, _u = synthetic.DRUGS[i["drug_code"]]
        if allergy_class and allergy_class in classes:
            warnings.append({"kind": "allergy", "severity": "major", "source": synthetic.ALLERGY_SOURCE,
                             "message": f"{name} belongs to the {allergy_class} class; the patient has a documented "
                                        f"{allergy_class} allergy.", "drugs": [i["drug_code"]]})
        daily = i["dose_mg"] * i["frequency_per_day"]
        if daily > max_mg:
            warnings.append({"kind": "dose", "severity": "major", "source": synthetic.DOSE_SOURCE,
                             "message": f"{name}: {daily:g} mg/day exceeds the formulary maximum of {max_mg:g} mg/day.",
                             "drugs": [i["drug_code"]]})
        s = (stock or {}).get(i["drug_code"])
        if s and s.get("below_reorder"):
            warnings.append({"kind": "stock", "severity": "info", "source": "pharmacy-service:stock",
                             "message": f"{name} stock is at or below its reorder level.", "drugs": [i["drug_code"]]})
    return warnings


class PharmacySafetyAgent(BaseAgent):
    name = "pharmacy_safety"
    description = "Checks interactions, allergies, dose ranges and stock for a prescription."
    autonomy = "L1 (pharmacist approves or overrides with a reason)"
    skills = ["prescription_check"]

    def handle(self, req, caller, tools):
        rx_id = req.get("prescription_id")
        if not rx_id:
            return AgentResult("Which prescription (RX-...) should I check?")
        warnings, rx = review(rx_id, tools)
        major = [w for w in warnings if w["severity"] == "major"]
        text = "; ".join(f"[{w['severity'].upper()}] {w['message']} ({w['source']})" for w in warnings) or "No warnings found."
        return AgentResult(
            f"Prescription {rx_id}: {len(warnings)} warning(s), {len(major)} major. {text}",
            data={"prescription_id": rx_id, "warnings": warnings}, citations=sorted({w["source"] for w in warnings}),
            proposed_action={"type": "pharmacist_review", "approver_role": "pharmacist",
                             "payload": {"prescription_id": rx_id, "patient_id": rx["patient_id"],
                                         "major_warnings": len(major)},
                             "summary": f"Verify prescription {rx_id} ({len(major)} major warning(s))"})


def review(rx_id: str, tools: ToolClient) -> tuple[list, dict]:
    rx = tools.call("get_prescription", prescription_id=rx_id)
    allergies = [a["substance"] for a in tools.call("get_allergies", patient_id=rx["patient_id"])]
    stock = {i["drug_code"]: tools.call("check_stock", drug_code=i["drug_code"]) for i in rx["items"]}
    warnings = check(rx["items"], allergies, stock)
    tools.call("attach_warnings", prescription_id=rx_id, warnings=warnings)
    return warnings, rx


def handle_prescription_event(event: dict) -> None:
    """Pre-compute warnings as soon as a prescription is issued (shown in the pharmacist queue)."""
    review(event["data"]["prescription_id"], ToolClient("pharmacy_safety", Caller.service("agent-pharmacy-safety")))
