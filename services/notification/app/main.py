"""Notification service: templates, scheduling (24 h and 2 h before a visit),
mock SMS/email/in-app providers, delivery status, retry with backoff (NOT-1).
Every notification has a unique idempotency key, so a repeated event never
sends two messages."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta

from fastapi import Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ROLES, require_role
from common.config import env_int
from common.db import ServiceDB, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.http import client
from common.logging import log_event
from common.privacy import patient_ref

SERVICE = "notification-service"
Base = make_base()

TEMPLATES = {
    "appointment_confirmation": "Your appointment {appointment_id} is confirmed for {slot}.",
    "appointment_reminder_24h": "Reminder: appointment {appointment_id} tomorrow at {slot}.",
    "appointment_reminder_2h": "Reminder: appointment {appointment_id} in 2 hours ({slot}).",
    "appointment_rescheduled": "Your appointment {appointment_id} has moved to {slot}.",
    "appointment_cancelled": "Your appointment {appointment_id} has been cancelled.",
    "waitlist_offer": "A slot ({slot_id}) is available. Reply or use the portal to accept.",
    "welcome": "Welcome to CityCare. Your patient id is {patient_id}.",
    "lab_result_ready": "Results are ready for order {order_id}.",
    "critical_lab_alert": "CRITICAL lab value for order {order_id} ({test}). Please review immediately.",
    "stock_low": "Stock for {drug_id} is at {level} (reorder level {reorder_level}).",
    "admission": "You have been admitted. Bed {bed_id}.",
    "discharge_instructions": "You have been discharged. Your approved discharge instructions are in the portal.",
    "invoice_ready": "Invoice {invoice_id} for INR {amount} is ready.",
    "payment_receipt": "Payment of INR {amount} received for invoice {invoice_id}.",
    "triage_escalation": "EMERGENCY escalation from triage: patient {patient_id} needs immediate nurse review.",
    "generic": "{message}",
}


class Notification(Base):
    __tablename__ = "notifications"
    notification_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    recipient_type: Mapped[str] = mapped_column(String(16))  # patient, doctor, role
    recipient_id: Mapped[str] = mapped_column(String(32), index=True)
    channel: Mapped[str] = mapped_column(String(8))  # sms, email, inapp
    template: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled, sent, failed, cancelled
    scheduled_for: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("notification", Base)
patients = client("patient")


class MockProvider:
    """Mock SMS / email / in-app provider. Records deliveries in memory; fault
    injection lets the drill and tests exercise retries."""

    def __init__(self):
        self.sent: list[dict] = []
        self.fail = False
        self._lock = threading.Lock()

    def send(self, channel: str, to: str, body: str) -> str:
        if self.fail:
            raise ConnectionError("mock provider unavailable")
        msg_id = "M-" + uuid.uuid4().hex[:10]
        with self._lock:
            self.sent.append({"id": msg_id, "channel": channel, "to": to, "body": body, "at": utcnow().isoformat()})
        return msg_id


PROVIDER = MockProvider()


def schedule(s, key: str, recipient_type: str, recipient_id: str, template: str, data: dict,
             channel: str = "sms", when: datetime | None = None) -> Notification | None:
    """Create a notification once per idempotency key."""
    if s.query(Notification).filter_by(idempotency_key=key).first() is not None:
        return None
    n = Notification(notification_id="N-" + uuid.uuid4().hex[:10].upper(), idempotency_key=key,
                     recipient_type=recipient_type, recipient_id=recipient_id, channel=channel, template=template,
                     data=data, scheduled_for=when or utcnow())
    s.add(n)
    return n


def _cancel_pending(s, appointment_id: str) -> None:
    for n in s.query(Notification).filter(Notification.status == "scheduled",
                                          Notification.template.like("appointment_reminder%")):
        if n.data.get("appointment_id") == appointment_id:
            n.status = "cancelled"


def _schedule_reminders(s, event, slot_iso: str):
    d = event["data"]
    slot = datetime.fromisoformat(slot_iso)
    now = utcnow()
    for hours, template in ((24, "appointment_reminder_24h"), (2, "appointment_reminder_2h")):
        when = slot - timedelta(hours=hours)
        if when > now:
            schedule(s, f"{d['appointment_id']}:{slot_iso}:{template}", "patient", d["patient_id"], template,
                     {"appointment_id": d["appointment_id"], "slot": slot_iso}, when=when)


# --- event handlers ------------------------------------------------------------

def on_booked(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:confirmation", "patient", d["patient_id"], "appointment_confirmation",
             {"appointment_id": d["appointment_id"], "slot": d["slot"]})
    _schedule_reminders(s, event, d["slot"])


def on_rescheduled(event, s):
    d = event["data"]
    _cancel_pending(s, d["appointment_id"])
    schedule(s, f"{event['event_id']}:rescheduled", "patient", d["patient_id"], "appointment_rescheduled",
             {"appointment_id": d["appointment_id"], "slot": d["slot"]})
    _schedule_reminders(s, event, d["slot"])
    _waitlist(s, event)


def on_cancelled(event, s):
    d = event["data"]
    _cancel_pending(s, d["appointment_id"])
    schedule(s, f"{event['event_id']}:cancelled", "patient", d["patient_id"], "appointment_cancelled",
             {"appointment_id": d["appointment_id"]})
    _waitlist(s, event)


def _waitlist(s, event):
    offer = event["data"].get("waitlist_offer")
    if offer:
        schedule(s, f"{event['event_id']}:waitlist", "patient", offer["patient_id"], "waitlist_offer",
                 {"slot_id": offer["slot_id"]})


def on_registered(event, s):
    pid = event["data"]["patient_id"]
    schedule(s, f"{event['event_id']}:welcome", "patient", pid, "welcome", {"patient_id": pid})


def on_lab_ready(event, s):
    d = event["data"]
    if d.get("doctor_id"):
        schedule(s, f"{event['event_id']}:lab_ready", "doctor", d["doctor_id"], "lab_result_ready",
                 {"order_id": d["order_id"]}, channel="inapp")


def on_critical(event, s):
    d = event["data"]
    # Same key as the Lab Results Agent uses, so the doctor gets exactly one alert.
    schedule(s, f"critical:{d['order_id']}:{d['test']}", "doctor", d.get("doctor_id") or "on-call", "critical_lab_alert",
             {"order_id": d["order_id"], "test": d["test"], "alert_id": d.get("alert_id")}, channel="inapp")


def on_stock_low(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:stock", "role", "pharmacist", "stock_low",
             {"drug_id": d["drug_id"], "level": d["level"], "reorder_level": d["reorder_level"]}, channel="inapp")


def on_admitted(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:admitted", "patient", d["patient_id"], "admission", {"bed_id": d["bed_id"]})


def on_discharged(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:discharged", "patient", d["patient_id"], "discharge_instructions",
             {"admission_id": d["admission_id"]}, channel="email")


def on_invoice(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:invoice", "patient", d["patient_id"], "invoice_ready",
             {"invoice_id": d["invoice_id"], "amount": d["amount"]}, channel="email")


def on_payment(event, s):
    d = event["data"]
    schedule(s, f"{event['event_id']}:payment", "patient", d["patient_id"], "payment_receipt",
             {"invoice_id": d["invoice_id"], "amount": d["amount"]}, channel="email")


def deliver_due(limit: int = 50) -> int:
    """Send due notifications; failures are retried with exponential backoff."""
    max_attempts = env_int("NOTIFICATION_MAX_ATTEMPTS", 5)
    with db.session() as s:
        due = [n.notification_id for n in s.query(Notification).filter(
            Notification.status == "scheduled", Notification.scheduled_for <= utcnow()).limit(limit)]
    sent = 0
    for nid in due:
        with db.session() as s:
            n = s.get(Notification, nid)
            if n is None or n.status != "scheduled":
                continue
            try:
                to = _address(n)
                body = TEMPLATES[n.template].format(**{k: v for k, v in n.data.items()})
                n.provider_message_id = PROVIDER.send(n.channel, to, body)
                n.status, n.sent_at, n.attempts = "sent", utcnow(), n.attempts + 1
                sent += 1
                log_event("notification.sent", template=n.template, channel=n.channel, recipient_type=n.recipient_type,
                          patient_ref=patient_ref(n.recipient_id) if n.recipient_type == "patient" else None)
            except Exception as exc:
                n.attempts += 1
                n.last_error = getattr(exc, "code", type(exc).__name__)[:32]
                if n.attempts >= max_attempts:
                    n.status = "failed"
                    s.add(Base.FailedWork(kind="notification", reference=n.notification_id,
                                          error_code="DEP_UNAVAILABLE",
                                          payload=json.dumps({"template": n.template, "attempts": n.attempts})))
                    log_event("notification.failed", level="ERROR", error_code="DEP_UNAVAILABLE", template=n.template)
                else:
                    n.scheduled_for = utcnow() + timedelta(seconds=min(2 ** n.attempts, 300))
                    log_event("notification.retry", level="WARNING", error_code=n.last_error, attempts=n.attempts,
                              template=n.template)
    return sent


def _address(n: Notification) -> str:
    if n.recipient_type != "patient" or n.channel == "inapp":
        return f"inapp:{n.recipient_type}:{n.recipient_id}"
    contact = patients.get(f"/v1/patients/{n.recipient_id}/contact", as_service=True)
    if n.channel == "email" and contact.get("email"):
        return contact["email"]
    return contact["phone"]


app = create_app(SERVICE, db, title="Notification Service", periodic=[deliver_due], handlers={
    "AppointmentBooked": on_booked, "AppointmentRescheduled": on_rescheduled, "AppointmentCancelled": on_cancelled,
    "PatientRegistered": on_registered, "LabResultReady": on_lab_ready, "CriticalLabValueDetected": on_critical,
    "StockBelowReorderLevel": on_stock_low, "PatientAdmitted": on_admitted, "PatientDischarged": on_discharged,
    "InvoiceGenerated": on_invoice, "PaymentReceived": on_payment})


class Recipient(BaseModel):
    type: str = Field(pattern="^(patient|doctor|role)$")
    id: str = Field(max_length=32)


class NotificationIn(BaseModel):
    recipient: Recipient
    template: str
    data: dict = Field(default_factory=dict)
    channel: str = Field(default="inapp", pattern="^(sms|email|inapp)$")
    idempotency_key: str = Field(min_length=4, max_length=128)
    send_at: datetime | None = None


class FaultIn(BaseModel):
    fail: bool


STAFF = tuple(r for r in ROLES if r not in ("patient", "service", "sre"))


@app.post("/v1/notifications", status_code=201, tags=["notifications"])
def create_notification(body: NotificationIn, user=Depends(require_role(*STAFF))):
    if body.template not in TEMPLATES:
        raise AppError("VALIDATION_ERROR", "Unknown template")
    with db.session() as s:
        n = schedule(s, body.idempotency_key, body.recipient.type, body.recipient.id, body.template, body.data,
                     channel=body.channel, when=body.send_at)
        if n is None:
            existing = s.query(Notification).filter_by(idempotency_key=body.idempotency_key).first()
            return row_dict(existing) | {"duplicate": True}
        s.flush()
        result = row_dict(n) | {"duplicate": False}
    if body.send_at is None:
        deliver_due()
        with db.session() as s:
            result = row_dict(s.get(Notification, result["notification_id"])) | {"duplicate": False}
    return result


@app.get("/v1/notifications", tags=["notifications"])
def list_notifications(recipient_id: str | None = None, template: str | None = None, status: str | None = None,
                       limit: int = Query(100, le=500),
                       user=Depends(require_role("patient", "doctor", "nurse", "pharmacist", "administrator"))):
    if user.role == "patient":
        recipient_id = user.patient_id
    elif user.role == "doctor" and recipient_id is None:
        recipient_id = user.doctor_id
    with db.session() as s:
        q = s.query(Notification)
        if recipient_id:
            q = q.filter_by(recipient_id=recipient_id)
        if template:
            q = q.filter_by(template=template)
        if status:
            q = q.filter_by(status=status)
        return [row_dict(n) for n in q.order_by(Notification.created_at.desc()).limit(limit)]


@app.get("/v1/notifications/{notification_id}", tags=["notifications"])
def get_notification(notification_id: str, user=Depends(require_role("patient", *STAFF))):
    with db.session() as s:
        n = s.get(Notification, notification_id)
        if n is None or (user.role == "patient" and n.recipient_id != user.patient_id):
            raise not_found("Notification")
        return row_dict(n)


@app.post("/v1/notifications/provider-fault", tags=["drill"])
def provider_fault(body: FaultIn, user=Depends(require_role("sre", "administrator"))):
    PROVIDER.fail = body.fail
    log_event("notification.provider_fault", level="WARNING", fail=body.fail)
    return {"fail": PROVIDER.fail}


@app.get("/v1/notifications/provider/outbox", tags=["drill"])
def provider_outbox(user=Depends(require_role("administrator"))):
    """Mock provider deliveries (synthetic data only)."""
    return {"count": len(PROVIDER.sent), "recent": [json.loads(json.dumps(m)) for m in PROVIDER.sent[-20:]]}
