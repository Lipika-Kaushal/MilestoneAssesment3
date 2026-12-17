"""Pharmacy and Inventory service: verification queue, pharmacist decision
(approve or override with reason), dispensing, stock and reorder levels (PHA-1, AG-5)."""
from __future__ import annotations

import math

from datetime import datetime

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Float, Integer, String, update
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import require_role
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.logging import log_event
from common.telemetry import inc
from data import synthetic

SERVICE = "pharmacy-service"
Base = make_base()


class Drug(Base):
    __tablename__ = "drugs"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))
    unit_price: Mapped[float] = mapped_column(Float)
    stock: Mapped[int] = mapped_column(Integer)
    reorder_level: Mapped[int] = mapped_column(Integer)
    allergy_class: Mapped[str | None] = mapped_column(String(32), nullable=True)
    max_daily_mg: Mapped[float] = mapped_column(Float)
    unit_mg: Mapped[float] = mapped_column(Float)


class QueuedPrescription(Base):
    __tablename__ = "prescriptions"
    prescription_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(16))
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    items: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    safety_warnings: Mapped[list] = mapped_column(JSON, default=list)
    decision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Dispense(Base):
    __tablename__ = "dispenses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prescription_id: Mapped[str] = mapped_column(String(16), unique=True)
    items: Mapped[list] = mapped_column(JSON)
    dispensed_by: Mapped[str] = mapped_column(String(64))
    dispensed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("pharmacy", Base)


def seed() -> None:
    with db.session() as s:
        for code, (name, cat, price, stock, reorder, allergy, max_mg, unit_mg) in synthetic.DRUGS.items():
            if s.get(Drug, code) is None:
                s.add(Drug(code=code, name=name, category=cat, unit_price=price, stock=stock, reorder_level=reorder,
                           allergy_class=allergy, max_daily_mg=max_mg, unit_mg=unit_mg))


def on_prescription(event, s):
    d = event["data"]
    if s.get(QueuedPrescription, d["prescription_id"]) is None:
        s.add(QueuedPrescription(prescription_id=d["prescription_id"], encounter_id=d["encounter_id"],
                                 patient_id=d["patient_id"], doctor_id=d.get("doctor_id"), items=d["items"]))


app = create_app(SERVICE, db, title="Pharmacy and Inventory Service", startup=[seed],
                 handlers={"PrescriptionIssued": on_prescription})


class Warning_(BaseModel):
    kind: str = Field(pattern="^(interaction|allergy|dose|stock)$")
    severity: str = Field(pattern="^(major|moderate|minor|info)$")
    message: str = Field(max_length=500)
    source: str = Field(max_length=64)
    drugs: list[str] = Field(default_factory=list)


class WarningsIn(BaseModel):
    warnings: list[Warning_] = Field(max_length=30)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|override|reject)$")
    reason: str | None = Field(default=None, max_length=256)


class DispenseIn(BaseModel):
    prescription_id: str


class RestockIn(BaseModel):
    quantity: int = Field(gt=0, le=100000)


def quantity_for(item: dict, drug: Drug) -> int:
    """Units to dispense: dose per administration / unit strength, times frequency and days."""
    per_dose = math.ceil(item["dose_mg"] / drug.unit_mg)
    return per_dose * item["frequency_per_day"] * item["days"]


def _rx(s, prescription_id: str) -> QueuedPrescription:
    rx = s.get(QueuedPrescription, prescription_id)
    if rx is None:
        raise not_found("Prescription")
    return rx


@app.get("/v1/pharmacy/drugs", tags=["inventory"])
def drugs(user=Depends(require_role("pharmacist", "doctor", "administrator"))):
    with db.session() as s:
        return [row_dict(d) for d in s.query(Drug).order_by(Drug.code)]


@app.get("/v1/pharmacy/queue", tags=["queue"])
def queue(status: str = "pending", user=Depends(require_role("pharmacist"))):
    with db.session() as s:
        return [row_dict(r) for r in s.query(QueuedPrescription).filter_by(status=status).order_by(
            QueuedPrescription.received_at)]


@app.get("/v1/pharmacy/prescriptions/{prescription_id}", tags=["queue"])
def get_rx(prescription_id: str, request: Request, user=Depends(require_role("pharmacist", "doctor"))):
    with db.session() as s:
        rx = _rx(s, prescription_id)
        audit(s, Base, user, "read", "prescription", prescription_id, patient_id=rx.patient_id, request=request)
        return row_dict(rx)


@app.post("/v1/pharmacy/prescriptions/{prescription_id}/warnings", tags=["queue"])
def attach_warnings(prescription_id: str, body: WarningsIn, user=Depends(require_role("pharmacist"))):
    """Pharmacy Safety Agent attaches its (L1) warnings; the pharmacist still decides."""
    with db.session() as s:
        rx = _rx(s, prescription_id)
        rx.safety_warnings = [w.model_dump() for w in body.warnings]
        return {"prescription_id": prescription_id, "warnings": len(body.warnings)}


@app.post("/v1/pharmacy/prescriptions/{prescription_id}/decision", tags=["queue"])
def decide(prescription_id: str, body: DecisionIn, request: Request,
           user=Depends(require_role("pharmacist", allow_service=False))):
    with db.session() as s:
        rx = _rx(s, prescription_id)
        if rx.status not in ("pending",):
            raise AppError("CONFLICT", f"Prescription is {rx.status}")
        major = [w for w in rx.safety_warnings or [] if w.get("severity") == "major"]
        if body.decision == "approve" and major:
            raise AppError("VALIDATION_ERROR", "Major warnings exist: override with a reason or reject",
                           details={"warnings": len(major)})
        if body.decision in ("override", "reject") and not (body.reason and len(body.reason.strip()) >= 5):
            raise AppError("VALIDATION_ERROR", "A reason is required to override or reject")
        rx.status = {"approve": "verified", "override": "verified", "reject": "rejected"}[body.decision]
        rx.decision, rx.decision_reason, rx.decided_by = body.decision, body.reason, user.sub
        audit(s, Base, user, body.decision, "prescription", prescription_id, patient_id=rx.patient_id,
              purpose="verification", request=request)
        return row_dict(rx)


@app.post("/v1/pharmacy/dispense", status_code=201, tags=["dispense"])
def dispense(body: DispenseIn, request: Request, user=Depends(require_role("pharmacist", allow_service=False))):
    low_stock = []
    with db.session() as s:
        rx = _rx(s, body.prescription_id)
        if rx.status != "verified":
            raise AppError("CONFLICT", "Prescription must be verified before dispensing")
        lines = []
        for item in rx.items:
            drug = s.get(Drug, item["drug_code"])
            qty = quantity_for(item, drug)
            # Conditional update: never let stock go negative under concurrency.
            res = s.execute(update(Drug).where(Drug.code == drug.code, Drug.stock >= qty)
                            .values(stock=Drug.stock - qty))
            if res.rowcount != 1:
                raise AppError("CONFLICT", "Insufficient stock", details={"drug_code": drug.code})
            s.refresh(drug)
            lines.append({"drug_code": drug.code, "quantity": qty, "unit_price": drug.unit_price,
                          "amount": round(qty * drug.unit_price, 2)})
            if drug.stock <= drug.reorder_level:
                low_stock.append((drug.code, drug.category, drug.stock, drug.reorder_level))
                publish_event(s, Base, "StockBelowReorderLevel", {"drug_id": drug.code, "level": drug.stock,
                                                                  "reorder_level": drug.reorder_level})
        rx.status = "dispensed"
        s.add(Dispense(prescription_id=rx.prescription_id, items=lines, dispensed_by=user.sub))
        audit(s, Base, user, "dispense", "prescription", rx.prescription_id, patient_id=rx.patient_id, request=request)
        publish_event(s, Base, "MedicationDispensed", {"prescription_id": rx.prescription_id,
                                                       "encounter_id": rx.encounter_id, "patient_id": rx.patient_id,
                                                       "items": lines}, patient_id=rx.patient_id)
    for code, category, level, reorder in low_stock:
        inc("sh.pharmacy.stock_low", category=category)
        log_event("pharmacy.stock_low", level="WARNING", drug_id=code, stock=level, reorder_level=reorder)
    return {"prescription_id": body.prescription_id, "items": lines, "low_stock": [c[0] for c in low_stock]}


@app.get("/v1/pharmacy/stock", tags=["inventory"])
def stock(user=Depends(require_role("pharmacist", "administrator"))):
    with db.session() as s:
        return [{"drug_code": d.code, "name": d.name, "category": d.category, "stock": d.stock,
                 "reorder_level": d.reorder_level, "below_reorder": d.stock <= d.reorder_level}
                for d in s.query(Drug).order_by(Drug.code)]


@app.get("/v1/pharmacy/stock/{code}", tags=["inventory"])
def stock_item(code: str, user=Depends(require_role("pharmacist", "doctor", "administrator"))):
    with db.session() as s:
        d = s.get(Drug, code)
        if d is None:
            raise not_found("Drug")
        return {"drug_code": d.code, "stock": d.stock, "reorder_level": d.reorder_level,
                "below_reorder": d.stock <= d.reorder_level}


@app.post("/v1/pharmacy/stock/{code}/restock", tags=["inventory"])
def restock(code: str, body: RestockIn, user=Depends(require_role("pharmacist", "administrator"))):
    with db.session() as s:
        d = s.get(Drug, code)
        if d is None:
            raise not_found("Drug")
        d.stock += body.quantity
        return {"drug_code": code, "stock": d.stock}


@app.get("/v1/pharmacy/stats/operations", tags=["operations"])
def pharmacy_stats(user=Depends(require_role("administrator", "sre"))):
    with db.session() as s:
        low = [d.code for d in s.query(Drug) if d.stock <= d.reorder_level]
        pending = s.query(QueuedPrescription).filter_by(status="pending").count()
    return {"below_reorder": low, "pending_verification": pending,
            "source": "pharmacy-service:/v1/pharmacy/stats/operations"}


