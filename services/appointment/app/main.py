"""Appointment service: search, book, reschedule, cancel, check-in, waiting list
(APP-1..3). Double booking is prevented by the slot_locks primary key: under
concurrent requests exactly one insert wins and the rest receive 409."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi import Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ensure_patient_scope, require_role
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.http import client
from common.logging import log_event
from common.privacy import patient_ref
from common.telemetry import inc, observe

SERVICE = "appointment-service"
Base = make_base()


class Appointment(Base):
    __tablename__ = "appointments"
    appointment_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    department: Mapped[str] = mapped_column(String(32))
    slot_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    slot_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="booked")
    channel: Mapped[str] = mapped_column(String(16), default="portal")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consultation_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SlotLock(Base):
    """One row per booked slot: the primary key is the double-booking guard."""
    __tablename__ = "slot_locks"
    slot_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    appointment_id: Mapped[str] = mapped_column(String(16))


class WaitlistEntry(Base):
    __tablename__ = "waitlist"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    department: Mapped[str] = mapped_column(String(32))
    preferred_date: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), default="waiting")  # waiting, offered, booked
    offered_slot_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("appointment", Base)
app = create_app(SERVICE, db, title="Appointment Service")
doctors = client("doctor_staff")

CHANNELS = ("agent", "portal", "reception")


class BookRequest(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    slot_id: str = Field(max_length=32)
    channel: str = Field(default="portal", pattern="^(agent|portal|reception)$")


class RescheduleRequest(BaseModel):
    slot_id: str = Field(max_length=32)


class WalkInRequest(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    department: str


class WaitlistRequest(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    department: str
    preferred_date: date


def _new_id() -> str:
    return "A-" + uuid.uuid4().hex[:8].upper()


def _event_data(a: Appointment, **extra) -> dict:
    return {"appointment_id": a.appointment_id, "patient_id": a.patient_id, "doctor_id": a.doctor_id,
            "department": a.department, "slot_id": a.slot_id,
            "slot": a.slot_start.isoformat(timespec="minutes") if a.slot_start else None, "channel": a.channel,
            **extra}


def _fetch_free_slot(slot_id: str) -> dict:
    slot = doctors.get(f"/v1/slots/{slot_id}", as_service=True)
    if slot["status"] == "blocked":
        raise AppError("CONFLICT", "Slot is not available")
    if datetime.fromisoformat(slot["start"]) < datetime.now():
        raise AppError("VALIDATION_ERROR", "Slot is in the past")
    return slot


def _offer_to_waitlist(s, slot: dict | None) -> dict | None:
    """When a slot is released, offer it to the first waiting patient for that department and date."""
    if not slot:
        return None
    entry = (s.query(WaitlistEntry).filter_by(department=slot["department"], status="waiting",
                                              preferred_date=slot["start"][:10]).order_by(WaitlistEntry.id).first())
    if entry is None:
        return None
    entry.status, entry.offered_slot_id = "offered", slot["slot_id"]
    return {"patient_id": entry.patient_id, "slot_id": slot["slot_id"], "waitlist_id": entry.id}


def _get(s, appointment_id: str) -> Appointment:
    a = s.get(Appointment, appointment_id)
    if a is None:
        raise not_found("Appointment")
    return a


@app.get("/v1/appointments/slots", tags=["appointments"])
def free_slots(department: str, day: date = Query(alias="date"),
               part: str | None = Query(default=None, pattern="^(morning|afternoon)$"), limit: int = Query(10, le=50),
               user=Depends(require_role("patient", "receptionist", "doctor", "nurse", "administrator"))):
    """Search free slots: the doctor's availability minus slots locked here."""
    params = {"department": department, "date": day.isoformat(), "status": "free", "limit": 100}
    if part:
        params["part"] = part
    slots = doctors.get("/v1/slots", params=params)
    with db.session() as s:
        locked = {sid for (sid,) in s.query(SlotLock.slot_id).filter(SlotLock.slot_id.in_([x["slot_id"] for x in slots]))}
    now = datetime.now()
    free = [x for x in slots if x["slot_id"] not in locked and datetime.fromisoformat(x["start"]) > now]
    return {"department": department, "date": day.isoformat(), "slots": free[:limit]}


@app.post("/v1/appointments", status_code=201, tags=["appointments"])
def book(body: BookRequest, request: Request, user=Depends(require_role("patient", "receptionist"))):
    ensure_patient_scope(user, body.patient_id, request)
    slot = _fetch_free_slot(body.slot_id)
    with db.session() as s:
        existing = s.query(Appointment).filter_by(patient_id=body.patient_id, slot_start=datetime.fromisoformat(
            slot["start"]), status="booked").first()
        if existing:
            raise AppError("CONFLICT", "Patient already has an appointment at this time")
        a = Appointment(appointment_id=_new_id(), patient_id=body.patient_id, doctor_id=slot["doctor_id"],
                        department=slot["department"], slot_id=slot["slot_id"],
                        slot_start=datetime.fromisoformat(slot["start"]), channel=body.channel)
        s.add(a)
        s.add(SlotLock(slot_id=slot["slot_id"], appointment_id=a.appointment_id))
        audit(s, Base, user, "create", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "AppointmentBooked", _event_data(a), patient_id=a.patient_id)
        result = row_dict(a)
    inc("sh.appointments.booked", channel=body.channel, department=slot["department"])
    log_event("appointment.booked", patient_ref=patient_ref(body.patient_id), operation="POST /v1/appointments",
              status=201, channel=body.channel, department=slot["department"])
    return result


@app.get("/v1/appointments", tags=["appointments"])
def list_appointments(request: Request, patient_id: str | None = None, day: date | None = Query(None, alias="date"),
                      status: str | None = None, department: str | None = None,
                      page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                      user=Depends(require_role("patient", "receptionist", "doctor", "nurse", "billing_officer",
                                                "administrator"))):
    if user.role == "patient":
        patient_id = user.patient_id
    with db.session() as s:
        q = s.query(Appointment)
        if patient_id:
            q = q.filter_by(patient_id=patient_id)
        if status:
            q = q.filter_by(status=status)
        if department:
            q = q.filter_by(department=department)
        if day:
            start = datetime.combine(day, datetime.min.time())
            q = q.filter(Appointment.slot_start >= start, Appointment.slot_start < start + timedelta(days=1))
        total = q.count()
        rows = q.order_by(Appointment.slot_start).offset((page - 1) * page_size).limit(page_size).all()
        return {"items": [row_dict(a) for a in rows], "page": page, "total": total}


@app.get("/v1/appointments/{appointment_id}", tags=["appointments"])
def get_appointment(appointment_id: str, request: Request,
                    user=Depends(require_role("patient", "receptionist", "doctor", "nurse", "billing_officer",
                                              "administrator"))):
    with db.session() as s:
        a = _get(s, appointment_id)
        ensure_patient_scope(user, a.patient_id, request)
        return row_dict(a)


@app.put("/v1/appointments/{appointment_id}", tags=["appointments"])
def reschedule(appointment_id: str, body: RescheduleRequest, request: Request,
               user=Depends(require_role("patient", "receptionist"))):
    new_slot = _fetch_free_slot(body.slot_id)
    with db.session() as s:
        a = _get(s, appointment_id)
        ensure_patient_scope(user, a.patient_id, request)
        if a.status != "booked":
            raise AppError("CONFLICT", f"Cannot reschedule an appointment that is {a.status}")
        old_slot_id = a.slot_id
        s.add(SlotLock(slot_id=new_slot["slot_id"], appointment_id=a.appointment_id))
        lock = s.get(SlotLock, old_slot_id) if old_slot_id else None
        if lock:
            s.delete(lock)
        a.slot_id, a.slot_start = new_slot["slot_id"], datetime.fromisoformat(new_slot["start"])
        a.doctor_id, a.version = new_slot["doctor_id"], a.version + 1
        offer = None
        if old_slot_id:
            try:
                offer = _offer_to_waitlist(s, doctors.get(f"/v1/slots/{old_slot_id}", as_service=True))
            except AppError:
                offer = None
        audit(s, Base, user, "update", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "AppointmentRescheduled", _event_data(a, old_slot_id=old_slot_id, waitlist_offer=offer),
                      patient_id=a.patient_id)
        return row_dict(a)


@app.post("/v1/appointments/{appointment_id}/cancel", tags=["appointments"])
def cancel(appointment_id: str, request: Request, user=Depends(require_role("patient", "receptionist"))):
    with db.session() as s:
        a = _get(s, appointment_id)
        ensure_patient_scope(user, a.patient_id, request)
        if a.status != "booked":
            raise AppError("CONFLICT", f"Cannot cancel an appointment that is {a.status}")
        a.status, a.version = "cancelled", a.version + 1
        lock = s.get(SlotLock, a.slot_id) if a.slot_id else None
        if lock:
            s.delete(lock)
        offer = None
        if a.slot_id:
            try:
                offer = _offer_to_waitlist(s, doctors.get(f"/v1/slots/{a.slot_id}", as_service=True))
            except AppError:
                offer = None
        audit(s, Base, user, "cancel", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "AppointmentCancelled", _event_data(a, waitlist_offer=offer), patient_id=a.patient_id)
        return row_dict(a) | {"waitlist_offer": offer}


@app.post("/v1/appointments/{appointment_id}/checkin", tags=["appointments"])
def checkin(appointment_id: str, request: Request, user=Depends(require_role("receptionist", "nurse"))):
    with db.session() as s:
        a = _get(s, appointment_id)
        if a.status != "booked":
            raise AppError("CONFLICT", f"Cannot check in an appointment that is {a.status}")
        a.status, a.checked_in_at = "checked_in", utcnow()
        audit(s, Base, user, "checkin", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "PatientCheckedIn", _event_data(a, time=a.checked_in_at.isoformat()),
                      patient_id=a.patient_id)
        return row_dict(a)


@app.post("/v1/appointments/walk-in", status_code=201, tags=["appointments"])
def walk_in(body: WalkInRequest, request: Request, user=Depends(require_role("receptionist"))):
    """Register a walk-in visit: assign the first active doctor of the department and check in."""
    docs = doctors.get("/v1/doctors", params={"department": body.department})
    if not docs:
        raise AppError("VALIDATION_ERROR", "Unknown department or no doctor available")
    with db.session() as s:
        now = utcnow()
        a = Appointment(appointment_id=_new_id(), patient_id=body.patient_id, doctor_id=docs[0]["doctor_id"],
                        department=body.department, slot_start=now, status="checked_in", channel="reception",
                        checked_in_at=now)
        s.add(a)
        audit(s, Base, user, "create", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "PatientCheckedIn", _event_data(a, time=now.isoformat(), walk_in=True),
                      patient_id=a.patient_id)
        result = row_dict(a)
    inc("sh.appointments.booked", channel="reception", department=body.department)
    return result


@app.post("/v1/appointments/{appointment_id}/start", tags=["appointments"])
def start_consultation(appointment_id: str, user=Depends(require_role("doctor"))):
    with db.session() as s:
        a = _get(s, appointment_id)
        if a.status != "checked_in":
            raise AppError("CONFLICT", "Patient has not checked in")
        a.status, a.consultation_started_at = "in_consultation", utcnow()
        wait_ms = (a.consultation_started_at - a.checked_in_at).total_seconds() * 1000
        department = a.department
        result = row_dict(a)
    observe("sh.opd.wait_ms", wait_ms, department=department)
    return result | {"wait_ms": round(wait_ms)}


@app.post("/v1/appointments/{appointment_id}/no-show", tags=["appointments"])
def no_show(appointment_id: str, request: Request, user=Depends(require_role("receptionist"))):
    with db.session() as s:
        a = _get(s, appointment_id)
        if a.status != "booked":
            raise AppError("CONFLICT", "Only booked appointments can be marked no-show")
        a.status = "no_show"
        department = a.department
        audit(s, Base, user, "no_show", "appointment", a.appointment_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "AppointmentNoShow", _event_data(a), patient_id=a.patient_id)
    inc("sh.appointments.noshow", department=department)
    return {"appointment_id": appointment_id, "status": "no_show"}


@app.post("/v1/waitlist", status_code=201, tags=["waitlist"])
def join_waitlist(body: WaitlistRequest, request: Request, user=Depends(require_role("patient", "receptionist"))):
    ensure_patient_scope(user, body.patient_id, request)
    with db.session() as s:
        e = WaitlistEntry(patient_id=body.patient_id, department=body.department,
                          preferred_date=body.preferred_date.isoformat())
        s.add(e)
        s.flush()
        return row_dict(e)


@app.get("/v1/waitlist", tags=["waitlist"])
def list_waitlist(department: str | None = None, user=Depends(require_role("receptionist", "administrator"))):
    with db.session() as s:
        q = s.query(WaitlistEntry)
        if department:
            q = q.filter_by(department=department)
        return [row_dict(e) for e in q.order_by(WaitlistEntry.id)]


@app.get("/v1/appointments/stats/operations", tags=["operations"])
def operations_stats(user=Depends(require_role("administrator", "sre"))):
    """Aggregates only (no patient identifiers) for the Operations Agent and dashboards."""
    today = datetime.combine(date.today(), datetime.min.time())
    with db.session() as s:
        rows = s.query(Appointment).filter(Appointment.slot_start >= today - timedelta(days=30)).all()
    todays = [a for a in rows if a.slot_start and today <= a.slot_start < today + timedelta(days=1)]
    waiting = [a for a in todays if a.status == "checked_in"]
    now = utcnow()
    by_dept: dict = {}
    for a in waiting:
        d = by_dept.setdefault(a.department, {"waiting": 0, "longest_wait_min": 0})
        d["waiting"] += 1
        d["longest_wait_min"] = max(d["longest_wait_min"], round((now - a.checked_in_at).total_seconds() / 60))
    past = [a for a in rows if a.slot_start < today]
    noshow_rate = (sum(a.status == "no_show" for a in past) / len(past)) if past else 0.0
    upcoming_booked = sum(a.status == "booked" for a in todays)
    return {
        "date": date.today().isoformat(),
        "booked_today": len(todays),
        "checked_in_waiting": len(waiting),
        "waiting_by_department": by_dept,
        "noshow_rate_30d": round(noshow_rate, 3),
        "expected_noshows_today": round(upcoming_booked * noshow_rate, 1),
        "source": "appointment-service:/v1/appointments/stats/operations",
    }
