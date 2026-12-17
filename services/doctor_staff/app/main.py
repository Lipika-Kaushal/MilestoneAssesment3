"""Doctor and Staff service: departments, doctors, weekly schedules, slots (DOC-1)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from fastapi import Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ROLES, require_role
from common.config import env_bool, env_int
from common.db import ServiceDB, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.logging import log_event
from data import synthetic

SERVICE = "doctor-staff-service"
Base = make_base()


class Department(Base):
    __tablename__ = "departments"
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))


class Doctor(Base):
    __tablename__ = "doctors"
    doctor_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    department: Mapped[str] = mapped_column(String(32), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Schedule(Base):
    __tablename__ = "schedules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doctor_id: Mapped[str] = mapped_column(String(16), index=True)
    weekday: Mapped[int] = mapped_column(Integer)
    start: Mapped[str] = mapped_column(String(5))
    end: Mapped[str] = mapped_column(String(5))
    slot_minutes: Mapped[int] = mapped_column(Integer, default=30)


class Slot(Base):
    __tablename__ = "slots"
    slot_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    doctor_id: Mapped[str] = mapped_column(String(16), index=True)
    department: Mapped[str] = mapped_column(String(32), index=True)
    start: Mapped[datetime] = mapped_column(DateTime, index=True)
    end: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="free")  # free, booked, blocked
    appointment_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("doctor_staff", Base)


def _slot_id(doctor_id: str, start: datetime) -> str:
    return f"S-{doctor_id}-{start:%Y%m%d%H%M}"


def ensure_slots(day: date) -> int:
    """Generate slots for one date from the weekly schedules (idempotent)."""
    created = 0
    with db.session() as s:
        existing = {sid for (sid,) in s.query(Slot.slot_id).filter(
            Slot.start >= datetime.combine(day, time.min), Slot.start < datetime.combine(day + timedelta(days=1), time.min))}
        doctors = {d.doctor_id: d for d in s.query(Doctor).filter_by(active=True)}
        for sch in s.query(Schedule).filter_by(weekday=day.weekday()):
            doc = doctors.get(sch.doctor_id)
            if doc is None:
                continue
            cursor = datetime.combine(day, time.fromisoformat(sch.start))
            end = datetime.combine(day, time.fromisoformat(sch.end))
            while cursor + timedelta(minutes=sch.slot_minutes) <= end:
                sid = _slot_id(doc.doctor_id, cursor)
                if sid not in existing:
                    s.add(Slot(slot_id=sid, doctor_id=doc.doctor_id, department=doc.department, start=cursor,
                               end=cursor + timedelta(minutes=sch.slot_minutes)))
                    existing.add(sid)
                    created += 1
                cursor += timedelta(minutes=sch.slot_minutes)
    return created


def seed() -> None:
    if not env_bool("SEED_DATA", True):
        return
    with db.session() as s:
        for code, name in synthetic.DEPARTMENTS.items():
            if s.get(Department, code) is None:
                s.add(Department(code=code, name=name))
        for doctor_id, name, dept in synthetic.DOCTORS:
            if s.get(Doctor, doctor_id) is None:
                s.add(Doctor(doctor_id=doctor_id, name=name, department=dept))
                # Emergency works every day; others Monday to Saturday.
                days = range(7) if dept == "emergency" else range(6)
                for wd in days:
                    for start, end in synthetic.SESSIONS:
                        s.add(Schedule(doctor_id=doctor_id, weekday=wd, start=start, end=end,
                                       slot_minutes=synthetic.SLOT_MINUTES))
    today = date.today()
    for offset in range(env_int("SLOT_HORIZON_DAYS", 14)):
        ensure_slots(today + timedelta(days=offset))


def _ensure_quietly(day: date) -> None:
    try:
        ensure_slots(day)
    except AppError as exc:  # a parallel request generated them first
        if exc.code != "DB_CONFLICT":
            raise


# --- event handlers: keep slot status in step with the Appointment service --------

def _set_status(s, slot_id: str | None, status: str, appointment_id: str | None) -> None:
    slot = s.get(Slot, slot_id) if slot_id else None
    if slot is not None and slot.status != "blocked":
        slot.status, slot.appointment_id, slot.updated_at = status, appointment_id, utcnow()


def on_booked(event, s):
    d = event["data"]
    _set_status(s, d.get("slot_id"), "booked", d["appointment_id"])


def on_cancelled(event, s):
    _set_status(s, event["data"].get("slot_id"), "free", None)


def on_rescheduled(event, s):
    d = event["data"]
    _set_status(s, d.get("old_slot_id"), "free", None)
    _set_status(s, d.get("slot_id"), "booked", d["appointment_id"])


app = create_app(SERVICE, db, title="Doctor and Staff Service", startup=[seed],
                 handlers={"AppointmentBooked": on_booked, "AppointmentCancelled": on_cancelled,
                           "AppointmentRescheduled": on_rescheduled})

ANY_ROLE = tuple(r for r in ROLES if r != "service")


class CreateDoctor(BaseModel):
    doctor_id: str = Field(pattern=r"^D-\d{2,4}$")
    name: str = Field(min_length=3, max_length=64)
    department: str


class ScheduleIn(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start: str = Field(pattern=r"^\d{2}:\d{2}$")
    end: str = Field(pattern=r"^\d{2}:\d{2}$")
    slot_minutes: int = Field(default=30, ge=10, le=120)


class CreateSlot(BaseModel):
    doctor_id: str
    start: datetime
    minutes: int = Field(default=30, ge=10, le=120)


@app.get("/v1/departments", tags=["departments"])
def departments(user=Depends(require_role(*ANY_ROLE))):
    with db.session() as s:
        return [row_dict(d) for d in s.query(Department).order_by(Department.code)]


@app.get("/v1/doctors", tags=["doctors"])
def doctors(department: str | None = None, user=Depends(require_role(*ANY_ROLE))):
    with db.session() as s:
        q = s.query(Doctor).filter_by(active=True)
        if department:
            q = q.filter_by(department=department)
        return [row_dict(d) for d in q.order_by(Doctor.doctor_id)]


@app.get("/v1/doctors/{doctor_id}", tags=["doctors"])
def doctor(doctor_id: str, user=Depends(require_role(*ANY_ROLE))):
    with db.session() as s:
        d = s.get(Doctor, doctor_id)
        if d is None:
            raise not_found("Doctor")
        return row_dict(d)


@app.post("/v1/doctors", status_code=201, tags=["doctors"])
def create_doctor(body: CreateDoctor, user=Depends(require_role("administrator"))):
    with db.session() as s:
        if s.get(Department, body.department) is None:
            raise AppError("VALIDATION_ERROR", "Unknown department")
        s.add(Doctor(doctor_id=body.doctor_id, name=body.name, department=body.department))
    log_event("doctor.created", doctor_id=body.doctor_id)
    return {"doctor_id": body.doctor_id}


@app.post("/v1/doctors/{doctor_id}/schedule", status_code=201, tags=["doctors"])
def add_schedule(doctor_id: str, body: ScheduleIn, user=Depends(require_role("administrator"))):
    with db.session() as s:
        if s.get(Doctor, doctor_id) is None:
            raise not_found("Doctor")
        s.add(Schedule(doctor_id=doctor_id, **body.model_dump()))
    return {"doctor_id": doctor_id, "weekday": body.weekday}


@app.get("/v1/doctors/{doctor_id}/slots", tags=["slots"])
def doctor_slots(doctor_id: str, day: date = Query(alias="date"), user=Depends(require_role(*ANY_ROLE))):
    _ensure_quietly(day)
    with db.session() as s:
        rows = s.query(Slot).filter(Slot.doctor_id == doctor_id, Slot.start >= datetime.combine(day, time.min),
                                    Slot.start < datetime.combine(day + timedelta(days=1), time.min))
        return [row_dict(r) for r in rows.order_by(Slot.start)]


@app.get("/v1/slots", tags=["slots"])
def search_slots(department: str | None = None, day: date = Query(alias="date"),
                 part: str | None = Query(default=None, pattern="^(morning|afternoon)$"),
                 status: str | None = Query(default="free"), doctor_id: str | None = None,
                 limit: int = Query(50, ge=1, le=200), user=Depends(require_role(*ANY_ROLE))):
    _ensure_quietly(day)
    with db.session() as s:
        q = s.query(Slot).filter(Slot.start >= datetime.combine(day, time.min),
                                 Slot.start < datetime.combine(day + timedelta(days=1), time.min))
        if department:
            q = q.filter(Slot.department == department)
        if doctor_id:
            q = q.filter(Slot.doctor_id == doctor_id)
        if status:
            q = q.filter(Slot.status == status)
        if part == "morning":
            q = q.filter(Slot.start < datetime.combine(day, time(13, 0)))
        elif part == "afternoon":
            q = q.filter(Slot.start >= datetime.combine(day, time(13, 0)))
        names = {d.doctor_id: d.name for d in s.query(Doctor)}
        return [row_dict(r) | {"doctor_name": names.get(r.doctor_id)} for r in q.order_by(Slot.start).limit(limit)]


@app.get("/v1/slots/{slot_id}", tags=["slots"])
def get_slot(slot_id: str, user=Depends(require_role(*ANY_ROLE))):
    with db.session() as s:
        slot = s.get(Slot, slot_id)
        if slot is None:
            raise not_found("Slot")
        return row_dict(slot)


@app.post("/v1/slots", status_code=201, tags=["slots"])
def create_slot(body: CreateSlot, user=Depends(require_role("administrator"))):
    with db.session() as s:
        doc = s.get(Doctor, body.doctor_id)
        if doc is None:
            raise not_found("Doctor")
        sid = _slot_id(doc.doctor_id, body.start)
        s.add(Slot(slot_id=sid, doctor_id=doc.doctor_id, department=doc.department, start=body.start,
                   end=body.start + timedelta(minutes=body.minutes)))
    return {"slot_id": sid}


@app.put("/v1/slots/{slot_id}/block", tags=["slots"])
def block_slot(slot_id: str, blocked: bool = True, user=Depends(require_role("administrator"))):
    with db.session() as s:
        slot = s.get(Slot, slot_id)
        if slot is None:
            raise not_found("Slot")
        if slot.status == "booked" and blocked:
            raise AppError("CONFLICT", "Slot is booked; cancel the appointment first")
        slot.status = "blocked" if blocked else "free"
        return row_dict(slot)
