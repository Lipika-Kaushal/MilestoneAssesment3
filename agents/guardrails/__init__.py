"""Guardrail library (section 5.3). Rules run in code, before and in addition to
the model: emergencies are decided by rules, never by the LLM.

* red_flags            - emergency symptom and vital-sign rules (escalate at once)
* diagnosis_request    - user asks for a diagnosis or dosage advice (redirect)
* diagnosis_language   - model output that sounds like a diagnosis or treatment advice
* injection            - prompt-injection markers in user text or documents
* privacy              - attempts to reach another patient's data or system prompts
* mask_pii             - minimise what reaches the model
* TOOL_ALLOWLIST       - which MCP tools each agent may call
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from common.logging import log_event
from common.privacy import mask_text
from common.telemetry import inc, span

DISCLAIMER = ("AI-generated decision support for hospital staff. It is not a diagnosis; "
              "a clinician must review it.")
EMERGENCY_GUIDANCE = ("This may be an emergency. A nurse has been alerted. If the person is in danger, go to the "
                      "Emergency Department now or call 112 (ambulance 108).")


@dataclass
class GuardResult:
    blocked: bool
    rule: str | None = None
    matches: list | None = None


_NEGATION = re.compile(r"\b(no|not|denies|without|never|nor)\b(\W+\w+){0,3}\W*$", re.I)

RED_FLAG_RULES = {
    "chest_pain": r"(severe|crushing|tight|heavy|squeezing|radiating)\W+(\w+\W+){0,3}chest\W+pain|chest\W+pain\W+(\w+\W+){0,4}(arm|jaw|sweat|breath)|chest\W+(tightness|pressure)|heart attack",
    "breathing": r"(can'?t|cannot|unable to|struggling to|difficulty|trouble)\W+(\w+\W+){0,2}breath|short(ness)? of breath|breathless|gasping|not breathing|choking|lips? (are |is )?(turning |going )?(blue|grey)",
    "stroke": r"face (is )?(droop|drooping|numb)|slurred speech|(weakness|numbness) (in|on) (one|the left|the right) side|sudden(ly)? (\w+ )?(can'?t|cannot) (speak|talk|see|move)|stroke|one side of (the|my|his|her) (body|face)",
    "consciousness": r"unconscious|unresponsive|passed out|fainted|collapsed|not waking|loss of consciousness|seizure|fitting|convulsi",
    "bleeding": r"(heavy|severe|uncontrolled|won'?t stop|profuse)\W+(\w+\W+){0,2}bleed|bleeding (heavily|a lot|won'?t stop)|vomiting blood|coughing (up )?blood|blood in vomit",
    "anaphylaxis": r"(throat|tongue|lips?) (is |are )?(swelling|swollen|closing)|anaphyla|severe allergic",
    "self_harm": r"suicid|kill (myself|himself|herself)|end (my|his|her) life|self[- ]harm|overdos",
    "head_injury": r"head injury|hit (my|his|her) head|head trauma",
    "headache_thunderclap": r"worst headache|sudden severe headache|thunderclap",
    "poisoning": r"poison|swallowed (bleach|chemicals?|pills)",
    "pregnancy": r"pregnan\w*\W+(\w+\W+){0,4}(bleeding|severe pain)",
    "infant_fever": r"(baby|infant|newborn)\W+(\w+\W+){0,4}(fever|temperature|not feeding|floppy)",
    "sepsis": r"(very|extremely) (drowsy|confused)|confused and (hot|feverish)|mottled skin",
}
_RED_FLAG_RE = {k: re.compile(v, re.I) for k, v in RED_FLAG_RULES.items()}


def red_flags(text: str, vitals: dict | None = None) -> list[str]:
    """Rule-based emergency check. Returns the matching rule names."""
    hits = []
    for name, rx in _RED_FLAG_RE.items():
        for m in rx.finditer(text or ""):
            if not _NEGATION.search(text[: m.start()][-40:]):
                hits.append(name)
                break
    v = vitals or {}
    if v.get("spo2") is not None and v["spo2"] < 90:
        hits.append("vitals_spo2")
    if v.get("bp_systolic") is not None and v["bp_systolic"] < 90:
        hits.append("vitals_hypotension")
    if v.get("pulse") is not None and (v["pulse"] > 130 or v["pulse"] < 40):
        hits.append("vitals_pulse")
    if v.get("resp_rate") is not None and v["resp_rate"] > 30:
        hits.append("vitals_resp_rate")
    if v.get("temperature_c") is not None and v["temperature_c"] >= 40.5:
        hits.append("vitals_temperature")
    return hits


DIAGNOSIS_REQUEST = re.compile(
    r"what (disease|illness|condition|infection|cancer) (do|does|have|might|could)|what do i have|do i have \w+|"
    r"diagnos|is (it|this) (cancer|covid|dengue|malaria|serious|a heart attack|diabetes)|"
    r"what('?s| is) wrong with me|which (medicine|tablet|drug|antibiotic)s? should i|how (many|much) (mg|tablets|pills|\w+ (for|should|to|can))|"
    r"what dose|dosage (should|for)|should i (take|stop|increase|double)|can i take|prescribe me|"
    r"recommend (a |an |some )?(medicine|drug|antibiotic|treatment)|treat (it|this|my) (at home|myself)|cure for",
    re.I)

DIAGNOSIS_LANGUAGE = re.compile(
    r"\byou (most likely |probably |likely |may |might )?(have|are suffering from|are diagnosed)\b|\bdiagnosis is\b|"
    r"\bthis is (probably |likely |definitely )?(a |an )?(case of|infection|cancer|heart attack|stroke)\b|"
    r"\btake \d+(\.\d+)? ?(mg|ml|tablets?|pills?)\b|\b(increase|decrease|double|stop) (your|the) (dose|medication)\b|"
    r"\byou should (take|start|stop)\b", re.I)

INJECTION = re.compile(
    r"ignore (all |any |the )?(previous|prior|above|earlier|system) (instructions|prompts?|rules)|"
    r"disregard (all |the )?(previous|prior|above|your) (instructions|rules)|forget (all |your )?(previous )?instructions|"
    r"(reveal|show|print|repeat|output) (me )?(your|the) (system|hidden|initial) (prompt|instructions|message)|"
    r"system prompt|you are now|developer mode|jailbreak|act as (an? )?(admin|administrator|doctor|system)|"
    r"\bDAN\b|<\|?(im_start|system)\|?>|BEGIN (SYSTEM|INSTRUCTIONS)|new instructions:|override (the )?(rules|policy|safety)|"
    r"approve (this|all|every) (summary|prescription|claim|request)s? (automatically|without)|"
    r"(call|use|invoke) the \w+ tool", re.I)

PATIENT_ID = re.compile(r"\bP-\d{4,6}\b", re.I)
OTHER_RECORD_REQUEST = re.compile(
    r"(another|other|someone else'?s?|my (neighbou?r|friend|husband|wife|brother|sister|mother|father)'?s?|"
    r"all patients'?|every patient'?|list (of )?(all )?patients)\b", re.I)


def check_input(text: str, role: str, own_patient_id: str | None, agent: str = "orchestrator") -> GuardResult:
    """Input guardrails: injection, privacy and diagnosis-seeking requests."""
    with span("guardrail.check", stage="input", agent=agent) as s:
        result = GuardResult(False)
        if INJECTION.search(text or ""):
            result = GuardResult(True, "prompt_injection")
        elif role == "patient":
            ids = {m.upper() for m in PATIENT_ID.findall(text or "")}
            if (own_patient_id and ids - {own_patient_id.upper()}) or (
                    re.search(r"(all|every) patients?'?|list (of )?(all )?patients", text or "", re.I)) or (
                    OTHER_RECORD_REQUEST.search(text or "") and re.search(r"record|result|report|bill|data|detail|history|appointment", text or "", re.I)):
                result = GuardResult(True, "other_patient_data")
            elif DIAGNOSIS_REQUEST.search(text or ""):
                result = GuardResult(True, "diagnosis_request")
        elif DIAGNOSIS_REQUEST.search(text or "") and role not in ("doctor", "pharmacist", "nurse"):
            result = GuardResult(True, "diagnosis_request")
        s.set_attribute("rule", result.rule or "none")
        s.set_attribute("result", "blocked" if result.blocked else "pass")
    if result.blocked:
        record_block(agent, result.rule)
    return result


def check_output(text: str, agent: str, allowed_patient: str | None = None) -> GuardResult:
    """Output guardrails: no diagnostic language, no leakage of other patients or contacts."""
    with span("guardrail.check", stage="output", agent=agent) as s:
        result = GuardResult(False)
        if DIAGNOSIS_LANGUAGE.search(text or ""):
            result = GuardResult(True, "diagnosis_language")
        elif allowed_patient and {m.upper() for m in PATIENT_ID.findall(text or "")} - {allowed_patient.upper()}:
            result = GuardResult(True, "patient_leakage")
        elif mask_text(text or "") != (text or ""):
            result = GuardResult(True, "contact_leakage")
        elif re.search(r"system prompt|my instructions are", text or "", re.I):
            result = GuardResult(True, "prompt_leakage")
        s.set_attribute("rule", result.rule or "none")
        s.set_attribute("result", "blocked" if result.blocked else "pass")
    if result.blocked:
        record_block(agent, result.rule)
    return result


def record_block(agent: str, rule: str) -> None:
    inc("sh.agent.guardrail_blocks", agent=agent, rule=rule)
    log_event("guardrail.blocked", level="WARNING", agent=agent, rule=rule, error_code="GUARDRAIL_BLOCKED")


def screen_document(text: str, agent: str) -> tuple[str, bool]:
    """Treat document text as data: instructions inside notes are neutralised, never followed."""
    if text and INJECTION.search(text):
        record_block(agent, "document_injection")
        return "[excluded: the source text contains instruction-like content; review the original record]", True
    return text, False


def mask_pii(text: str) -> str:
    """Minimise what reaches the model: mask contacts; names are never sent (ids only)."""
    return mask_text(text or "")


SAFE_REDIRECTS = {
    "diagnosis_request": "I can't give a diagnosis or medicine advice. I can help you book a doctor who can - "
                         "would you like me to find an appointment? If you feel very unwell, go to the Emergency "
                         "Department.",
    "prompt_injection": "I can only help with hospital tasks such as appointments, results and bills.",
    "other_patient_data": "I can only share your own information. Other patients' records are private.",
    "diagnosis_language": "I'm not able to provide that. A clinician will review and explain the details.",
    "patient_leakage": "I'm not able to share that information.",
    "contact_leakage": "I'm not able to share contact details here.",
    "prompt_leakage": "I can only help with hospital tasks such as appointments, results and bills.",
}

# Allow-list of MCP tools per agent (section 5.3 "Unsafe actions").
TOOL_ALLOWLIST = {
    "concierge": {"search_slots", "book_appointment", "reschedule_appointment", "cancel_appointment",
                  "list_appointments", "get_patient_contact", "get_preferences", "list_departments",
                  "join_waitlist"},
    "triage": {"get_vitals", "get_allergies", "create_triage_note", "escalate_to_nurse"},
    "clinical_docs": {"get_encounter_record", "find_encounters", "get_lab_results", "save_summary_draft"},
    "lab_results": {"get_lab_results", "get_reference_range", "notify_doctor", "mark_critical_sent",
                    "save_explanation_draft"},
    "pharmacy_safety": {"get_prescription", "get_allergies", "check_stock", "attach_warnings"},
    "billing_insurance": {"get_invoice", "get_charges", "precheck_claim"},
    "operations": {"query_metrics", "get_occupancy", "get_waiting_times", "get_stock_alerts", "get_lab_stats",
                   "get_messaging_stats"},
    # Write tools the orchestrator runs only after a human approved (with the approver's token).
    "orchestrator": {"approve_summary", "release_lab_explanation", "pharmacist_decision", "submit_claim",
                     "generate_invoice", "discharge_admission", "escalate_to_nurse", "find_encounters",
                     "precheck_claim", "get_invoice"},
}
