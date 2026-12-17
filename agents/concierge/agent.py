"""Appointment Concierge Agent (AG-1, L3 after explicit patient confirmation)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from agents.core import llm
from agents.core.base import AgentResult, BaseAgent
from agents.rag import retrieve
from common.errors import AppError

DEPARTMENT_WORDS = {
    "dermatology": r"skin|derma|rash|acne|itch|eczema",
    "cardiology": r"heart|cardio|palpitation|blood pressure",
    "orthopaedics": r"ortho|bone|joint|knee|back pain|fracture|shoulder",
    "paediatrics": r"child|kid|paediatric|pediatric|baby",
    "ent": r"\bent\b|ear|nose|throat|sinus",
    "neurology": r"neuro|headache|migraine|dizz",
    "gastroenterology": r"gastro|stomach|liver|digest",
    "general_medicine": r"general|physician|gp\b|fever|check-?up|cough|cold",
}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
YES = re.compile(r"^\s*(yes|yeah|yep|confirm|ok|okay|sure|please do|book it|go ahead)\b|\b(first|second|option ?[12]|\b[12]\b)", re.I)
NO = re.compile(r"^\s*(no|nope|neither|none|cancel that|not now)\b", re.I)


def parse_department(text: str) -> str | None:
    for dept, rx in DEPARTMENT_WORDS.items():
        if re.search(rx, text, re.I):
            return dept
    return None


def parse_date(text: str, today: date | None = None) -> date:
    today = today or date.today()
    t = text.lower()
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", t):
        return date.fromisoformat(m.group(1))
    if "day after tomorrow" in t:
        return today + timedelta(days=2)
    if "tomorrow" in t:
        return today + timedelta(days=1)
    for i, wd in enumerate(WEEKDAYS):
        if wd in t:
            return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    return today + timedelta(days=1) if "today" not in t else today


def parse_part(text: str) -> str | None:
    t = text.lower()
    return "morning" if "morning" in t else "afternoon" if ("afternoon" in t or "evening" in t) else None


def _fmt(slot: dict) -> str:
    start = datetime.fromisoformat(slot["start"])
    return f"{start:%a %d %b, %H:%M} with {slot.get('doctor_name') or slot['doctor_id']}"


class ConciergeAgent(BaseAgent):
    name = "concierge"
    description = "Books, reschedules and cancels appointments through conversation; answers hospital FAQs."
    autonomy = "L3 (booking only after explicit patient confirmation)"
    skills = ["book", "reschedule", "cancel", "faq"]

    def handle(self, req, caller, tools):
        text = req.get("message", "")
        memory = req.get("memory") or {}
        patient_id = caller.patient_id or req.get("patient_id") or _pid(text)
        pending = memory.get("pending")
        if pending:
            if NO.search(text):
                return AgentResult("No problem - nothing was booked. Tell me another day or time to search.", memory={})
            if YES.search(text):
                return self._confirm(pending, text, patient_id, tools)
        intent = req.get("intent") or classify(text)
        if intent == "faq":
            return self._faq(text)
        if not patient_id:
            return AgentResult("Please tell me the patient id (for example P-1001).", memory=memory)
        if intent == "cancel":
            return self._start_change("cancel", text, patient_id, tools)
        if intent == "reschedule":
            return self._start_change("reschedule", text, patient_id, tools)
        return self._search(text, patient_id, tools)

    def _search(self, text, patient_id, tools, appointment=None):
        dept = (appointment or {}).get("department") or parse_department(text)
        if not dept:
            return AgentResult("Which department or kind of doctor do you need (for example skin, heart, bones)?")
        day, part = parse_date(text), parse_part(text)
        slots = tools.call("search_slots", department=dept, date=day.isoformat(), part=part)["slots"][:2]
        if not slots:
            return AgentResult(f"There are no free {dept.replace('_', ' ')} slots on {day:%a %d %b}"
                               f"{' ' + part if part else ''}. Shall I add you to the waiting list or try another day?",
                               data={"department": dept, "date": day.isoformat()})
        options = [{"slot_id": s["slot_id"], "label": _fmt(s)} for s in slots]
        lines = "; ".join(f"{i + 1}) {o['label']}" for i, o in enumerate(options))
        action = "reschedule" if appointment else "book"
        return AgentResult(f"I found these {dept.replace('_', ' ')} slots: {lines}. Which one should I "
                           f"{action}? Reply 1 or 2 to confirm.",
                           data={"options": options, "department": dept},
                           memory={"pending": {"action": action, "options": options, "patient_id": patient_id,
                                               "appointment_id": (appointment or {}).get("appointment_id")}})

    def _confirm(self, pending, text, patient_id, tools):
        if pending["action"] == "cancel":
            tools.call("cancel_appointment", appointment_id=pending["appointment_id"], confirmed=True)
            return AgentResult(f"Appointment {pending['appointment_id']} is cancelled.", memory={},
                               data={"cancelled": pending["appointment_id"]})
        idx = 1 if re.search(r"second|option ?2|\b2\b", text, re.I) else 0
        option = pending["options"][min(idx, len(pending["options"]) - 1)]
        if pending["action"] == "reschedule":
            appt = tools.call("reschedule_appointment", appointment_id=pending["appointment_id"],
                              slot_id=option["slot_id"], confirmed=True)
            return AgentResult(f"Done - appointment {appt['appointment_id']} is moved to {option['label']}.",
                               data={"appointment": appt}, memory={})
        try:
            appt = tools.call("book_appointment", slot_id=option["slot_id"], patient_id=pending["patient_id"],
                              confirmed=True, channel="agent")
        except AppError as exc:
            if exc.code in ("CONFLICT", "DB_CONFLICT"):
                return AgentResult("Sorry, that slot was just taken. Shall I search again?", memory={})
            raise
        return AgentResult(f"Booked: appointment {appt['appointment_id']} on {option['label']}. "
                           "You will get a confirmation and reminders 24 hours and 2 hours before.",
                           data={"appointment": appt}, memory={})

    def _start_change(self, action, text, patient_id, tools):
        appts = tools.call("list_appointments", patient_id=patient_id, status="booked")
        aid = re.search(r"\bA-[0-9A-F]{8}\b", text, re.I)
        appt = next((a for a in appts if aid and a["appointment_id"].upper() == aid.group(0).upper()), None) or (
            appts[0] if appts else None)
        if appt is None:
            return AgentResult("I couldn't find a booked appointment to change.")
        if action == "cancel":
            when = datetime.fromisoformat(appt["slot_start"])
            return AgentResult(f"Cancel appointment {appt['appointment_id']} on {when:%a %d %b %H:%M}? Reply yes to confirm.",
                               memory={"pending": {"action": "cancel", "appointment_id": appt["appointment_id"],
                                                   "patient_id": patient_id, "options": []}})
        return self._search(text, patient_id, tools, appointment=appt)

    def _faq(self, text):
        hits = retrieve(text, k=2, agent=self.name)
        if not hits:
            return AgentResult("I don't have that information. Please ask at the reception desk.")
        answer = llm.complete(self.name, "Answer the hospital FAQ question using ONLY the passages. Be brief. "
                                         "Never give medical advice. Cite the passage ids in brackets.",
                              "Question: " + text + "\n\n" + "\n".join(f"[{h['citation']}] {h['text']}" for h in hits))
        reply = answer or f"{hits[0]['section']}: {hits[0]['text']}"
        return AgentResult(reply, citations=[h["citation"] for h in hits])


def classify(text: str) -> str:
    t = text.lower()
    if re.search(r"\bcancel", t):
        return "cancel"
    if re.search(r"reschedul|move my|change my appointment|another (day|time)", t):
        return "reschedule"
    if re.search(r"book|appointment|need a .*doctor|see a doctor|slot|consult", t):
        return "book"
    return "faq"


def _pid(text: str) -> str | None:
    m = re.search(r"\bP-\d{4,6}\b", text, re.I)
    return m.group(0).upper() if m else None
