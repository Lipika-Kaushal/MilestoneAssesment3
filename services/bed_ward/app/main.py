"""Bed and Ward service: wards, beds, admission, transfer, discharge,
occupancy (BED-1). A bed belongs to one patient at a time: allocation is a
conditional update that only succeeds while the bed is free."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String, update
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import require_role
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.logging import log_event
from common.telemetry import set_gauge
from data import synthetic

SERVICE = "bed-ward-service"
Base = make_base()


class Ward(Base):
    __tablename__ = "wards"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    daily_rate: Mapped[int] = mapped_column(Integer)


class Bed(Base):
    __tablename__ = "beds"
    bed_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    ward: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="free")  # free, occupied, cleaning, blocked
    patient_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    admission_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Admission(Base):
    __tablename__ = "admissions"
    admission_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    encounter_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    department: Mapped[str] = mapped_column(String(32), default="general_medicine")
    bed_id: Mapped[str] = mapped_column(String(16))
    ward: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="admitted")  # admitted, discharged, cancelled
    admitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


db = ServiceDB("bed_ward", Base)


def seed() -> None:
    with db.session() as s:
        for code, (name, beds, rate) in synthetic.WARDS.items():
            if s.get(Ward, code) is None:
                s.add(Ward(code=code, name=name, daily_rate=rate))
                for i in range(1, beds + 1):
                    s.add(Bed(bed_id=f"{code}-{i:02d}", ward=code))
    publish_occupancy()


def occupancy() -> dict:
    with db.session() as s:
        out = {}
        for ward in s.query(Ward):
            beds = s.query(Bed).filter_by(ward=ward.code).all()
            occupied = sum(b.status == "occupied" for b in beds)
            out[ward.code] = {"name": ward.name, "beds": len(beds), "occupied": occupied,
                              "free": sum(b.status == "free" for b in beds),
                              "ratio": round(occupied / len(beds), 3) if beds else 0.0}
        return out


def publish_occupancy() -> int:
    for ward, row in occupancy().items():
        set_gauge("sh.beds.occupancy_ratio", row["ratio"], ward=ward)
    return 0


app = create_app(SERVICE, db, title="Bed and Ward Service", startup=[seed])


class AdmitIn(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    ward: str
    encounter_id: str | None = None
    department: str = "general_medicine"
    bed_id: str | None = None


class TransferIn(BaseModel):
    bed_id: str


class BedStatusIn(BaseModel):
    status: str = Field(pattern="^(free|cleaning|blocked)$")


def _admission(s, admission_id: str) -> Admission:
    a = s.get(Admission, admission_id)
    if a is None:
        raise not_found("Admission")
    return a


def _allocate(s, bed_id: str, patient_id: str, admission_id: str) -> bool:
    res = s.execute(update(Bed).where(Bed.bed_id == bed_id, Bed.status == "free")
                    .values(status="occupied", patient_id=patient_id, admission_id=admission_id, updated_at=utcnow()))
    return res.rowcount == 1


def _release(s, bed_id: str) -> None:
    s.execute(update(Bed).where(Bed.bed_id == bed_id)
              .values(status="free", patient_id=None, admission_id=None, updated_at=utcnow()))


@app.get("/v1/wards", tags=["wards"])
def wards(user=Depends(require_role("nurse", "doctor", "receptionist", "administrator"))):
    return occupancy()


@app.get("/v1/occupancy", tags=["wards"])
def get_occupancy(user=Depends(require_role("nurse", "doctor", "receptionist", "administrator", "sre"))):
    occ = occupancy()
    total = sum(w["beds"] for w in occ.values())
    occupied = sum(w["occupied"] for w in occ.values())
    return {"wards": occ, "total_beds": total, "occupied": occupied,
            "ratio": round(occupied / total, 3) if total else 0.0, "source": "bed-ward-service:/v1/occupancy"}


@app.get("/v1/beds", tags=["beds"])
def beds(ward: str | None = None, status: str | None = None,
         user=Depends(require_role("nurse", "doctor", "receptionist", "administrator"))):
    with db.session() as s:
        q = s.query(Bed)
        if ward:
            q = q.filter_by(ward=ward)
        if status:
            q = q.filter_by(status=status)
        return [row_dict(b, exclude=("patient_id",)) for b in q.order_by(Bed.bed_id)]


@app.put("/v1/beds/{bed_id}", tags=["beds"])
def set_bed_status(bed_id: str, body: BedStatusIn, user=Depends(require_role("nurse", "administrator"))):
    with db.session() as s:
        bed = s.get(Bed, bed_id)
        if bed is None:
            raise not_found("Bed")
        if bed.status == "occupied":
            raise AppError("CONFLICT", "Discharge or transfer the patient first")
        bed.status, bed.updated_at = body.status, utcnow()
        result = row_dict(bed, exclude=("patient_id",))
    publish_occupancy()
    return result


@app.post("/v1/admissions", status_code=201, tags=["admissions"])
def admit(body: AdmitIn, request: Request, user=Depends(require_role("nurse", "doctor", "administrator"))):
    with db.session() as s:
        if s.get(Ward, body.ward) is None:
            raise AppError("VALIDATION_ERROR", "Unknown ward")
        if s.query(Admission).filter_by(patient_id=body.patient_id, status="admitted").first():
            raise AppError("CONFLICT", "Patient is already admitted")
        admission_id = "ADM-" + uuid.uuid4().hex[:8].upper()
        candidates = [body.bed_id] if body.bed_id else [
            b.bed_id for b in s.query(Bed).filter_by(ward=body.ward, status="free").order_by(Bed.bed_id)]
        bed_id = next((b for b in candidates if _allocate(s, b, body.patient_id, admission_id)), None)
        if bed_id is None:
            raise AppError("CONFLICT", "No free bed available in this ward")
        a = Admission(admission_id=admission_id, patient_id=body.patient_id, encounter_id=body.encounter_id,
                      department=body.department, bed_id=bed_id, ward=body.ward)
        s.add(a)
        audit(s, Base, user, "admit", "admission", admission_id, patient_id=body.patient_id, request=request)
        publish_event(s, Base, "PatientAdmitted", {"admission_id": admission_id, "bed_id": bed_id, "ward": body.ward,
                                                   "patient_id": body.patient_id, "encounter_id": body.encounter_id,
                                                   "department": body.department}, patient_id=body.patient_id)
        log_event("saga.admission.step", step="admitted", admission_id=admission_id)
        result = row_dict(a)
    publish_occupancy()
    return result


@app.get("/v1/admissions", tags=["admissions"])
def list_admissions(status: str | None = None, patient_id: str | None = None,
                    user=Depends(require_role("nurse", "doctor", "administrator", "billing_officer"))):
    with db.session() as s:
        q = s.query(Admission)
        if status:
            q = q.filter_by(status=status)
        if patient_id:
            q = q.filter_by(patient_id=patient_id)
        return [row_dict(a) for a in q.order_by(Admission.admitted_at.desc())]


@app.get("/v1/admissions/{admission_id}", tags=["admissions"])
def get_admission(admission_id: str, user=Depends(require_role("nurse", "doctor", "administrator", "billing_officer"))):
    with db.session() as s:
        return row_dict(_admission(s, admission_id))


@app.post("/v1/admissions/{admission_id}/transfer", tags=["admissions"])
def transfer(admission_id: str, body: TransferIn, request: Request, user=Depends(require_role("nurse"))):
    with db.session() as s:
        a = _admission(s, admission_id)
        if a.status != "admitted":
            raise AppError("CONFLICT", "Admission is not active")
        new_bed = s.get(Bed, body.bed_id)
        if new_bed is None:
            raise not_found("Bed")
        if not _allocate(s, body.bed_id, a.patient_id, admission_id):
            raise AppError("CONFLICT", "Target bed is not free")
        old = a.bed_id
        _release(s, old)
        a.bed_id, a.ward = body.bed_id, new_bed.ward
        audit(s, Base, user, "transfer", "admission", admission_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "PatientTransferred", {"admission_id": admission_id, "bed_id": body.bed_id,
                                                      "from_bed_id": old, "patient_id": a.patient_id},
                      patient_id=a.patient_id)
        result = row_dict(a)
    publish_occupancy()
    return result


@app.post("/v1/admissions/{admission_id}/discharge", tags=["admissions"])
def discharge(admission_id: str, request: Request, user=Depends(require_role("nurse", "doctor"))):
    with db.session() as s:
        a = _admission(s, admission_id)
        if a.status != "admitted":
            raise AppError("CONFLICT", "Admission is not active")
        a.status, a.discharged_at = "discharged", utcnow()
        days = max(1, (a.discharged_at.date() - a.admitted_at.date()).days)
        _release(s, a.bed_id)
        audit(s, Base, user, "discharge", "admission", admission_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "PatientDischarged", {"admission_id": admission_id, "bed_id": a.bed_id, "ward": a.ward,
                                                     "days": days, "patient_id": a.patient_id,
                                                     "encounter_id": a.encounter_id}, patient_id=a.patient_id)
        log_event("saga.admission.step", step="discharged", admission_id=admission_id)
        result = row_dict(a) | {"days": days}
    publish_occupancy()
    return result


@app.post("/v1/admissions/{admission_id}/cancel", tags=["admissions"])
def cancel_admission(admission_id: str, request: Request, user=Depends(require_role("nurse", "administrator"))):
    """Saga compensation: release the bed and tell Billing to void open charges."""
    with db.session() as s:
        a = _admission(s, admission_id)
        if a.status != "admitted":
            raise AppError("CONFLICT", "Only an active admission can be cancelled")
        a.status = "cancelled"
        _release(s, a.bed_id)
        audit(s, Base, user, "cancel", "admission", admission_id, patient_id=a.patient_id, request=request)
        publish_event(s, Base, "AdmissionCancelled", {"admission_id": admission_id, "bed_id": a.bed_id,
                                                      "patient_id": a.patient_id}, patient_id=a.patient_id)
        log_event("saga.admission.step", step="cancelled", admission_id=admission_id)
        result = row_dict(a)
    publish_occupancy()
    return result
