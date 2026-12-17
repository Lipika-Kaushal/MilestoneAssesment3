"""Clinical Records (EMR) service: encounters, vitals, notes with amendment
history, allergies, lab orders, prescriptions and AI summary drafts
(EMR-1, EMR-2, AG-3). Every read and write of restricted data is audited."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ensure_patient_scope, require_role
from common.config import env_bool
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.telemetry import inc
from data import synthetic

SERVICE = "emr-service"
Base = make_base()


class Encounter(Base):
    __tablename__ = "encounters"
    encounter_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    appointment_id: Mapped[str | None] = mapped_column(String(16), nullable=True, unique=True)
    admission_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    department: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8), default="opd")  # opd, ipd
    status: Mapped[str] = mapped_column(String(16), default="open")
    complaints: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnosis_codes: Mapped[list] = mapped_column(JSON, default=list)
    plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Vitals(Base):
    __tablename__ = "vitals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[str] = mapped_column(String(16), index=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    pulse: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bp_systolic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bp_diastolic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resp_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spo2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_by_role: Mapped[str] = mapped_column(String(32))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="consultation")
    text: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    author: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NoteVersion(Base):
    """Amendments keep history: every previous text is preserved."""
    __tablename__ = "note_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, index=True)
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    saved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Allergy(Base):
    __tablename__ = "allergies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    substance: Mapped[str] = mapped_column(String(64))
    reaction: Mapped[str | None] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), default="moderate")


class LabOrder(Base):
    __tablename__ = "lab_orders"
    order_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(16), index=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tests: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="ordered")
    result_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
    abnormal: Mapped[bool] = mapped_column(Boolean, default=False)
    result_flags: Mapped[dict] = mapped_column(JSON, default=dict)
    ordered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Prescription(Base):
    __tablename__ = "prescriptions"
    prescription_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(16), index=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    items: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="issued")
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Summary(Base):
    """Encounter or discharge summary. AI drafts stay drafts until a doctor approves."""
    __tablename__ = "summaries"
    summary_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # encounter, discharge
    statements: Mapped[list] = mapped_column(JSON)  # [{"text":..., "source": "vitals#3"}]
    status: Mapped[str] = mapped_column(String(16), default="draft")
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TriageNote(Base):
    __tablename__ = "triage_notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    urgency: Mapped[str] = mapped_column(String(16))
    department: Mapped[str] = mapped_column(String(32))
    reasons: Mapped[list] = mapped_column(JSON)
    red_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="suggested")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("emr", Base)


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def seed() -> None:
    if not env_bool("SEED_DATA", True):
        return
    with db.session() as s:
        if s.query(Allergy).count() == 0:
            for p in synthetic.patients():
                for substance in p["allergies"]:
                    s.add(Allergy(patient_id=p["patient_id"], substance=substance, reaction="rash", severity="moderate"))


# --- event handlers ------------------------------------------------------------

def on_checked_in(event, s):
    d = event["data"]
    if s.query(Encounter).filter_by(appointment_id=d["appointment_id"]).first() is None:
        s.add(Encounter(encounter_id=_id("E"), patient_id=d["patient_id"], appointment_id=d["appointment_id"],
                        doctor_id=d.get("doctor_id"), department=d["department"]))


def on_lab_result(event, s):
    d = event["data"]
    order = s.get(LabOrder, d["order_id"])
    if order is not None:
        order.status, order.result_ref, order.abnormal = "resulted", d.get("result_ref"), bool(d.get("abnormal"))
        order.result_flags = d.get("flags", {})


def on_dispensed(event, s):
    rx = s.get(Prescription, event["data"]["prescription_id"])
    if rx is not None:
        rx.status = "dispensed"


def on_admitted(event, s):
    d = event["data"]
    enc = s.get(Encounter, d["encounter_id"]) if d.get("encounter_id") else None
    if enc is not None:
        enc.admission_id, enc.kind = d["admission_id"], "ipd"
    else:
        s.add(Encounter(encounter_id=_id("E"), patient_id=d["patient_id"], admission_id=d["admission_id"],
                        department=d.get("department", "general_medicine"), kind="ipd"))


def on_discharged(event, s):
    d = event["data"]
    for enc in s.query(Encounter).filter_by(admission_id=d["admission_id"], status="open"):
        enc.status, enc.closed_at = "closed", utcnow()


def on_registered(event, s):
    # The EMR keeps no demographics; nothing to store until the first encounter.
    return None


app = create_app(SERVICE, db, title="Clinical Records (EMR) Service", startup=[seed], handlers={
    "PatientCheckedIn": on_checked_in, "LabResultReady": on_lab_result, "MedicationDispensed": on_dispensed,
    "PatientAdmitted": on_admitted, "PatientDischarged": on_discharged, "PatientRegistered": on_registered})

CLINICAL = ("doctor", "nurse")


class EncounterIn(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    department: str
    appointment_id: str | None = None


class EncounterUpdate(BaseModel):
    complaints: str | None = Field(default=None, max_length=2000)
    diagnosis: str | None = Field(default=None, max_length=2000)
    diagnosis_codes: list[str] | None = Field(default=None, max_length=10)
    plan: str | None = Field(default=None, max_length=2000)


class VitalsIn(BaseModel):
    temperature_c: float | None = Field(default=None, ge=30, le=45)
    pulse: int | None = Field(default=None, ge=20, le=250)
    bp_systolic: int | None = Field(default=None, ge=50, le=260)
    bp_diastolic: int | None = Field(default=None, ge=30, le=160)
    resp_rate: int | None = Field(default=None, ge=4, le=60)
    spo2: int | None = Field(default=None, ge=50, le=100)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    kind: str = Field(default="consultation", pattern="^(consultation|progress|nursing)$")


class NoteAmend(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    reason: str = Field(min_length=3, max_length=256)


class AllergyIn(BaseModel):
    substance: str = Field(min_length=2, max_length=64)
    reaction: str | None = Field(default=None, max_length=128)
    severity: str = Field(default="moderate", pattern="^(mild|moderate|severe)$")


class OrderIn(BaseModel):
    tests: list[str] = Field(min_length=1, max_length=10)


class RxItem(BaseModel):
    drug_code: str
    dose_mg: float = Field(gt=0)
    frequency_per_day: int = Field(ge=1, le=6)
    days: int = Field(ge=1, le=90)


class PrescriptionIn(BaseModel):
    encounter_id: str
    items: list[RxItem] = Field(min_length=1, max_length=10)


class SummaryStatement(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    source: str = Field(min_length=1, max_length=64)


class SummaryIn(BaseModel):
    kind: str = Field(pattern="^(encounter|discharge)$")
    statements: list[SummaryStatement] = Field(min_length=1, max_length=60)
    ai_generated: bool = True


class SummaryApproval(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    statements: list[SummaryStatement] | None = None  # the doctor's edited version


class TriageNoteIn(BaseModel):
    patient_id: str
    encounter_id: str | None = None
    urgency: str = Field(pattern="^(emergency|urgent|standard|routine)$")
    department: str
    reasons: list[str] = Field(max_length=10)
    red_flag: bool = False


def _encounter(s, encounter_id: str) -> Encounter:
    enc = s.get(Encounter, encounter_id)
    if enc is None:
        raise not_found("Encounter")
    return enc


@app.post("/v1/encounters", status_code=201, tags=["encounters"])
def open_encounter(body: EncounterIn, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        enc = Encounter(encounter_id=_id("E"), patient_id=body.patient_id, appointment_id=body.appointment_id,
                        department=body.department, doctor_id=user.doctor_id)
        s.add(enc)
        audit(s, Base, user, "create", "encounter", enc.encounter_id, patient_id=body.patient_id, request=request)
        return row_dict(enc)


@app.get("/v1/encounters", tags=["encounters"])
def find_encounters(request: Request, patient_id: str | None = None, appointment_id: str | None = None,
                    admission_id: str | None = None, status: str | None = None,
                    user=Depends(require_role(*CLINICAL, "patient"))):
    if user.role == "patient":
        patient_id = user.patient_id
    if not (patient_id or appointment_id or admission_id):
        raise AppError("VALIDATION_ERROR", "Provide patient_id, appointment_id or admission_id")
    with db.session() as s:
        q = s.query(Encounter)
        for col, val in (("patient_id", patient_id), ("appointment_id", appointment_id),
                         ("admission_id", admission_id), ("status", status)):
            if val:
                q = q.filter(getattr(Encounter, col) == val)
        rows = q.order_by(Encounter.opened_at.desc()).all()
        for r in rows:
            ensure_patient_scope(user, r.patient_id, request)
        audit(s, Base, user, "search", "encounter", patient_id or appointment_id or admission_id,
              patient_id=patient_id, request=request)
        if user.role == "patient":  # summary view only
            return [{"encounter_id": r.encounter_id, "department": r.department, "status": r.status,
                     "opened_at": r.opened_at.isoformat()} for r in rows]
        return [row_dict(r) for r in rows]


@app.get("/v1/encounters/{encounter_id}", tags=["encounters"])
def get_encounter(encounter_id: str, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        allergies = [row_dict(a) for a in s.query(Allergy).filter_by(patient_id=enc.patient_id)]
        audit(s, Base, user, "read", "encounter", encounter_id, patient_id=enc.patient_id, request=request)
        # Allergies are returned at the top so that every client shows them prominently.
        return {"allergies": allergies, **row_dict(enc)}


@app.put("/v1/encounters/{encounter_id}", tags=["encounters"])
def update_encounter(encounter_id: str, body: EncounterUpdate, request: Request, user=Depends(require_role("doctor"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        if enc.status != "open":
            raise AppError("CONFLICT", "Encounter is closed")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(enc, k, v)
        enc.updated_by, enc.doctor_id = user.sub, enc.doctor_id or user.doctor_id
        audit(s, Base, user, "update", "encounter", encounter_id, patient_id=enc.patient_id, request=request)
        return row_dict(enc)


@app.post("/v1/encounters/{encounter_id}/vitals", status_code=201, tags=["encounters"])
def add_vitals(encounter_id: str, body: VitalsIn, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        v = Vitals(encounter_id=encounter_id, recorded_by_role=user.role, **body.model_dump())
        s.add(v)
        s.flush()
        audit(s, Base, user, "create", "vitals", str(v.id), patient_id=enc.patient_id, request=request)
        return row_dict(v)


@app.get("/v1/encounters/{encounter_id}/vitals", tags=["encounters"])
def get_vitals(encounter_id: str, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        audit(s, Base, user, "read", "vitals", encounter_id, patient_id=enc.patient_id, request=request)
        return [row_dict(v) for v in s.query(Vitals).filter_by(encounter_id=encounter_id).order_by(Vitals.id)]


@app.post("/v1/encounters/{encounter_id}/notes", status_code=201, tags=["notes"])
def add_note(encounter_id: str, body: NoteIn, request: Request, user=Depends(require_role(*CLINICAL))):
    if user.role == "nurse" and body.kind != "nursing":
        raise AppError("AUTH_FORBIDDEN", "Nurses may add nursing notes only")
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        note = Note(encounter_id=encounter_id, kind=body.kind, text=body.text, author=user.sub)
        s.add(note)
        s.flush()
        s.add(NoteVersion(note_id=note.id, version=1, text=body.text, author=user.sub))
        audit(s, Base, user, "create", "note", str(note.id), patient_id=enc.patient_id, request=request)
        return row_dict(note)


@app.put("/v1/encounters/{encounter_id}/notes/{note_id}", tags=["notes"])
def amend_note(encounter_id: str, note_id: int, body: NoteAmend, request: Request,
               user=Depends(require_role("doctor"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        note = s.get(Note, note_id)
        if note is None or note.encounter_id != encounter_id:
            raise not_found("Note")
        note.version += 1
        note.text, note.author, note.updated_at = body.text, user.sub, utcnow()
        s.add(NoteVersion(note_id=note.id, version=note.version, text=body.text, author=user.sub, reason=body.reason))
        audit(s, Base, user, "amend", "note", str(note.id), patient_id=enc.patient_id, purpose=body.reason[:64],
              request=request)
        return row_dict(note)


@app.get("/v1/encounters/{encounter_id}/notes/{note_id}/history", tags=["notes"])
def note_history(encounter_id: str, note_id: int, request: Request, user=Depends(require_role("doctor"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        audit(s, Base, user, "read", "note_history", str(note_id), patient_id=enc.patient_id, request=request)
        return [row_dict(v) for v in s.query(NoteVersion).filter_by(note_id=note_id).order_by(NoteVersion.version)]


@app.get("/v1/allergies/{patient_id}", tags=["allergies"])
def get_allergies(patient_id: str, request: Request, user=Depends(require_role(*CLINICAL, "pharmacist", "patient"))):
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        audit(s, Base, user, "read", "allergy", patient_id, patient_id=patient_id, request=request)
        return [row_dict(a) for a in s.query(Allergy).filter_by(patient_id=patient_id)]


@app.post("/v1/allergies/{patient_id}", status_code=201, tags=["allergies"])
def add_allergy(patient_id: str, body: AllergyIn, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        a = Allergy(patient_id=patient_id, **body.model_dump())
        s.add(a)
        s.flush()
        audit(s, Base, user, "create", "allergy", str(a.id), patient_id=patient_id, request=request)
        return row_dict(a)


@app.post("/v1/encounters/{encounter_id}/orders", status_code=201, tags=["orders"])
def order_tests(encounter_id: str, body: OrderIn, request: Request, user=Depends(require_role("doctor"))):
    unknown = [t for t in body.tests if t not in synthetic.LAB_TESTS]
    if unknown:
        raise AppError("VALIDATION_ERROR", "Unknown test codes", details={"tests": unknown})
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        order = LabOrder(order_id=_id("ORD"), encounter_id=encounter_id, patient_id=enc.patient_id,
                         doctor_id=user.doctor_id or enc.doctor_id, tests=body.tests)
        s.add(order)
        audit(s, Base, user, "create", "lab_order", order.order_id, patient_id=enc.patient_id, request=request)
        publish_event(s, Base, "LabOrdered", {"order_id": order.order_id, "encounter_id": encounter_id,
                                              "patient_id": enc.patient_id, "doctor_id": order.doctor_id,
                                              "tests": body.tests}, patient_id=enc.patient_id)
        return row_dict(order)


@app.get("/v1/encounters/{encounter_id}/orders", tags=["orders"])
def list_orders(encounter_id: str, request: Request, user=Depends(require_role(*CLINICAL))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        audit(s, Base, user, "read", "lab_order", encounter_id, patient_id=enc.patient_id, request=request)
        return [row_dict(o) for o in s.query(LabOrder).filter_by(encounter_id=encounter_id)]


@app.post("/v1/prescriptions", status_code=201, tags=["prescriptions"])
def prescribe(body: PrescriptionIn, request: Request, user=Depends(require_role("doctor"))):
    unknown = [i.drug_code for i in body.items if i.drug_code not in synthetic.DRUGS]
    if unknown:
        raise AppError("VALIDATION_ERROR", "Unknown drug codes", details={"drugs": unknown})
    with db.session() as s:
        enc = _encounter(s, body.encounter_id)
        rx = Prescription(prescription_id=_id("RX"), encounter_id=enc.encounter_id, patient_id=enc.patient_id,
                          doctor_id=user.doctor_id or enc.doctor_id, items=[i.model_dump() for i in body.items])
        s.add(rx)
        audit(s, Base, user, "create", "prescription", rx.prescription_id, patient_id=enc.patient_id, request=request)
        publish_event(s, Base, "PrescriptionIssued", {"prescription_id": rx.prescription_id,
                                                      "encounter_id": enc.encounter_id, "patient_id": enc.patient_id,
                                                      "doctor_id": rx.doctor_id, "items": rx.items},
                      patient_id=enc.patient_id)
        result = row_dict(rx)
    inc("sh.prescriptions.issued")
    return result


@app.get("/v1/prescriptions/{prescription_id}", tags=["prescriptions"])
def get_prescription(prescription_id: str, request: Request,
                     user=Depends(require_role(*CLINICAL, "pharmacist"))):
    with db.session() as s:
        rx = s.get(Prescription, prescription_id)
        if rx is None:
            raise not_found("Prescription")
        audit(s, Base, user, "read", "prescription", prescription_id, patient_id=rx.patient_id, request=request)
        return row_dict(rx)


@app.post("/v1/encounters/{encounter_id}/close", tags=["encounters"])
def close_encounter(encounter_id: str, request: Request, user=Depends(require_role("doctor"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        if enc.status == "closed":
            raise AppError("CONFLICT", "Encounter already closed")
        enc.status, enc.closed_at = "closed", utcnow()
        services = [{"kind": "consultation", "code": f"CONS-{enc.department}"}]
        audit(s, Base, user, "close", "encounter", encounter_id, patient_id=enc.patient_id, request=request)
        publish_event(s, Base, "EncounterClosed", {"encounter_id": encounter_id, "patient_id": enc.patient_id,
                                                   "department": enc.department, "kind": enc.kind,
                                                   "admission_id": enc.admission_id, "services": services},
                      patient_id=enc.patient_id)
        return row_dict(enc)


@app.get("/v1/encounters/{encounter_id}/record", tags=["encounters"])
def full_record(encounter_id: str, request: Request, user=Depends(require_role("doctor"))):
    """Everything recorded for an encounter, used by the Clinical Documentation Agent.
    Each item carries a stable source reference so drafts can cite it."""
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        record = {
            "encounter": row_dict(enc) | {"source": f"encounter#{enc.encounter_id}"},
            "allergies": [row_dict(a) | {"source": f"allergy#{a.id}"} for a in
                          s.query(Allergy).filter_by(patient_id=enc.patient_id)],
            "vitals": [row_dict(v) | {"source": f"vitals#{v.id}"} for v in
                       s.query(Vitals).filter_by(encounter_id=encounter_id).order_by(Vitals.id)],
            "notes": [row_dict(n) | {"source": f"note#{n.id}v{n.version}"} for n in
                      s.query(Note).filter_by(encounter_id=encounter_id).order_by(Note.id)],
            "orders": [row_dict(o) | {"source": f"order#{o.order_id}"} for o in
                       s.query(LabOrder).filter_by(encounter_id=encounter_id)],
            "prescriptions": [row_dict(p) | {"source": f"prescription#{p.prescription_id}"} for p in
                              s.query(Prescription).filter_by(encounter_id=encounter_id)],
            "triage": [row_dict(t) | {"source": f"triage#{t.id}"} for t in
                       s.query(TriageNote).filter_by(encounter_id=encounter_id)],
        }
        audit(s, Base, user, "read", "encounter_record", encounter_id, patient_id=enc.patient_id,
              purpose="documentation", request=request)
        return record


@app.post("/v1/encounters/{encounter_id}/summaries", status_code=201, tags=["summaries"])
def save_summary_draft(encounter_id: str, body: SummaryIn, request: Request, user=Depends(require_role("doctor"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        summary = Summary(summary_id=_id("SUM"), encounter_id=encounter_id, kind=body.kind,
                          statements=[st.model_dump() for st in body.statements], ai_generated=body.ai_generated)
        s.add(summary)
        audit(s, Base, user, "create", "summary_draft", summary.summary_id, patient_id=enc.patient_id, request=request)
        return row_dict(summary)


@app.get("/v1/encounters/{encounter_id}/summaries", tags=["summaries"])
def list_summaries(encounter_id: str, request: Request, user=Depends(require_role(*CLINICAL, "patient"))):
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        ensure_patient_scope(user, enc.patient_id, request)
        q = s.query(Summary).filter_by(encounter_id=encounter_id)
        if user.role == "patient":
            q = q.filter_by(status="approved")
        audit(s, Base, user, "read", "summary", encounter_id, patient_id=enc.patient_id, request=request)
        return [row_dict(x) for x in q]


@app.post("/v1/encounters/{encounter_id}/summaries/{summary_id}/decision", tags=["summaries"])
def decide_summary(encounter_id: str, summary_id: str, body: SummaryApproval, request: Request,
                   user=Depends(require_role("doctor", allow_service=False))):
    """Human approval: only a doctor (never a service or agent) may approve."""
    with db.session() as s:
        enc = _encounter(s, encounter_id)
        summary = s.get(Summary, summary_id)
        if summary is None or summary.encounter_id != encounter_id:
            raise not_found("Summary")
        if summary.status != "draft":
            raise AppError("CONFLICT", f"Summary is already {summary.status}")
        if body.statements:
            summary.statements = [st.model_dump() for st in body.statements]
        summary.status = "approved" if body.decision == "approve" else "rejected"
        summary.approved_by, summary.approved_at = user.sub, utcnow()
        audit(s, Base, user, body.decision, "summary", summary_id, patient_id=enc.patient_id, request=request)
        return row_dict(summary)


@app.post("/v1/encounters/triage-notes", status_code=201, tags=["triage"])
def save_triage_note(body: TriageNoteIn, request: Request, user=Depends(require_role("nurse", "doctor"))):
    with db.session() as s:
        note = TriageNote(**body.model_dump())
        s.add(note)
        s.flush()
        audit(s, Base, user, "create", "triage_note", str(note.id), patient_id=body.patient_id, request=request)
        return row_dict(note)
