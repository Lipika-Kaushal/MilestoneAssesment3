"""Lab service: orders, sample tracking, results, reference ranges, critical
values (LAB-1, AG-4). Critical values publish CriticalLabValueDetected at once;
unacknowledged critical alerts are flagged late after the target time."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ensure_patient_scope, require_role
from common.config import env_int
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.logging import log_event
from common.privacy import patient_ref
from common.telemetry import inc, observe
from data import synthetic

SERVICE = "lab-service"
Base = make_base()


class LabTest(Base):
    __tablename__ = "tests"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    unit: Mapped[str] = mapped_column(String(16))
    low: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    critical_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    critical_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_group: Mapped[str] = mapped_column(String(32))


class Order(Base):
    __tablename__ = "orders"
    order_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(16))
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tests: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="ordered")  # ordered, collected, resulted
    ordered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resulted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    released: Mapped[bool] = mapped_column(Boolean, default=False)
    explanation_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_status: Mapped[str | None] = mapped_column(String(16), nullable=True)


class Result(Base):
    __tablename__ = "results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(16), index=True)
    test_code: Mapped[str] = mapped_column(String(16))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16))
    flag: Mapped[str] = mapped_column(String(16))  # normal, low, high, critical_low, critical_high
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CriticalAlert(Base):
    __tablename__ = "critical_alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(16), index=True)
    test_code: Mapped[str] = mapped_column(String(16))
    doctor_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="detected")  # detected, sent, acknowledged, late


db = ServiceDB("lab", Base)


def seed() -> None:
    with db.session() as s:
        for code, (name, unit, low, high, clow, chigh, group, _price) in synthetic.LAB_TESTS.items():
            if s.get(LabTest, code) is None:
                s.add(LabTest(code=code, name=name, unit=unit, low=low, high=high, critical_low=clow,
                              critical_high=chigh, test_group=group))


def flag_value(t: LabTest, value: float) -> str:
    """Reference-range flagging (unit tested)."""
    if t.critical_low is not None and value < t.critical_low:
        return "critical_low"
    if t.critical_high is not None and value > t.critical_high:
        return "critical_high"
    if value < t.low:
        return "low"
    if value > t.high:
        return "high"
    return "normal"


def on_lab_ordered(event, s):
    d = event["data"]
    if s.get(Order, d["order_id"]) is None:
        s.add(Order(order_id=d["order_id"], encounter_id=d["encounter_id"], patient_id=d["patient_id"],
                    doctor_id=d.get("doctor_id"), tests=d["tests"]))


def check_late_alerts() -> int:
    """Flag critical alerts not acknowledged within the target time (alert: Critical lab alert late)."""
    target = timedelta(seconds=env_int("CRITICAL_ACK_TARGET_SECONDS", 900))
    late = 0
    with db.session() as s:
        for alert in s.query(CriticalAlert).filter(CriticalAlert.status.in_(("detected", "sent")),
                                                   CriticalAlert.detected_at < utcnow() - target):
            alert.status = "late"
            late += 1
            inc("sh.lab.critical_alerts", status="late")
            log_event("lab.critical_alert_late", level="ERROR", error_code="CRITICAL_ACK_LATE", order_id=alert.order_id,
                      alert_id=alert.id)
    return late


app = create_app(SERVICE, db, title="Lab Service", startup=[seed], handlers={"LabOrdered": on_lab_ordered},
                 periodic=[check_late_alerts])


class ResultIn(BaseModel):
    test_code: str
    value: float


class ResultsIn(BaseModel):
    results: list[ResultIn] = Field(min_length=1, max_length=20)


class ExplanationIn(BaseModel):
    text: str = Field(min_length=10, max_length=3000)


class ReleaseIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    text: str | None = Field(default=None, max_length=3000)


def _order(s, order_id: str) -> Order:
    o = s.get(Order, order_id)
    if o is None:
        raise not_found("Lab order")
    return o


@app.get("/v1/lab/tests", tags=["reference"])
def tests(user=Depends(require_role("doctor", "nurse", "lab_technician"))):
    with db.session() as s:
        return [row_dict(t) for t in s.query(LabTest)]


@app.get("/v1/lab/reference-ranges/{code}", tags=["reference"])
def reference_range(code: str, user=Depends(require_role("doctor", "nurse", "lab_technician"))):
    with db.session() as s:
        t = s.get(LabTest, code)
        if t is None:
            raise not_found("Test")
        return row_dict(t) | {"source": f"lab-reference:{code}"}


@app.get("/v1/lab/orders", tags=["orders"])
def list_orders(status: str | None = None, user=Depends(require_role("lab_technician", "doctor", "nurse"))):
    with db.session() as s:
        q = s.query(Order)
        if status:
            q = q.filter_by(status=status)
        return [row_dict(o, exclude=("explanation_draft",)) for o in q.order_by(Order.ordered_at)]


@app.get("/v1/lab/orders/{order_id}", tags=["orders"])
def get_order(order_id: str, request: Request,
              user=Depends(require_role("lab_technician", "doctor", "nurse", "patient"))):
    with db.session() as s:
        o = _order(s, order_id)
        ensure_patient_scope(user, o.patient_id, request)
        audit(s, Base, user, "read", "lab_order", order_id, patient_id=o.patient_id, request=request)
        return row_dict(o)


@app.post("/v1/lab/orders/{order_id}/collect", tags=["orders"])
def collect(order_id: str, user=Depends(require_role("lab_technician", "nurse"))):
    with db.session() as s:
        o = _order(s, order_id)
        if o.status != "ordered":
            raise AppError("CONFLICT", f"Order is {o.status}")
        o.status, o.collected_at = "collected", utcnow()
        return row_dict(o)


@app.post("/v1/lab/orders/{order_id}/results", status_code=201, tags=["results"])
def enter_results(order_id: str, body: ResultsIn, request: Request, user=Depends(require_role("lab_technician"))):
    with db.session() as s:
        o = _order(s, order_id)
        if o.status == "resulted":
            raise AppError("CONFLICT", "Results already entered; use an amendment workflow")
        defs = {t.code: t for t in s.query(LabTest)}
        flags, critical, groups = {}, [], set()
        for r in body.results:
            if r.test_code not in o.tests:
                raise AppError("VALIDATION_ERROR", "Result for a test that was not ordered",
                               details={"test_code": r.test_code})
            t = defs[r.test_code]
            flag = flag_value(t, r.value)
            flags[r.test_code] = flag
            groups.add(t.test_group)
            s.add(Result(order_id=order_id, test_code=r.test_code, value=r.value, unit=t.unit, flag=flag))
            if flag.startswith("critical"):
                critical.append((r.test_code, r.value, t.unit, flag))
        o.status, o.resulted_at = "resulted", utcnow()
        abnormal = any(f != "normal" for f in flags.values())
        audit(s, Base, user, "create", "lab_result", order_id, patient_id=o.patient_id, request=request)
        publish_event(s, Base, "LabResultReady", {
            "order_id": order_id, "result_ref": f"lab-result:{order_id}", "abnormal": abnormal, "flags": flags,
            "patient_id": o.patient_id, "doctor_id": o.doctor_id, "encounter_id": o.encounter_id,
            "tests": list(flags)}, patient_id=o.patient_id)
        for code, value, unit, flag in critical:
            alert = CriticalAlert(order_id=order_id, test_code=code, doctor_id=o.doctor_id)
            s.add(alert)
            s.flush()
            publish_event(s, Base, "CriticalLabValueDetected", {
                "alert_id": alert.id, "order_id": order_id, "test": code, "value": value, "unit": unit, "flag": flag,
                "patient_id": o.patient_id, "doctor_id": o.doctor_id}, patient_id=o.patient_id)
        turnaround = (o.resulted_at - o.ordered_at).total_seconds() * 1000
        result = {"order_id": order_id, "flags": flags, "abnormal": abnormal, "critical": [c[0] for c in critical]}
    for group in groups:
        observe("sh.lab.turnaround_ms", turnaround, test_group=group)
    if critical:
        log_event("lab.critical_detected", level="WARNING", order_id=order_id, patient_ref=patient_ref(o.patient_id),
                  tests=[c[0] for c in critical])
    return result


@app.get("/v1/lab/orders/{order_id}/results", tags=["results"])
def get_results(order_id: str, request: Request,
                user=Depends(require_role("lab_technician", "doctor", "nurse", "patient"))):
    with db.session() as s:
        o = _order(s, order_id)
        ensure_patient_scope(user, o.patient_id, request)
        if user.role == "patient" and not o.released:
            raise AppError("NOT_FOUND", "Results are not released yet")
        defs = {t.code: t for t in s.query(LabTest)}
        rows = []
        for r in s.query(Result).filter_by(order_id=order_id):
            t = defs[r.test_code]
            rows.append(row_dict(r) | {"name": t.name, "low": t.low, "high": t.high,
                                       "source": f"lab-result:{order_id}#{r.id}"})
        audit(s, Base, user, "read", "lab_result", order_id, patient_id=o.patient_id, request=request)
        out = {"order_id": order_id, "patient_id": o.patient_id, "doctor_id": o.doctor_id, "status": o.status,
               "released": o.released, "results": rows}
        if user.role == "patient" or o.explanation_status:
            out["explanation"] = o.explanation_draft if (o.released or user.role != "patient") else None
            out["explanation_status"] = o.explanation_status
        return out


@app.get("/v1/lab/critical-alerts", tags=["critical"])
def critical_alerts(status: str | None = None, user=Depends(require_role("doctor", "lab_technician", "administrator"))):
    with db.session() as s:
        q = s.query(CriticalAlert)
        if status:
            q = q.filter_by(status=status)
        return [row_dict(a) for a in q.order_by(CriticalAlert.id.desc())]


@app.post("/v1/lab/critical-alerts/{alert_id}/sent", tags=["critical"])
def mark_sent(alert_id: int, user=Depends(require_role("lab_technician"))):
    """Called by the Lab Results Agent (service identity) after notifying the doctor."""
    with db.session() as s:
        a = s.get(CriticalAlert, alert_id)
        if a is None:
            raise not_found("Critical alert")
        first = a.sent_at is None
        if first:
            a.sent_at = utcnow()
            if a.status == "detected":
                a.status = "sent"
        delay_ms = (a.sent_at - a.detected_at).total_seconds() * 1000
        result = row_dict(a) | {"delivery_ms": round(delay_ms)}
    if first:
        inc("sh.lab.critical_alerts", status="sent")
        log_event("lab.critical_sent", alert_id=alert_id, delivery_ms=round(delay_ms))
    return result


@app.post("/v1/lab/critical-alerts/{alert_id}/acknowledge", tags=["critical"])
def acknowledge(alert_id: int, request: Request, user=Depends(require_role("doctor", allow_service=False))):
    with db.session() as s:
        a = s.get(CriticalAlert, alert_id)
        if a is None:
            raise not_found("Critical alert")
        if a.acknowledged_at:
            return row_dict(a)
        a.acknowledged_at = utcnow()
        was_late = a.status == "late"
        a.status = "acknowledged"
        ack_ms = (a.acknowledged_at - a.detected_at).total_seconds() * 1000
        audit(s, Base, user, "acknowledge", "critical_alert", str(alert_id), request=request)
        result = row_dict(a) | {"ack_ms": round(ack_ms), "late": was_late}
    inc("sh.lab.critical_alerts", status="acknowledged")
    log_event("lab.critical_acknowledged", alert_id=alert_id, ack_ms=round(ack_ms), late=was_late)
    return result


@app.post("/v1/lab/orders/{order_id}/explanation", status_code=201, tags=["results"])
def save_explanation_draft(order_id: str, body: ExplanationIn, request: Request,
                           user=Depends(require_role("doctor"))):
    """AI-drafted patient explanation; not visible to the patient until a doctor releases it."""
    with db.session() as s:
        o = _order(s, order_id)
        o.explanation_draft, o.explanation_status = body.text, "draft"
        audit(s, Base, user, "create", "explanation_draft", order_id, patient_id=o.patient_id, request=request)
        return {"order_id": order_id, "explanation_status": "draft"}


@app.post("/v1/lab/orders/{order_id}/release", tags=["results"])
def release(order_id: str, body: ReleaseIn, request: Request,
            user=Depends(require_role("doctor", allow_service=False))):
    with db.session() as s:
        o = _order(s, order_id)
        if o.status != "resulted":
            raise AppError("CONFLICT", "No results to release")
        if body.decision == "approve":
            if body.text:
                o.explanation_draft = body.text
            o.released, o.explanation_status = True, "released"
        else:
            o.explanation_status = "rejected"
        audit(s, Base, user, body.decision, "lab_release", order_id, patient_id=o.patient_id, request=request)
        return {"order_id": order_id, "released": o.released, "explanation_status": o.explanation_status}


@app.get("/v1/lab/stats/operations", tags=["operations"])
def lab_stats(user=Depends(require_role("administrator", "sre"))):
    since = utcnow() - timedelta(days=1)
    with db.session() as s:
        pending = s.query(Order).filter(Order.status != "resulted").count()
        done = s.query(Order).filter(Order.resulted_at >= since).all()
        open_critical = s.query(CriticalAlert).filter(CriticalAlert.status.in_(("detected", "sent", "late"))).count()
    tats = sorted((o.resulted_at - o.ordered_at).total_seconds() / 60 for o in done)
    return {"pending_orders": pending, "resulted_24h": len(done),
            "median_turnaround_min": round(tats[len(tats) // 2], 1) if tats else None,
            "open_critical_alerts": open_critical, "source": "lab-service:/v1/lab/stats/operations"}
