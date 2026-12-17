"""Clinical Documentation Agent (AG-3, L2). Drafts encounter and discharge
summaries ONLY from recorded data; every statement cites its source record.
The draft is saved as a draft and the doctor edits and approves it."""
from __future__ import annotations

from agents.core.base import AgentResult, BaseAgent
from agents.guardrails import screen_document
from data import synthetic


def build_statements(record: dict, kind: str) -> list[dict]:
    enc = record["encounter"]
    out = []

    def add(text, source):
        clean, _ = screen_document(text, "clinical_docs")
        out.append({"text": clean, "source": source})

    add(f"{'Inpatient' if enc['kind'] == 'ipd' else 'Outpatient'} encounter in "
        f"{enc['department'].replace('_', ' ')} opened {enc['opened_at'][:16]}.", enc["source"])
    if record["allergies"]:
        add("Allergies: " + ", ".join(a["substance"] for a in record["allergies"]) + ".", record["allergies"][0]["source"])
    else:
        add("No allergies recorded.", enc["source"])
    if enc.get("complaints"):
        add(f"Presenting complaints: {enc['complaints']}", enc["source"])
    for v in record["vitals"][-2:]:
        parts = [f"{k.replace('_', ' ')} {v[k]}" for k in ("temperature_c", "pulse", "bp_systolic", "bp_diastolic",
                                                           "resp_rate", "spo2") if v.get(k) is not None]
        add("Vitals: " + ", ".join(parts) + ".", v["source"])
    for t in record.get("triage", []):
        add(f"Triage suggestion (AI, accepted by nurse: {t['status']}): urgency {t['urgency']}.", t["source"])
    for n in record["notes"]:
        add(f"{n['kind'].capitalize()} note: {n['text'][:300]}", n["source"])
    if enc.get("diagnosis"):
        add(f"Doctor's recorded diagnosis: {enc['diagnosis']}", enc["source"])
    for o in record["orders"]:
        flags = o.get("result_flags") or {}
        res = ", ".join(f"{t} {f}" for t, f in flags.items()) if flags else "results pending"
        add(f"Lab order {o['order_id']} ({', '.join(o['tests'])}): {res}.", o["source"])
    for p in record["prescriptions"]:
        items = "; ".join(f"{synthetic.DRUGS[i['drug_code']][0]} {i['dose_mg']:g} mg x{i['frequency_per_day']}/day "
                          f"for {i['days']} days" for i in p["items"])
        add(f"Medicines prescribed: {items}.", p["source"])
    if enc.get("plan"):
        add(f"Plan recorded by the doctor: {enc['plan']}", enc["source"])
    if kind == "discharge":
        add("Follow-up and discharge instructions as recorded in the plan; doctor to confirm before release.",
            enc["source"])
    return out


class ClinicalDocsAgent(BaseAgent):
    name = "clinical_docs"
    description = "Drafts encounter and discharge summaries from recorded data with a source for every statement."
    autonomy = "L2 (doctor edits and approves)"
    skills = ["encounter_summary", "discharge_summary"]

    def handle(self, req, caller, tools):
        encounter_id, kind = req.get("encounter_id"), req.get("kind", "encounter")
        if not encounter_id and req.get("admission_id"):
            encs = tools.call("find_encounters", admission_id=req["admission_id"])
            encounter_id = encs[0]["encounter_id"] if encs else None
            kind = "discharge"
        if not encounter_id:
            return AgentResult("Which encounter (E-...) or admission (ADM-...) should I summarise?")
        record = tools.call("get_encounter_record", encounter_id=encounter_id)
        statements = build_statements(record, kind)
        draft = tools.call("save_summary_draft", encounter_id=encounter_id, kind=kind, statements=statements)
        preview = " ".join(f"{s['text']} [{s['source']}]" for s in statements[:6])
        return AgentResult(
            f"Draft {kind} summary {draft['summary_id']} is ready for your review (AI-generated, {len(statements)} "
            f"statements, each with its source). {preview}",
            data={"summary_id": draft["summary_id"], "encounter_id": encounter_id, "statements": statements},
            citations=sorted({s["source"] for s in statements}),
            proposed_action={"type": "approve_summary", "approver_role": "doctor",
                             "payload": {"encounter_id": encounter_id, "summary_id": draft["summary_id"],
                                         "patient_id": record["encounter"]["patient_id"]},
                             "summary": f"Approve AI {kind} summary {draft['summary_id']}"})
