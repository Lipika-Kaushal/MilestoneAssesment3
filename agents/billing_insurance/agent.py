"""Billing and Insurance Agent (AG-6, L2): claim pre-check, anomaly flags and
plain-language bill explanations built ONLY from invoice data."""
from __future__ import annotations

import re
from collections import Counter

from agents import foundry
from agents.core.base import AgentResult, BaseAgent
from agents.guardrails import check_output

KIND_LABEL = {"consultation": "Consultation", "lab": "Lab tests", "medicine": "Medicines", "bed": "Bed charges"}


def explain_invoice(inv: dict) -> str:
    by_kind: dict = {}
    for line in inv["lines"]:
        by_kind[line["kind"]] = round(by_kind.get(line["kind"], 0) + line["amount"], 2)
    parts = [f"{KIND_LABEL.get(k, k)} INR {v:.2f}" for k, v in by_kind.items()]
    return (f"Your bill {inv['invoice_id']} totals INR {inv['total']:.2f}: " + "; ".join(parts) +
            f". Paid so far INR {inv['paid']:.2f}.")


def numbers_match(text: str, inv: dict) -> bool:
    """Grounding check: every amount in the explanation must come from the invoice."""
    allowed = {f"{inv['total']:.2f}", f"{inv['paid']:.2f}"}
    sums: dict = {}
    for line in inv["lines"]:
        allowed.add(f"{line['amount']:.2f}")
        sums[line["kind"]] = round(sums.get(line["kind"], 0) + line["amount"], 2)
    allowed |= {f"{v:.2f}" for v in sums.values()}
    return all(n in allowed for n in re.findall(r"\d+\.\d{2}", text))


def anomalies(inv: dict) -> list[str]:
    out = []
    dup = [c for c, n in Counter(line["code"] for line in inv["lines"]).items() if n > 1 and not c.startswith("MED-")]
    out += [f"Duplicate line for {c}" for c in dup]
    out += [f"High quantity for {line['code']} ({line['quantity']:g})" for line in inv["lines"]
            if line["kind"] == "medicine" and line["quantity"] > 120]
    if abs(sum(line["amount"] for line in inv["lines"]) - inv["subtotal"]) > 0.01:
        out.append("Line amounts do not add up to the subtotal")
    return out


class BillingInsuranceAgent(BaseAgent):
    name = "billing_insurance"
    description = "Pre-checks insurance claims, explains bills and flags anomalies."
    autonomy = "L2 (billing officer approves submission)"
    skills = ["explain_bill", "claim_precheck"]

    def handle(self, req, caller, tools):
        invoice_id = req.get("invoice_id") or _inv(req.get("message", ""))
        if not invoice_id:
            return AgentResult("Which invoice (INV-...) should I look at?")
        inv = tools.call("get_invoice", invoice_id=invoice_id)
        explanation, host = explain_invoice(inv), "self-hosted"
        hosted = foundry.explain_invoice(inv)  # Foundry Agent Service; None when disabled or failed
        if hosted and numbers_match(hosted, inv) and f"{inv['total']:.2f}" in hosted \
                and not check_output(hosted, self.name).blocked:
            explanation, host = hosted, "foundry"
        assert numbers_match(explanation, inv)
        if caller.role == "patient" or req.get("intent") == "explain":
            return AgentResult(explanation, data={"invoice_id": invoice_id, "host": host}, citations=[inv["source"]])
        pre = tools.call("precheck_claim", invoice_id=invoice_id, documents=req.get("documents", []),
                         diagnosis_codes=req.get("diagnosis_codes", []),
                         pre_authorisation=req.get("pre_authorisation"))
        flags = anomalies(inv)
        missing = [f"{f['item']} ({f['rule']})" for f in pre["findings"]]
        reply = (f"{explanation} Claim pre-check {pre['claim_id']}: "
                 + ("ready to submit." if pre["ready"] else "missing or invalid: " + "; ".join(missing) + ".")
                 + (f" Anomalies: {'; '.join(flags)}." if flags else ""))
        action = None
        if pre["ready"] and not flags:
            action = {"type": "submit_claim", "approver_role": "billing_officer",
                      "payload": {"claim_id": pre["claim_id"], "patient_id": inv["patient_id"]},
                      "summary": f"Submit claim {pre['claim_id']} for {invoice_id}"}
        return AgentResult(reply, data={"invoice_id": invoice_id, "claim_id": pre["claim_id"], "findings": pre["findings"],
                                        "anomalies": flags, "explanation": explanation},
                           citations=[inv["source"], "KB-TARIFF#TARIFF-CLAIM-01"], proposed_action=action)


def _inv(text: str) -> str | None:
    m = re.search(r"\bINV-[0-9A-F]{8}\b", text, re.I)
    return m.group(0).upper() if m else None
