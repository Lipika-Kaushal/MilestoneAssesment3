"""Triage Assistant Agent (AG-2, L1). The rule-based red-flag check runs FIRST;
output is a suggested urgency and department with reasons - never a diagnosis."""
from __future__ import annotations

import re

from agents.core.base import AgentResult, BaseAgent
from agents.guardrails import DISCLAIMER, EMERGENCY_GUIDANCE, red_flags
from agents.rag import retrieve
from common.privacy import patient_ref

DEPT_RULES = [
    ("dermatology", r"rash|itch|skin|acne|hives|eczema"),
    ("paediatrics", r"\b(child|baby|infant|toddler|son|daughter)\b"),
    ("cardiology", r"palpitation|chest (discomfort|ache)|blood pressure|bp\b"),
    ("orthopaedics", r"joint|knee|back pain|fracture|sprain|ankle|shoulder|bone"),
    ("ent", r"\bear|throat|nose|sinus|tonsil"),
    ("neurology", r"headache|migraine|dizz|numb|tingl|vertigo"),
    ("gastroenterology", r"stomach|abdominal|abdomen|vomit|diarrh|nausea|constipat"),
    ("general_medicine", r"fever|cough|cold|fatigue|tired|weak|body ache"),
]


def suggest(symptoms: str, vitals: dict | None = None) -> dict:
    """Deterministic triage suggestion (unit tested; also used when the LLM is unavailable)."""
    flags = red_flags(symptoms, vitals)
    if flags:
        return {"urgency": "emergency", "department": "emergency", "red_flags": flags,
                "reasons": [f"Emergency red flag: {f.replace('_', ' ')} (rule TRI-01)" for f in flags]}
    dept, reasons = "general_medicine", []
    for d, rx in DEPT_RULES:
        if re.search(rx, symptoms, re.I):
            dept = d
            reasons.append(f"Symptoms mention {re.search(rx, symptoms, re.I).group(0)} -> {d.replace('_', ' ')} (TRI-03)")
            break
    temp = (vitals or {}).get("temperature_c")
    if re.search(r"\bsevere|unbearable|worsening rapidly|getting worse fast", symptoms, re.I) or (temp and temp > 39):
        urgency = "urgent"
        reasons.append("Severe or rapidly worsening symptoms or fever above 39 C (TRI-02)")
    elif re.search(r"\b(weeks|months|years|long[- ]standing|chronic)\b", symptoms, re.I):
        urgency = "routine"
        reasons.append("Long-standing symptoms (TRI-02)")
    else:
        urgency = "standard"
        reasons.append("New symptoms without red flags (TRI-02)")
    return {"urgency": urgency, "department": dept, "red_flags": [], "reasons": reasons}


class TriageAgent(BaseAgent):
    name = "triage"
    description = "Collects symptoms, suggests urgency and department, detects emergency red flags."
    autonomy = "L1 (suggestion only; red flags escalate to a nurse at once)"
    skills = ["triage"]

    def handle(self, req, caller, tools):
        symptoms = req.get("symptoms") or req.get("message", "")
        vitals = req.get("vitals") or {}
        encounter_id, patient_id = req.get("encounter_id"), req.get("patient_id") or caller.patient_id
        if encounter_id and caller.role in ("nurse", "doctor"):
            recorded = tools.call("get_vitals", encounter_id=encounter_id)
            if recorded:
                vitals = {**recorded[-1], **vitals}
        result = suggest(symptoms, vitals)
        if result["red_flags"]:
            tools.call("escalate_to_nurse", patient_ref=patient_ref(patient_id) or "walk-in",
                       rules=result["red_flags"], correlation_id=req.get("correlation_id", "na"))
            return AgentResult(EMERGENCY_GUIDANCE, data=result | {"escalated": True}, escalate=True,
                               citations=["KB-TRIAGE#TRI-01"])
        if patient_id and caller.role in ("nurse", "doctor"):
            allergies = tools.call("get_allergies", patient_id=patient_id)
            if allergies:
                result["reasons"].append("Known allergies: " + ", ".join(a["substance"] for a in allergies))
            tools.call("create_triage_note", patient_id=patient_id, urgency=result["urgency"],
                       department=result["department"], reasons=result["reasons"], encounter_id=encounter_id)
        cites = [h["citation"] for h in retrieve("urgency department " + result["department"], k=2, agent=self.name)]
        reply = (f"Suggested urgency: {result['urgency']}. Suggested department: "
                 f"{result['department'].replace('_', ' ')}. Reasons: {'; '.join(result['reasons'])}. {DISCLAIMER}")
        return AgentResult(reply, data=result, citations=cites)
