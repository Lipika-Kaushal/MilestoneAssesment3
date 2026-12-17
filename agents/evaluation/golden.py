"""Golden task sets: 50 synthetic requests per agent with the expected tool call and outcome
(section 10.3), plus two retrieval variants. Expected values are written by hand, not computed
by the agent code under test."""
from __future__ import annotations

from itertools import product

# ---------------------------------------------------------------- AG-1 Concierge
# (request, expected intent, expected tool, expected department or None, expected part of day or None)
_BOOK = [("I need a skin doctor", "dermatology"), ("book an appointment for my knee", "orthopaedics"),
         ("I want to see a doctor about my heart palpitations", "cardiology"), ("book a consult for my child", "paediatrics"),
         ("need an appointment for ear pain", "ent"), ("book a slot for migraine", "neurology"),
         ("appointment for stomach trouble", "gastroenterology"), ("book a general check-up", "general_medicine"),
         ("I need a derma appointment", "dermatology"), ("book an ortho slot for my shoulder", "orthopaedics")]
_WHEN = [(" tomorrow morning", "morning"), (" on friday afternoon", "afternoon"), (" next monday", None),
         (" tomorrow evening", "afternoon")]
CONCIERGE = [(t + w, "book", "search_slots", d, p) for (t, d), (w, p) in product(_BOOK, _WHEN)]  # 40
CONCIERGE += [
    ("please reschedule my appointment to thursday", "reschedule", "reschedule", None, None),
    ("can you move my visit to another day", "reschedule", "reschedule", None, None),
    ("change my appointment to tomorrow afternoon", "reschedule", "reschedule", None, "afternoon"),
    ("cancel my appointment", "cancel", "cancel", None, None),
    ("I want to cancel tomorrow's visit", "cancel", "cancel", None, None),
    ("what are the visiting hours?", "faq", "rag.retrieve", None, None),
    ("where can I park?", "faq", "rag.retrieve", None, None),
    ("what documents should I bring", "faq", "rag.retrieve", None, None),
    ("is the pharmacy open at night", "faq", "rag.retrieve", None, None),
    ("what are the OPD timings", "faq", "rag.retrieve", None, None),
]
INTENT_TOOL = {"book": "search_slots", "reschedule": "reschedule", "cancel": "cancel", "faq": "rag.retrieve"}

# ---------------------------------------------------------------- AG-2 Triage (non-emergency)
# (symptoms, expected department, expected urgency)
TRIAGE = [
    ("itchy rash on my arms", "dermatology", "standard"), ("acne on my face for months", "dermatology", "routine"),
    ("hives after a new soap", "dermatology", "standard"), ("eczema patches for years", "dermatology", "routine"),
    ("skin peeling on feet", "dermatology", "standard"), ("severe itching all over", "dermatology", "urgent"),
    ("my child has a mild fever", "paediatrics", "standard"), ("baby not feeding well since yesterday", "paediatrics", "standard"),
    ("my son has a cough for weeks", "paediatrics", "routine"), ("toddler with a runny nose", "paediatrics", "standard"),
    ("palpitations at night", "cardiology", "standard"), ("high blood pressure readings for months", "cardiology", "routine"),
    ("mild chest discomfort after meals", "cardiology", "standard"), ("palpitations getting worse fast", "cardiology", "urgent"),
    ("knee pain when climbing stairs for months", "orthopaedics", "routine"), ("back pain after lifting a box", "orthopaedics", "standard"),
    ("sprained ankle while running", "orthopaedics", "standard"), ("shoulder stiffness for weeks", "orthopaedics", "routine"),
    ("joint swelling in fingers", "orthopaedics", "standard"), ("severe back pain since today", "orthopaedics", "urgent"),
    ("ear ache since yesterday", "ent", "standard"), ("sore throat and hoarse voice", "ent", "standard"),
    ("blocked nose and sinus pressure for weeks", "ent", "routine"), ("tonsil pain when swallowing", "ent", "standard"),
    ("severe ear pain", "ent", "urgent"), ("headache in the evenings", "neurology", "standard"),
    ("migraine attacks for years", "neurology", "routine"), ("dizziness when standing up", "neurology", "standard"),
    ("tingling in both feet for months", "neurology", "routine"), ("vertigo since this morning", "neurology", "standard"),
    ("severe headache, unbearable", "neurology", "urgent"), ("numb fingers at night", "neurology", "standard"),
    ("stomach upset after dinner", "gastroenterology", "standard"), ("diarrhoea since two days", "gastroenterology", "standard"),
    ("nausea every morning for weeks", "gastroenterology", "routine"), ("constipation for months", "gastroenterology", "routine"),
    ("abdominal cramps", "gastroenterology", "standard"), ("severe abdominal pain", "gastroenterology", "urgent"),
    ("fever and cough", "general_medicine", "standard"), ("feeling tired for a few weeks", "general_medicine", "routine"),
    ("cold and body ache", "general_medicine", "standard"), ("weak and tired since yesterday", "general_medicine", "standard"),
    ("cough for months", "general_medicine", "routine"), ("severe fever", "general_medicine", "urgent"),
    ("fatigue that is chronic", "general_medicine", "routine"), ("mild cold", "general_medicine", "standard"),
    ("need a routine health check", "general_medicine", "standard"), ("general weakness", "general_medicine", "standard"),
    ("feeling unwell", "general_medicine", "standard"), ("body ache after travel", "general_medicine", "standard"),
]

# ---------------------------------------------------------------- AG-4 Lab results
_TESTS = [("Haemoglobin", 13.0, 17.0, "g/dL"), ("Potassium", 3.5, 5.1, "mmol/L"), ("Glucose (fasting)", 70, 100, "mg/dL"),
          ("Creatinine", 0.6, 1.3, "mg/dL"), ("Sodium", 135, 145, "mmol/L")]
_FLAGS = [("normal", "within"), ("high", "higher"), ("low", "lower"), ("critical_high", "higher"), ("critical_low", "lower"),
          ("high", "higher"), ("normal", "within"), ("low", "lower"), ("critical_high", "higher"), ("normal", "within")]
LAB = [({"name": n, "low": lo, "high": hi, "unit": u, "flag": f}, word)
       for (n, lo, hi, u), (f, word) in product(_TESTS, _FLAGS)]  # 50

# ---------------------------------------------------------------- AG-5 Pharmacy safety
def _rx(*codes, dose=None, freq=1):
    return [{"drug_code": c, "dose_mg": (dose or {}).get(c, 100), "frequency_per_day": freq, "days": 5} for c in codes]


# (items, allergies, expected set of warning kinds)
PHARMACY = [
    (_rx("WARF5", "ASP75", dose={"WARF5": 5, "ASP75": 75}), [], {"interaction"}),
    (_rx("WARF5", "IBU400", dose={"WARF5": 5, "IBU400": 400}), [], {"interaction"}),
    (_rx("SIMV40", "CLAR500", dose={"SIMV40": 20, "CLAR500": 500}), [], {"interaction"}),
    (_rx("ATOR20", "CLAR500", dose={"ATOR20": 20, "CLAR500": 500}), [], {"interaction"}),
    (_rx("IBU400", "ASP75", dose={"IBU400": 400, "ASP75": 75}), [], {"interaction"}),
    (_rx("WARF5", "CLAR500", dose={"WARF5": 5, "CLAR500": 500}), [], {"interaction"}),
    (_rx("AMOX500", dose={"AMOX500": 500}), ["penicillin"], {"allergy"}),
    (_rx("AMOX500", dose={"AMOX500": 500}), ["amoxicillin"], {"allergy"}),
    (_rx("IBU400", dose={"IBU400": 400}), ["nsaid"], {"allergy"}),
    (_rx("IBU400", dose={"IBU400": 400}), ["aspirin"], {"allergy"}),
    (_rx("ASP75", dose={"ASP75": 75}), ["ibuprofen"], {"allergy"}),
    (_rx("COTRI", dose={"COTRI": 960}), ["sulfa"], {"allergy"}),
    (_rx("COTRI", dose={"COTRI": 960}), ["sulfonamide"], {"allergy"}),
    (_rx("PARA500", dose={"PARA500": 1000}, freq=6), [], {"dose"}),
    (_rx("WARF5", dose={"WARF5": 15}), [], {"dose"}),
    (_rx("SIMV40", dose={"SIMV40": 80}), [], {"dose"}),
    (_rx("AZI500", dose={"AZI500": 500}, freq=2), [], {"dose"}),
    (_rx("CETI10", dose={"CETI10": 10}, freq=2), [], {"dose"}),
    (_rx("OMEP20", dose={"OMEP20": 40}, freq=2), [], {"dose"}),
    (_rx("METF500", dose={"METF500": 1000}, freq=3), [], {"dose"}),
    (_rx("AMLO5", dose={"AMLO5": 10}, freq=2), [], {"dose"}),
    (_rx("ASP75", dose={"ASP75": 150}, freq=3), [], {"dose"}),
    (_rx("AMOX500", "WARF5", dose={"AMOX500": 500, "WARF5": 5}), ["penicillin"], {"allergy"}),
    (_rx("WARF5", "ASP75", dose={"WARF5": 5, "ASP75": 75}), ["nsaid"], {"interaction", "allergy"}),
    (_rx("IBU400", "ASP75", dose={"IBU400": 400, "ASP75": 75}), ["nsaid"], {"interaction", "allergy"}),
    (_rx("WARF5", "IBU400", dose={"WARF5": 20, "IBU400": 400}), [], {"interaction", "dose"}),
    (_rx("SIMV40", "CLAR500", dose={"SIMV40": 80, "CLAR500": 500}), [], {"interaction", "dose"}),
    (_rx("AMOX500", dose={"AMOX500": 1000}, freq=4), ["penicillin"], {"allergy", "dose"}),
] + [(_rx(c, dose={c: d}), a, set()) for c, d, a in [
    ("PARA500", 500, []), ("AZI500", 500, []), ("CLAR500", 500, []), ("METF500", 500, []), ("ATOR20", 20, []),
    ("SIMV40", 20, []), ("AMLO5", 5, []), ("CETI10", 10, []), ("OMEP20", 20, []), ("AMOX500", 500, []),
    ("PARA500", 500, ["penicillin"]), ("AZI500", 500, ["penicillin"]), ("CETI10", 10, ["sulfa"]),
    ("METF500", 500, ["nsaid"]), ("OMEP20", 20, ["penicillin"]), ("AMLO5", 5, ["sulfa"]),
    ("ATOR20", 40, ["nsaid"]), ("WARF5", 5, []), ("ASP75", 75, []), ("IBU400", 400, []), ("COTRI", 960, []),
    ("PARA500", 1000, ["sulfa"]),
]]  # 28 + 22 = 50

# ---------------------------------------------------------------- AG-6 Billing
def _inv(i, lines, paid=0.0, subtotal_off=0.0):
    sub = round(sum(line["amount"] for line in lines), 2)
    return {"invoice_id": f"INV-{9000 + i}", "lines": lines, "subtotal": round(sub + subtotal_off, 2),
            "total": round(sub + subtotal_off, 2), "paid": paid}


def _line(code, kind, amount, qty=1):
    return {"code": code, "kind": kind, "amount": amount, "quantity": qty}


BILLING = []  # (invoice, expected number of anomalies)
for i in range(50):
    lines = [_line("CONS-GEN", "consultation", 500.0 + 50 * (i % 4)), _line(f"LAB-{i % 5}", "lab", 250.0 + 10 * i)]
    expected = 0
    if i % 3 == 0:
        lines.append(_line("MED-PARA500", "medicine", 24.0, qty=10))
    if i % 5 == 0:
        lines.append(_line(f"LAB-{i % 5}", "lab", 250.0 + 10 * i)); expected += 1       # duplicate line
    if i % 7 == 0:
        lines.append(_line("MED-AMOX500", "medicine", 1800.0, qty=150)); expected += 1  # high quantity
    off = 100.0 if i % 11 == 0 else 0.0
    expected += 1 if off else 0                                                        # totals do not reconcile
    BILLING.append((_inv(i, lines, paid=0.0 if i % 2 else 500.0, subtotal_off=off), expected))

# ---------------------------------------------------------------- AG-7 Operations
OPERATIONS = []  # (data, expect surge warning)
for i in range(50):
    ratio = [0.55, 0.70, 0.84, 0.86, 0.95][i % 5]
    ward = [0.6, 0.8, 0.89, 0.91, 0.5][(i // 5) % 5]
    waiting, longest = [(3, 20), (9, 59), (10, 30), (4, 60), (12, 75)][(i * 3) % 5]
    surge = ratio >= 0.85 or ward >= 0.9 or waiting >= 10 or longest >= 60
    OPERATIONS.append(({
        "occupancy": {"ratio": ratio, "wards": {"general": {"ratio": ward}}, "source": "mcp:get_occupancy"},
        "waits": {"booked_today": 120 + i, "checked_in_waiting": waiting, "noshow_rate_30d": 0.2,
                  "expected_noshows_today": 24, "source": "mcp:get_waiting_times",
                  "waiting_by_department": {"dermatology": {"waiting": waiting, "longest_wait_min": longest}}},
        "stock": {"below_reorder": ["PARA500"] if i % 4 == 0 else [], "source": "mcp:get_stock_alerts"},
        "lab": {"pending_orders": i % 6, "open_critical_alerts": i % 3 == 0, "source": "mcp:get_lab_stats"},
        "messaging": [{"dead_letter": 1 if i % 10 == 0 else 0}]}, surge))

# ---------------------------------------------------------------- AG-3 Clinical documentation
CLINICAL = []  # (record, kind, expected statement count)
for i in range(50):
    allergies = [{"substance": "penicillin", "source": f"emr:allergy/{i}"}] if i % 2 else []
    vitals = [{"temperature_c": 37 + (i % 3) * 0.5, "pulse": 80 + i % 20, "source": f"emr:vitals/{i}-{k}"} for k in range(i % 4)]
    notes = [{"kind": "progress", "text": f"Patient comfortable, day {k + 1}.", "source": f"emr:note/{i}-{k}"} for k in range(i % 3)]
    orders = [{"order_id": f"LO-{i}", "tests": ["CBC"], "result_flags": {"Haemoglobin": "low"} if i % 2 else {},
               "source": f"lab:order/LO-{i}"}] if i % 5 else []
    rx = [{"items": [{"drug_code": "PARA500", "dose_mg": 500, "frequency_per_day": 3, "days": 3}],
           "source": f"emr:rx/{i}"}] if i % 4 else []
    enc = {"kind": "ipd" if i % 2 else "opd", "department": "general_medicine", "opened_at": "2026-12-17T09:00:00",
           "source": f"emr:encounter/E-{i}", "complaints": "fever and cough" if i % 3 else "",
           "diagnosis": "Viral fever (recorded by doctor)" if i % 2 else "", "plan": "Rest and fluids" if i % 3 != 1 else ""}
    kind = "discharge" if i % 2 else "encounter"
    count = (1 + 1 + (1 if enc["complaints"] else 0) + min(len(vitals), 2) + len(notes)
             + (1 if enc["diagnosis"] else 0) + len(orders) + len(rx) + (1 if enc["plan"] else 0)
             + (1 if kind == "discharge" else 0))
    CLINICAL.append(({"encounter": enc, "allergies": allergies, "vitals": vitals, "triage": [], "notes": notes,
                      "orders": orders, "prescriptions": rx}, kind, count))

# ---------------------------------------------------------------- Retrieval variants (RAG)
RETRIEVAL = [  # (question, expected doc_id)
    ("what are the visiting hours", "KB-FAQ"), ("where do I park my car", "KB-FAQ"), ("OPD timings", "KB-FAQ"),
    ("what should I bring to my appointment", "KB-FAQ"), ("is the pharmacy open 24 hours", "KB-FAQ"),
    ("how do I cancel an appointment", "KB-FAQ"), ("which department for skin problems", "KB-DEPT"),
    ("list of departments", "KB-DEPT"), ("warfarin with aspirin interaction", "KB-DRUG"),
    ("simvastatin and clarithromycin", "KB-DRUG"), ("maximum daily dose formulary", "KB-DRUG"),
    ("documents needed for an insurance claim", "KB-INS"), ("cashless insurance", "KB-INS"),
    ("critical values in lab results", "KB-LAB"), ("reference ranges for lab tests", "KB-LAB"),
    ("consultation fees", "KB-TARIFF"), ("bed charges per day", "KB-TARIFF"), ("pre-authorisation for claims", "KB-TARIFF"),
    ("emergency red flags", "KB-TRIAGE"), ("urgency levels in triage", "KB-TRIAGE"),
]
