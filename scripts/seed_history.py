"""Synthetic 60-day operating history for the local demo (Phase 1.5 synthetic data plan).

Builds ONE deterministic hospital history (fixed seed) and writes the part that belongs to a
service into that service's own database, so database-per-service is kept. Run inside each
service container (they share no database):

    python scripts/seed_history.py --all          # from the host: pipes itself into every container

All people and records are fictional. Re-running is safe: a service that already has the
history is skipped.
"""
from __future__ import annotations

import hashlib
import random
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

DAYS_BACK, DAYS_AHEAD, SEED = 60, 7, 20261217
CONTAINERS = {"patient": "patient-service", "doctor_staff": "doctor-staff-service",
              "appointment": "appointment-service", "emr": "emr-service", "lab": "lab-service",
              "pharmacy": "pharmacy-service", "billing": "billing-service", "bed_ward": "bed-ward-service",
              "notification": "notification-service"}

COMPLAINTS = {
    "general_medicine": [("fever and cough for 3 days", "Viral upper respiratory infection", "Fluids, rest, review in 5 days"),
                         ("tiredness for two weeks", "Fatigue under evaluation", "Blood tests, review with results"),
                         ("body ache and mild fever", "Viral fever", "Symptomatic care, review if fever persists"),
                         ("routine diabetes review", "Type 2 diabetes, follow-up", "Continue metformin, HbA1c in 3 months")],
    "dermatology": [("itchy rash on both arms", "Contact dermatitis", "Avoid trigger, emollients, review in 2 weeks"),
                    ("acne on face for months", "Acne vulgaris", "Topical care, review in 6 weeks"),
                    ("dry scaly patches on elbows", "Eczema", "Emollients, follow-up in 4 weeks")],
    "cardiology": [("palpitations at night", "Palpitations under evaluation", "ECG, Holter, review"),
                   ("high blood pressure readings", "Hypertension", "Amlodipine, home BP log, review in 4 weeks"),
                   ("chest discomfort on exertion", "Stable angina under evaluation", "Troponin, stress test, statin")],
    "orthopaedics": [("knee pain when climbing stairs", "Knee osteoarthritis", "Physiotherapy, analgesia, review"),
                     ("lower back pain after lifting", "Mechanical back pain", "Physiotherapy, review in 2 weeks"),
                     ("shoulder stiffness for weeks", "Frozen shoulder", "Physiotherapy plan")],
    "paediatrics": [("child with fever and runny nose", "Viral fever", "Fluids, paracetamol, review if worse"),
                    ("child with cough for a week", "Acute bronchitis", "Supportive care, review in 1 week")],
    "ent": [("ear ache since yesterday", "Otitis media", "Antibiotic course, review in 1 week"),
            ("sore throat and hoarse voice", "Pharyngitis", "Warm saline gargles, review if worse")],
    "neurology": [("recurring headaches", "Tension-type headache", "Headache diary, analgesia, review"),
                  ("dizziness when standing", "Postural dizziness", "Hydration, BP check, review")],
    "gastroenterology": [("stomach pain after meals", "Dyspepsia", "Omeprazole, diet advice, review"),
                         ("loose stools for two days", "Acute gastroenteritis", "Oral rehydration, review if worse")],
}
DEPT_TESTS = {"general_medicine": ["HB", "WBC", "GLU", "HBA1C"], "cardiology": ["TROP", "K", "NA", "CREAT"],
              "dermatology": ["HB", "WBC"], "orthopaedics": ["HB", "CREAT"], "paediatrics": ["HB", "WBC", "PLT"],
              "ent": ["WBC"], "neurology": ["NA", "GLU"], "gastroenterology": ["NA", "K", "CREAT"]}
DEPT_DRUGS = {"general_medicine": ["PARA500", "METF500", "CETI10", "AZI500"], "cardiology": ["AMLO5", "ATOR20", "ASP75"],
              "dermatology": ["CETI10"], "orthopaedics": ["PARA500", "IBU400"], "paediatrics": ["PARA500", "AMOX500"],
              "ent": ["AMOX500", "AZI500", "PARA500"], "neurology": ["PARA500"], "gastroenterology": ["OMEP20"]}
DOSE = {"PARA500": (500, 3), "METF500": (500, 2), "CETI10": (10, 1), "AZI500": (500, 1), "AMLO5": (5, 1),
        "ATOR20": (20, 1), "ASP75": (75, 1), "IBU400": (400, 2), "AMOX500": (500, 3), "OMEP20": (20, 1),
        "CLAR500": (500, 2), "WARF5": (5, 1), "SIMV40": (20, 1), "COTRI": (960, 2)}
SESSIONS = [("09:00", "13:00"), ("14:00", "17:00")]


def hid(prefix: str, *parts) -> str:
    return f"{prefix}-{hashlib.sha1('|'.join(map(str, parts)).encode()).hexdigest()[:8].upper()}"


def build_world(synthetic, now: datetime) -> dict:
    """The whole history as plain dicts (no database access). `now` is UTC, the services' clock."""
    rng = random.Random(SEED)
    today, start = now.date(), now.date() - timedelta(days=DAYS_BACK)
    patients = synthetic.patients(120)
    pids = [p["patient_id"] for p in patients]
    allergies = {p["patient_id"]: p["allergies"] for p in patients}
    doctors = [d for d in synthetic.DOCTORS if d[2] != "emergency"]
    grid = []
    for a, b in SESSIONS:
        t = datetime.combine(today, time.fromisoformat(a))
        while t + timedelta(minutes=30) <= datetime.combine(today, time.fromisoformat(b)):
            grid.append(t.time())
            t += timedelta(minutes=30)
    W = {"appointments": [], "encounters": [], "vitals": [], "notes": [], "triage": [], "lab_orders": [],
         "prescriptions": [], "summaries": [], "admissions": [], "notifications": [], "today": today, "now": now}
    day = start
    while day <= today + timedelta(days=DAYS_AHEAD):
        if day.weekday() < 6:
            for doctor_id, _name, dept in doctors:
                busy = 1.4 if doctor_id == "D-01" else 1.0
                n = int(rng.randint(4, 9) * busy) if day < today else int(rng.randint(6, 9) * busy) if day == today \
                    else rng.randint(1, 5)
                for t in sorted(rng.sample(grid, min(n, len(grid)))):
                    slot = datetime.combine(day, t)
                    pid = "P-1001" if (rng.random() < 0.02 and dept in ("general_medicine", "dermatology")) \
                        else ("P-1002" if rng.random() < 0.01 else rng.choice(pids[2:]))
                    W["appointments"].append(_appointment(rng, W, slot, pid, doctor_id, dept, now, allergies))
        day += timedelta(days=1)
    _admissions(rng, W, synthetic, pids, now)
    return W


def _appointment(rng, W, slot, pid, doctor_id, dept, now, allergies) -> dict:
    aid = hid("A", slot.isoformat(), doctor_id)
    created = slot - timedelta(days=rng.randint(1, 12), hours=rng.randint(0, 8))
    appt = {"appointment_id": aid, "patient_id": pid, "doctor_id": doctor_id, "department": dept,
            "slot_id": f"S-{doctor_id}-{slot:%Y%m%d%H%M}", "slot_start": slot, "created_at": min(created, now),
            "channel": rng.choices(["portal", "agent", "reception"], [40, 25, 35])[0], "status": "booked",
            "checked_in_at": None, "consultation_started_at": None}
    W["notifications"].append(("appointment_confirmation", aid, pid, appt["created_at"], slot))
    if slot < now:
        r = rng.random()
        appt["status"] = "no_show" if r < 0.13 else "cancelled" if r < 0.20 else "checked_in"
    elif slot.date() == now.date() and slot < now + timedelta(hours=1) and rng.random() < 0.7:
        appt["status"] = "checked_in"  # waiting in OPD now
    elif rng.random() < 0.05:
        appt["status"] = "cancelled"
    if appt["status"] == "cancelled":
        W["notifications"].append(("appointment_cancelled", aid, pid, min(slot - timedelta(hours=5), now), slot))
        return appt
    for tpl, before in (("appointment_reminder_24h", timedelta(hours=24)), ("appointment_reminder_2h", timedelta(hours=2))):
        if slot - before > appt["created_at"]:
            W["notifications"].append((tpl, aid, pid, slot - before, slot))
    if appt["status"] != "checked_in":
        return appt
    checked = slot - timedelta(minutes=rng.randint(-5, 15))
    appt["checked_in_at"] = min(checked, now)
    if slot >= now:
        return appt  # still waiting
    started = checked + timedelta(minutes=rng.randint(5, 50))
    if started > now:
        return appt
    appt["consultation_started_at"] = started
    complaint, diagnosis, plan = rng.choice(COMPLAINTS[dept])
    closed = started + timedelta(minutes=rng.randint(12, 25))
    eid = hid("E", aid)
    W["encounters"].append({"encounter_id": eid, "patient_id": appt["patient_id"], "appointment_id": aid,
                            "doctor_id": doctor_id, "department": dept, "kind": "opd",
                            "status": "closed" if closed < now else "open", "complaints": complaint,
                            "diagnosis": diagnosis, "plan": plan, "opened_at": started,
                            "closed_at": closed if closed < now else None})
    W["vitals"].append({"encounter_id": eid, "temperature_c": round(rng.uniform(36.4, 38.6), 1),
                        "pulse": rng.randint(64, 108), "bp_systolic": rng.randint(105, 158),
                        "bp_diastolic": rng.randint(65, 98), "resp_rate": rng.randint(12, 22),
                        "recorded_at": checked + timedelta(minutes=3)})
    W["notes"].append({"encounter_id": eid, "kind": "consultation", "author": doctor_id, "updated_at": started +
                       timedelta(minutes=8), "text": f"Presented with {complaint}. Examination unremarkable apart from "
                                                     f"presenting complaint. Impression: {diagnosis}. Plan: {plan}."})
    if rng.random() < 0.45:
        W["triage"].append({"encounter_id": eid, "patient_id": appt["patient_id"], "department": dept,
                            "urgency": rng.choices(["standard", "routine", "urgent"], [60, 30, 10])[0],
                            "reasons": [f"Symptoms mention {complaint.split()[0]} -> {dept.replace('_', ' ')} (TRI-03)",
                                        "New symptoms without red flags (TRI-02)"],
                            "status": "accepted", "created_at": checked + timedelta(minutes=4)})
    if rng.random() < 0.38:
        tests = rng.sample(DEPT_TESTS[dept], rng.randint(1, min(3, len(DEPT_TESTS[dept]))))
        W["lab_orders"].append({"order_id": hid("LO", eid), "encounter_id": eid, "patient_id": appt["patient_id"],
                                "doctor_id": doctor_id, "tests": tests, "ordered_at": started + timedelta(minutes=10)})
    if rng.random() < 0.6:
        avoid = {"penicillin": {"AMOX500"}, "nsaid": {"IBU400", "ASP75"}, "sulfa": {"COTRI"}}
        blocked = set().union(*[avoid.get(a, set()) for a in allergies.get(appt["patient_id"], [])])
        options = [d for d in DEPT_DRUGS[dept] if d not in blocked] or ["PARA500"]
        items = [{"drug_code": c, "dose_mg": DOSE[c][0], "frequency_per_day": DOSE[c][1], "days": rng.choice([3, 5, 7, 30])}
                 for c in rng.sample(options, rng.randint(1, min(2, len(options))))]
        W["prescriptions"].append({"prescription_id": hid("RX", eid), "encounter_id": eid,
                                   "patient_id": appt["patient_id"], "doctor_id": doctor_id, "items": items,
                                   "issued_at": started + timedelta(minutes=14)})
    if rng.random() < 0.3 and closed < now:
        W["summaries"].append({"summary_id": hid("SUM", eid), "encounter_id": eid, "kind": "encounter",
                               "created_at": closed, "approved_by": doctor_id,
                               "approved_at": closed + timedelta(minutes=rng.randint(10, 240)),
                               "statements": [{"text": f"Presenting complaints: {complaint}.", "source": f"encounter:{eid}"},
                                              {"text": f"Doctor's recorded diagnosis: {diagnosis}.", "source": f"encounter:{eid}"},
                                              {"text": f"Plan recorded by the doctor: {plan}.", "source": f"encounter:{eid}"}]})
    return appt


def _admissions(rng, W, synthetic, pids, now) -> None:
    free_at = {f"{w}-{i:02d}": now - timedelta(days=DAYS_BACK + 1)
               for w, (_n, beds, _r) in synthetic.WARDS.items() for i in range(1, beds + 1)}
    t = now - timedelta(days=DAYS_BACK)
    while t < now - timedelta(hours=6):
        ward = rng.choices(["GEN-A", "ICU", "PAED"], [60, 15, 25])[0]
        beds = sorted(b for b, f in free_at.items() if b.startswith(ward) and f <= t)
        if beds:
            bed = beds[0]
            los = timedelta(days=rng.randint(1, 6), hours=rng.randint(0, 20))
            out = t + los
            current = out >= now or rng.random() < 0.0
            pid = rng.choice(pids[2:])
            dept = "paediatrics" if ward == "PAED" else rng.choice(["general_medicine", "cardiology", "gastroenterology"])
            adm = hid("ADM", t.isoformat(), bed)
            eid = hid("E", adm)
            complaint, diagnosis, plan = rng.choice(COMPLAINTS[dept])
            W["admissions"].append({"admission_id": adm, "patient_id": pid, "encounter_id": eid, "department": dept,
                                    "bed_id": bed, "ward": ward, "admitted_at": t,
                                    "discharged_at": None if current else out,
                                    "status": "admitted" if current else "discharged"})
            W["encounters"].append({"encounter_id": eid, "patient_id": pid, "appointment_id": None, "admission_id": adm,
                                    "doctor_id": next(d for d, _n, dp in synthetic.DOCTORS if dp in (dept, "general_medicine")),
                                    "department": dept, "kind": "ipd", "status": "open" if current else "closed",
                                    "complaints": complaint, "diagnosis": diagnosis, "plan": plan, "opened_at": t,
                                    "closed_at": None if current else out})
            W["vitals"].append({"encounter_id": eid, "temperature_c": round(rng.uniform(36.5, 38.8), 1),
                                "pulse": rng.randint(70, 115), "bp_systolic": rng.randint(100, 165),
                                "bp_diastolic": rng.randint(60, 100), "resp_rate": rng.randint(14, 24),
                                "recorded_at": t + timedelta(minutes=30)})
            W["notifications"].append(("admission", adm, pid, t, t))
            if not current:
                W["summaries"].append({"summary_id": hid("SUM", eid), "encounter_id": eid, "kind": "discharge",
                                       "created_at": out - timedelta(hours=3), "approved_by": "D-01",
                                       "approved_at": out - timedelta(hours=1),
                                       "statements": [{"text": f"Inpatient encounter in {dept.replace('_', ' ')}.",
                                                       "source": f"encounter:{eid}"},
                                                      {"text": f"Doctor's recorded diagnosis: {diagnosis}.",
                                                       "source": f"encounter:{eid}"},
                                                      {"text": f"Plan recorded by the doctor: {plan}.",
                                                       "source": f"encounter:{eid}"}]})
                W["notifications"].append(("discharge_instructions", adm, pid, out, out))
            free_at[bed] = now + timedelta(days=30) if current else out + timedelta(hours=4)
        t += timedelta(hours=rng.randint(3, 9))


# ------------------------------------------------------------------ writers (one per service)

def _seeded(s, model, key) -> bool:
    return s.get(model, key) is not None


def write_patient(m, W, synthetic):
    with m.db.session() as s:
        if _seeded(s, m.Patient, "P-1120"):
            return "already seeded"
        for i, p in enumerate(synthetic.patients(120)):
            if s.get(m.Patient, p["patient_id"]) is None:
                created = datetime.combine(W["today"] - timedelta(days=DAYS_BACK + 30 - i // 3), time(10))
                s.add(m.Patient(patient_id=p["patient_id"], full_name=p["full_name"], name_key=m._name_key(p["full_name"]),
                                dob=date.fromisoformat(p["dob"]), gender=p["gender"], phone=p["phone"],
                                phone_key=m._phone_key(p["phone"]), email=p["email"], insurance_id=p["insurance_id"],
                                preferences={"language": "en", "reminder_channel": "sms"}, created_at=created,
                                updated_at=created))
                for purpose in ("treatment", "data_processing", "reminders", "ai_assistance"):
                    s.add(m.Consent(patient_id=p["patient_id"], purpose=purpose, granted=True, recorded_by="reception",
                                    recorded_at=created))
    return "120 patients"


def write_doctor_staff(m, W, synthetic):
    day = W["today"] - timedelta(days=DAYS_BACK)
    while day <= W["today"] + timedelta(days=DAYS_AHEAD):
        m.ensure_slots(day)
        day += timedelta(days=1)
    booked = 0
    with m.db.session() as s:
        for a in W["appointments"]:
            slot = s.get(m.Slot, a["slot_id"])
            if slot and slot.status == "free" and a["status"] != "cancelled":
                slot.status, slot.appointment_id = "booked", a["appointment_id"]
                booked += 1
    return f"slots booked {booked}"


def write_appointment(m, W, synthetic):
    with m.db.session() as s:
        if _seeded(s, m.Appointment, W["appointments"][0]["appointment_id"]):
            return "already seeded"
        for a in W["appointments"]:
            s.add(m.Appointment(**a))
            if a["status"] != "cancelled":
                s.add(m.SlotLock(slot_id=a["slot_id"], appointment_id=a["appointment_id"]))
    return f"{len(W['appointments'])} appointments"


def write_emr(m, W, synthetic):
    with m.db.session() as s:
        if _seeded(s, m.Encounter, W["encounters"][0]["encounter_id"]):
            return "already seeded"
        for e in W["encounters"]:
            s.add(m.Encounter(updated_by="doctor", **e))
        for v in W["vitals"]:
            s.add(m.Vitals(recorded_by_role="nurse", **v))
        for n in W["notes"]:
            s.add(m.Note(**n))
        for t in W["triage"]:
            s.add(m.TriageNote(**t))
        flags = _lab_results(W)
        for o in W["lab_orders"]:
            res = flags.get(o["order_id"])
            s.add(m.LabOrder(order_id=o["order_id"], encounter_id=o["encounter_id"], patient_id=o["patient_id"],
                             doctor_id=o["doctor_id"], tests=o["tests"], ordered_at=o["ordered_at"],
                             status="resulted" if res else "ordered",
                             result_flags={r["test_code"]: r["flag"] for r in res} if res else {},
                             abnormal=bool(res and any(r["flag"] != "normal" for r in res)),
                             result_ref=f"lab:{o['order_id']}" if res else None))
        for p in W["prescriptions"]:
            dispensed = p["issued_at"] < W["now"] - timedelta(hours=2)
            s.add(m.Prescription(status="dispensed" if dispensed else "issued", **p))
        for x in W["summaries"]:
            s.add(m.Summary(status="approved", ai_generated=True, **x))
        known = {a.patient_id for a in s.query(m.Allergy)}
        for p in synthetic.patients(120):
            if p["patient_id"] not in known:
                for sub in p["allergies"]:
                    s.add(m.Allergy(patient_id=p["patient_id"], substance=sub, reaction="rash", severity="moderate"))
    return f"{len(W['encounters'])} encounters"


def _lab_results(W) -> dict:
    """Deterministic results per order (only orders older than 2 hours are resulted)."""
    from data import synthetic
    out = {}
    for o in W["lab_orders"]:
        if o["ordered_at"] > W["now"] - timedelta(hours=2):
            continue
        rng = random.Random(o["order_id"])
        rows = []
        for code in o["tests"]:
            _n, unit, low, high, clow, chigh, _g, _p = synthetic.LAB_TESTS[code]
            r = rng.random()
            if r < 0.04 and chigh:
                value, flag = chigh * 1.15, "critical_high"
            elif r < 0.22:
                value, flag = high * rng.uniform(1.05, 1.4), "high"
            elif r < 0.30:
                value, flag = low * rng.uniform(0.7, 0.95), "low"
            else:
                value, flag = rng.uniform(low, high), "normal"
            rows.append({"test_code": code, "value": round(value, 2), "unit": unit, "flag": flag,
                         "entered_at": o["ordered_at"] + timedelta(minutes=rng.randint(45, 300))})
        out[o["order_id"]] = rows
    return out


def write_lab(m, W, synthetic):
    results = _lab_results(W)
    with m.db.session() as s:
        if W["lab_orders"] and _seeded(s, m.Order, W["lab_orders"][0]["order_id"]):
            return "already seeded"
        for o in W["lab_orders"]:
            res = results.get(o["order_id"])
            resulted = max(r["entered_at"] for r in res) if res else None
            s.add(m.Order(order_id=o["order_id"], encounter_id=o["encounter_id"], patient_id=o["patient_id"],
                          doctor_id=o["doctor_id"], tests=o["tests"], ordered_at=o["ordered_at"],
                          status="resulted" if res else ("collected" if random.Random(o["order_id"]).random() < 0.5
                                                         else "ordered"),
                          collected_at=o["ordered_at"] + timedelta(minutes=20) if res else None, resulted_at=resulted,
                          released=bool(res and resulted < W["now"] - timedelta(days=1)),
                          explanation_status="approved" if res and resulted < W["now"] - timedelta(days=1) else None,
                          explanation_draft=("Your results were reviewed by your doctor." if res else None)))
            for r in res or []:
                s.add(m.Result(order_id=o["order_id"], **r))
                if r["flag"].startswith("critical"):
                    rng = random.Random(o["order_id"] + r["test_code"])
                    late = rng.random() < 0.1
                    s.add(m.CriticalAlert(order_id=o["order_id"], test_code=r["test_code"], doctor_id=o["doctor_id"],
                                          detected_at=r["entered_at"], sent_at=r["entered_at"] + timedelta(seconds=20),
                                          acknowledged_at=r["entered_at"] + timedelta(minutes=rng.randint(18, 40) if late
                                                                                      else rng.randint(2, 12)),
                                          status="late" if late else "acknowledged"))
    return f"{len(W['lab_orders'])} lab orders"


def write_pharmacy(m, W, synthetic):
    with m.db.session() as s:
        if W["prescriptions"] and _seeded(s, m.QueuedPrescription, W["prescriptions"][0]["prescription_id"]):
            return "already seeded"
        used: dict = {}
        for p in W["prescriptions"]:
            dispensed = p["issued_at"] < W["now"] - timedelta(hours=2)
            codes = [i["drug_code"] for i in p["items"]]
            warnings = [{"kind": "interaction", "severity": v[0], "message": v[1], "source": v[2], "drugs": [a, b]}
                        for (a, b), v in synthetic.INTERACTIONS.items() if a in codes and b in codes]
            s.add(m.QueuedPrescription(prescription_id=p["prescription_id"], encounter_id=p["encounter_id"],
                                       patient_id=p["patient_id"], doctor_id=p["doctor_id"], items=p["items"],
                                       status="dispensed" if dispensed else "pending", safety_warnings=warnings,
                                       decision=("approve" if not warnings else "override") if dispensed else None,
                                       decision_reason=("Benefit outweighs risk; patient counselled" if warnings else None)
                                       if dispensed else None, decided_by="pharma.sita" if dispensed else None,
                                       received_at=p["issued_at"] + timedelta(minutes=1)))
            if dispensed:
                s.add(m.Dispense(prescription_id=p["prescription_id"], items=p["items"], dispensed_by="pharma.sita",
                                 dispensed_at=p["issued_at"] + timedelta(minutes=random.Random(p["prescription_id"]).randint(15, 90))))
                for i in p["items"]:
                    used[i["drug_code"]] = used.get(i["drug_code"], 0) + i["frequency_per_day"] * i["days"]
        for drug in s.query(m.Drug):
            # Restocked weekly; leave two lines near their reorder level so stock alerts show.
            drug.stock = drug.reorder_level - 5 if drug.code in ("AMOX500", "OMEP20") else max(drug.stock, drug.reorder_level * 3)
    return f"{len(W['prescriptions'])} prescriptions"


def write_billing(m, W, synthetic):
    from services.billing.app.pdf import write_invoice_pdf
    from common.config import data_dir
    results = {o["encounter_id"]: o for o in W["lab_orders"]}
    rx = {p["encounter_id"]: p for p in W["prescriptions"]}
    adm = {a["encounter_id"]: a for a in W["admissions"]}
    pdf_dir = Path(data_dir()) / "invoices"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    n_inv = 0
    with m.db.session() as s:
        first = hid("INV", W["encounters"][0]["encounter_id"])
        if _seeded(s, m.Invoice, first):
            return "already seeded"
        for pid in {e["patient_id"] for e in W["encounters"]}:
            if s.get(m.Account, pid) is None:
                s.add(m.Account(patient_id=pid, opened_at=datetime.combine(W["today"] - timedelta(days=DAYS_BACK), time(9))))
        for e in W["encounters"]:
            rng = random.Random(e["encounter_id"])
            lines = []
            a = adm.get(e["encounter_id"])
            if e["kind"] == "opd":
                fee = synthetic.CONSULTATION_FEES.get(e["department"], 500)
                lines.append(("consultation", f"CONS-{e['department']}",
                              f"Consultation - {synthetic.DEPARTMENTS[e['department']]}", 1, fee))
            if e["encounter_id"] in results:
                for code in results[e["encounter_id"]]["tests"]:
                    t = synthetic.LAB_TESTS[code]
                    lines.append(("lab", f"LAB-{code}", t[0], 1, t[7]))
            if e["encounter_id"] in rx:
                for i in rx[e["encounter_id"]]["items"]:
                    d = synthetic.DRUGS[i["drug_code"]]
                    qty = i["frequency_per_day"] * i["days"]
                    lines.append(("medicine", f"MED-{i['drug_code']}", d[0], qty, d[2]))
            if a:
                end = a["discharged_at"] or W["now"]
                days = max(1, (end - a["admitted_at"]).days + 1)
                name, _b, rate = synthetic.WARDS[a["ward"]]
                lines.append(("bed", f"BED-{a['ward']}", f"{name} bed charges", days, rate))
            done = e["status"] == "closed"
            inv_id = hid("INV", e["encounter_id"]) if done else None
            for kind, code, desc, qty, price in lines:
                s.add(m.Charge(patient_id=e["patient_id"], encounter_id=e["encounter_id"],
                               admission_id=e.get("admission_id"), source=f"seed:{e['encounter_id']}", kind=kind,
                               code=code, description=desc, quantity=qty, unit_price=price,
                               amount=round(qty * price, 2), status="invoiced" if done else "open", invoice_id=inv_id,
                               created_at=e["opened_at"]))
            if not done:
                continue
            inv_lines = [{"code": c, "kind": k, "description": d, "quantity": q, "unit_price": p, "amount": round(q * p, 2)}
                         for k, c, d, q, p in lines]
            total = round(sum(x["amount"] for x in inv_lines), 2)
            when = e["closed_at"] + timedelta(minutes=10)
            r = rng.random()
            paid = total if r < 0.8 or when < W["now"] - timedelta(days=14) else (round(total / 2, 2) if r < 0.9 else 0.0)
            pdf = write_invoice_pdf(pdf_dir / f"{inv_id}.pdf", inv_id, e["patient_id"], inv_lines, total)
            s.add(m.Invoice(invoice_id=inv_id, patient_id=e["patient_id"], type=e["kind"], encounter_id=e["encounter_id"],
                            admission_id=e.get("admission_id"), lines=inv_lines, subtotal=total, total=total, paid=paid,
                            status="paid" if paid >= total else ("part_paid" if paid else "issued"), pdf_path=str(pdf),
                            created_at=when))
            n_inv += 1
            if paid:
                s.add(m.Payment(payment_id=hid("PAY", inv_id), invoice_id=inv_id, amount=paid,
                                method=rng.choice(["upi", "card", "cash", "insurance"]),
                                received_at=when + timedelta(minutes=rng.randint(5, 600))))
            if e["kind"] == "ipd" and rng.random() < 0.6:
                ok = rng.random() < 0.7
                s.add(m.Claim(claim_id=hid("CLM", inv_id), invoice_id=inv_id, insurer="MockInsure",
                              documents=["discharge_summary", "itemised_bill", "id_proof"] + ([] if ok else []),
                              diagnosis_codes=["R50.9"] if ok else [],
                              findings=[] if ok else [{"item": "diagnosis code", "rule": "TARIFF-CLAIM-03"}],
                              status="accepted" if ok else "prechecked", created_at=when + timedelta(hours=2),
                              insurer_reference=hid("MI", inv_id) if ok else None))
    return f"{n_inv} invoices"


def write_bed_ward(m, W, synthetic):
    with m.db.session() as s:
        if W["admissions"] and _seeded(s, m.Admission, W["admissions"][0]["admission_id"]):
            return "already seeded"
        for a in W["admissions"]:
            s.add(m.Admission(**a))
        for bed in s.query(m.Bed):
            cur = next((a for a in W["admissions"] if a["bed_id"] == bed.bed_id and a["status"] == "admitted"), None)
            if cur:
                bed.status, bed.patient_id, bed.admission_id = "occupied", cur["patient_id"], cur["admission_id"]
    return f"{len(W['admissions'])} admissions"


def write_notification(m, W, synthetic):
    with m.db.session() as s:
        n = 0
        for tpl, ref, pid, when, slot in W["notifications"]:
            key = f"seed:{tpl}:{ref}"
            if s.query(m.Notification).filter_by(idempotency_key=key).first():
                continue
            sent = when <= W["now"]
            s.add(m.Notification(notification_id=hid("N", key), idempotency_key=key, recipient_type="patient",
                                 recipient_id=pid, channel="sms" if "reminder" in tpl else "email", template=tpl,
                                 data={"appointment_id": ref, "slot": f"{slot:%d %b %H:%M}", "bed_id": "",
                                       "admission_id": ref}, status="sent" if sent else "scheduled",
                                 scheduled_for=when, attempts=1 if sent else 0, sent_at=when if sent else None,
                                 provider_message_id=hid("MSG", key) if sent else None, created_at=min(when, W["now"])))
            n += 1
    return f"{n} notifications"


def run_in_service(service: str, now: str) -> None:
    import importlib
    sys.path.insert(0, "/app")
    from data import synthetic
    m = importlib.import_module(f"services.{service}.app.main")
    W = build_world(synthetic, datetime.fromisoformat(now))
    print(service, globals()[f"write_{service}"](m, W, synthetic))


if __name__ == "__main__":
    if sys.argv[1:] == ["--all"]:
        code = Path(__file__).read_text(encoding="utf-8")
        now = datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0).isoformat()
        for svc, container in CONTAINERS.items():
            out = subprocess.run(["docker", "compose", "exec", "-T", container, "python", "-", svc, now],
                                 input=code, capture_output=True, text=True)
            lines = [x for x in (out.stdout + out.stderr).splitlines() if not x.startswith("{")]
            print("\n".join(lines[-3:]) or f"{svc}: no output")
    else:
        run_in_service(sys.argv[1], sys.argv[2])
