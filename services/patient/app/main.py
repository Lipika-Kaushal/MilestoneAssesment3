"""Patient service: registration, demographics, consent, search (PAT-1, PAT-2)."""
from __future__ import annotations

import json
import random
import re
from datetime import date, datetime

from fastapi import Depends, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ensure_patient_scope, require_role
from common.config import env_bool
from common.db import ServiceDB, audit, make_base, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from data import synthetic

SERVICE = "patient-service"
Base = make_base()


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (UniqueConstraint("name_key", "dob", "phone_key", name="uq_patient_identity"),)
    patient_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(128))
    name_key: Mapped[str] = mapped_column(String(128), index=True)
    dob: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(16))
    phone: Mapped[str] = mapped_column(String(32))
    phone_key: Mapped[str] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    address: Mapped[str | None] = mapped_column(String(256), nullable=True)
    insurance_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    purpose: Mapped[str] = mapped_column(String(64))
    granted: Mapped[bool] = mapped_column(Boolean)
    recorded_by: Mapped[str] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ContactHistory(Base):
    __tablename__ = "contact_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    changed_fields: Mapped[str] = mapped_column(String(256))
    changed_by_role: Mapped[str] = mapped_column(String(32))
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("patient", Base)
CONSENT_PURPOSES = {"treatment", "data_processing", "reminders", "ai_assistance", "preferences_memory"}


def _name_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def _phone_key(phone: str) -> str:
    return re.sub(r"\D", "", phone)[-10:]


def seed() -> None:
    if not env_bool("SEED_DATA", True):
        return
    with db.session() as s:
        for p in synthetic.patients():
            if s.get(Patient, p["patient_id"]) is None:
                s.add(Patient(patient_id=p["patient_id"], full_name=p["full_name"], name_key=_name_key(p["full_name"]),
                              dob=date.fromisoformat(p["dob"]), gender=p["gender"], phone=p["phone"],
                              phone_key=_phone_key(p["phone"]), email=p["email"], insurance_id=p["insurance_id"],
                              preferences={"language": "en", "reminder_channel": "sms"}))
                for purpose in ("treatment", "data_processing", "reminders", "ai_assistance"):
                    s.add(Consent(patient_id=p["patient_id"], purpose=purpose, granted=True, recorded_by="seed"))


app = create_app(SERVICE, db, title="Patient Service", startup=[seed])

STAFF_FULL = ("receptionist", "doctor", "nurse", "administrator")
STAFF_MINIMAL = ("lab_technician", "pharmacist", "billing_officer")


class RegisterPatient(BaseModel):
    full_name: str = Field(min_length=2, max_length=128)
    dob: date
    gender: str = Field(pattern="^(female|male|other|unknown)$")
    phone: str = Field(min_length=8, max_length=20, pattern=r"^\+?[\d\s-]+$")
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=256)
    insurance_id: str | None = Field(default=None, max_length=32)
    consents: dict[str, bool] = Field(default_factory=dict)

    @field_validator("dob")
    @classmethod
    def _dob(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("date of birth is in the future")
        return v


class UpdatePatient(BaseModel):
    phone: str | None = Field(default=None, min_length=8, max_length=20, pattern=r"^\+?[\d\s-]+$")
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=256)
    insurance_id: str | None = Field(default=None, max_length=32)


class Preferences(BaseModel):
    language: str | None = Field(default=None, pattern="^(en|hi|ta|te|bn|mr)$")
    reminder_channel: str | None = Field(default=None, pattern="^(sms|email)$")


def _view(p: Patient, minimal: bool = False) -> dict:
    base = {"patient_id": p.patient_id, "full_name": p.full_name, "dob": p.dob.isoformat(), "gender": p.gender}
    if minimal:
        return base
    return base | {"phone": p.phone, "email": p.email, "address": p.address, "insurance_id": p.insurance_id,
                   "created_at": p.created_at.isoformat()}


@app.post("/v1/patients", status_code=201, tags=["patients"])
def register(body: RegisterPatient, request: Request, user=Depends(require_role("receptionist", "administrator"))):
    if not body.consents.get("treatment"):
        raise AppError("VALIDATION_ERROR", "Treatment consent must be recorded at registration")
    with db.session() as s:
        dup = s.query(Patient).filter_by(name_key=_name_key(body.full_name), dob=body.dob,
                                         phone_key=_phone_key(body.phone)).first()
        if dup:
            raise AppError("CONFLICT", "A patient with the same name, date of birth and phone exists",
                           details={"patient_id": dup.patient_id})
        pid = None
        while pid is None or s.get(Patient, pid) is not None:
            pid = f"P-{random.randint(200000, 999999)}"
        s.add(Patient(patient_id=pid, full_name=body.full_name.strip(), name_key=_name_key(body.full_name),
                      dob=body.dob, gender=body.gender, phone=body.phone, phone_key=_phone_key(body.phone),
                      email=body.email, address=body.address, insurance_id=body.insurance_id,
                      preferences={"language": "en", "reminder_channel": "sms"}))
        for purpose, granted in body.consents.items():
            if purpose in CONSENT_PURPOSES:
                s.add(Consent(patient_id=pid, purpose=purpose, granted=granted, recorded_by=user.sub))
        audit(s, Base, user, "create", "patient", pid, patient_id=pid, purpose="registration", request=request)
        publish_event(s, Base, "PatientRegistered", {"patient_id": pid}, patient_id=pid)
    return {"patient_id": pid}


@app.get("/v1/patients", tags=["patients"])
def search(request: Request, q: str | None = Query(default=None, max_length=64), dob: date | None = None,
           page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
           user=Depends(require_role(*STAFF_FULL))):
    with db.session() as s:
        query = s.query(Patient)
        if q:
            query = query.filter(Patient.name_key.contains(_name_key(q)) | (Patient.patient_id == q.upper()))
        if dob:
            query = query.filter(Patient.dob == dob)
        total = query.count()
        rows = query.order_by(Patient.patient_id).offset((page - 1) * page_size).limit(page_size).all()
        audit(s, Base, user, "search", "patient", "search", purpose="lookup", request=request)
        return {"items": [_view(p, minimal=True) for p in rows], "page": page, "page_size": page_size, "total": total}


@app.get("/v1/patients/{patient_id}", tags=["patients"])
def get_patient(patient_id: str, request: Request,
                user=Depends(require_role("patient", *STAFF_FULL, *STAFF_MINIMAL))):
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        p = s.get(Patient, patient_id)
        if p is None:
            raise not_found("Patient")
        audit(s, Base, user, "read", "patient", patient_id, patient_id=patient_id, request=request)
        return _view(p, minimal=user.role in STAFF_MINIMAL)


@app.put("/v1/patients/{patient_id}", tags=["patients"])
def update_patient(patient_id: str, body: UpdatePatient, request: Request,
                   user=Depends(require_role("patient", "receptionist", "administrator"))):
    ensure_patient_scope(user, patient_id, request)
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise AppError("VALIDATION_ERROR", "Nothing to update")
    with db.session() as s:
        p = s.get(Patient, patient_id)
        if p is None:
            raise not_found("Patient")
        for key, value in changes.items():
            setattr(p, key, value)
        if "phone" in changes:
            p.phone_key = _phone_key(changes["phone"])
        p.updated_at = utcnow()
        s.add(ContactHistory(patient_id=patient_id, changed_fields=",".join(sorted(changes)), changed_by_role=user.role))
        audit(s, Base, user, "update", "patient", patient_id, patient_id=patient_id, purpose="contact_update",
              request=request)
        return _view(p)


@app.get("/v1/patients/{patient_id}/contact", tags=["patients"])
def contact(patient_id: str, request: Request, user=Depends(require_role("patient", "receptionist"))):
    """Contact details for the notification service (service token) or the patient."""
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        p = s.get(Patient, patient_id)
        if p is None:
            raise not_found("Patient")
        reminders = s.query(Consent).filter_by(patient_id=patient_id, purpose="reminders").order_by(
            Consent.id.desc()).first()
        audit(s, Base, user, "read", "patient_contact", patient_id, patient_id=patient_id, purpose="notification",
              request=request)
        return {"patient_id": p.patient_id, "phone": p.phone, "email": p.email,
                "reminder_channel": (p.preferences or {}).get("reminder_channel", "sms"),
                "language": (p.preferences or {}).get("language", "en"),
                "reminders_consent": bool(reminders and reminders.granted)}


@app.post("/v1/patients/{patient_id}/consents", status_code=201, tags=["consent"])
def record_consent(patient_id: str, consents: dict[str, bool], request: Request,
                   user=Depends(require_role("patient", "receptionist"))):
    ensure_patient_scope(user, patient_id, request)
    unknown = set(consents) - CONSENT_PURPOSES
    if unknown:
        raise AppError("VALIDATION_ERROR", "Unknown consent purpose", details={"purposes": sorted(unknown)})
    with db.session() as s:
        if s.get(Patient, patient_id) is None:
            raise not_found("Patient")
        for purpose, granted in consents.items():
            s.add(Consent(patient_id=patient_id, purpose=purpose, granted=granted, recorded_by=user.sub))
        audit(s, Base, user, "update", "consent", patient_id, patient_id=patient_id, request=request)
    return {"patient_id": patient_id, "recorded": sorted(consents)}


@app.get("/v1/patients/{patient_id}/consents", tags=["consent"])
def list_consents(patient_id: str, request: Request,
                  user=Depends(require_role("patient", "receptionist", "doctor", "administrator"))):
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        rows = s.query(Consent).filter_by(patient_id=patient_id).order_by(Consent.id).all()
        latest = {r.purpose: r.granted for r in rows}
        return {"patient_id": patient_id, "consents": latest}


@app.get("/v1/patients/{patient_id}/preferences", tags=["memory"])
def get_preferences(patient_id: str, request: Request, user=Depends(require_role("patient", "receptionist"))):
    """Long-term agent memory: only non-clinical preferences, only with consent."""
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        p = s.get(Patient, patient_id)
        if p is None:
            raise not_found("Patient")
        return {"patient_id": patient_id, "preferences": p.preferences or {}}


@app.put("/v1/patients/{patient_id}/preferences", tags=["memory"])
def put_preferences(patient_id: str, body: Preferences, request: Request,
                    user=Depends(require_role("patient", "receptionist"))):
    ensure_patient_scope(user, patient_id, request)
    with db.session() as s:
        p = s.get(Patient, patient_id)
        if p is None:
            raise not_found("Patient")
        consent = s.query(Consent).filter_by(patient_id=patient_id, purpose="preferences_memory").order_by(
            Consent.id.desc()).first()
        if not (consent and consent.granted) and user.role != "receptionist":
            raise AppError("VALIDATION_ERROR", "Consent for remembering preferences has not been given")
        p.preferences = {**(p.preferences or {}), **body.model_dump(exclude_none=True)}
        audit(s, Base, user, "update", "preferences", patient_id, patient_id=patient_id, request=request)
        return {"patient_id": patient_id, "preferences": json.loads(json.dumps(p.preferences))}
