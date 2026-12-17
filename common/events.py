"""Event envelope (4.3), topology (4.2), outbox relay and idempotent consumers.

Bus implementations:
* memory     - in-process topics and subscriptions (tests, single process)
* http       - the local event-broker service (docker compose / run_local)
* servicebus - Azure Service Bus with managed identity (Azure)
All three provide at-least-once delivery, a max delivery count and a
dead-letter queue per subscription.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from opentelemetry.trace import SpanKind

from .config import env, env_int, service_url
from .context import correlation_id_var, get_correlation_id
from .db import ServiceDB, record_failed_work, utcnow
from .errors import AppError
from .logging import log_event
from .privacy import patient_ref
from .telemetry import current_traceparent, extract_context, inc, observe, service_name, span

# event_type -> topic
EVENT_TOPICS = {
    "PatientRegistered": "patient-events",
    "AppointmentBooked": "appointment-events",
    "AppointmentRescheduled": "appointment-events",
    "AppointmentCancelled": "appointment-events",
    "PatientCheckedIn": "appointment-events",
    "AppointmentNoShow": "appointment-events",
    "LabOrdered": "emr-events",
    "PrescriptionIssued": "emr-events",
    "EncounterClosed": "emr-events",
    "LabResultReady": "lab-events",
    "CriticalLabValueDetected": "lab-events",
    "MedicationDispensed": "pharmacy-events",
    "StockBelowReorderLevel": "pharmacy-events",
    "PatientAdmitted": "bed-events",
    "PatientTransferred": "bed-events",
    "PatientDischarged": "bed-events",
    "AdmissionCancelled": "bed-events",
    "InvoiceGenerated": "billing-events",
    "PaymentReceived": "billing-events",
}

# topic -> subscriptions (subscription name = consumer service name)
TOPOLOGY = {
    "patient-events": ["billing-service", "emr-service", "notification-service"],
    "appointment-events": ["notification-service", "doctor-staff-service", "emr-service", "agents"],
    "emr-events": ["lab-service", "pharmacy-service", "billing-service", "agents"],
    "lab-events": ["emr-service", "notification-service", "billing-service", "agents"],
    "pharmacy-events": ["billing-service", "emr-service", "notification-service", "agents"],
    "bed-events": ["billing-service", "emr-service", "notification-service", "agents"],
    "billing-events": ["notification-service"],
}

REQUIRED_FIELDS = ("event_id", "event_type", "event_version", "occurred_at", "producer", "correlation_id", "data")


def make_envelope(event_type: str, data: dict, producer: str, patient_id: str | None = None,
                  version: int = 1) -> dict:
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "event_version": version,
        "occurred_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "producer": producer,
        "correlation_id": get_correlation_id(),
        "traceparent": current_traceparent(),
        "patient_ref": patient_ref(patient_id),
        "data": data,
    }


def validate_envelope(env_: dict) -> None:
    if not isinstance(env_, dict):
        raise ValueError("envelope is not an object")
    missing = [f for f in REQUIRED_FIELDS if f not in env_]
    if missing:
        raise ValueError(f"missing fields: {missing}")
    if env_["event_type"] not in EVENT_TOPICS:
        raise ValueError("unknown event_type")
    if not isinstance(env_["data"], dict):
        raise ValueError("data must be an object")


@dataclass
class Message:
    message_id: str
    body: str
    event_type: str
    enqueued_at: float = field(default_factory=time.time)
    delivery_count: int = 0
    dead_letter_reason: str | None = None


class MemoryBus:
    """Thread-safe topics/subscriptions with peek-lock semantics."""

    def __init__(self, max_delivery: int | None = None):
        self.max_delivery = max_delivery or env_int("MAX_DELIVERY_COUNT", 5)
        self._lock = threading.Lock()
        self.queues: dict = defaultdict(deque)
        self.locked: dict = {}
        self.dead: dict = defaultdict(list)
        self.published = 0

    def publish(self, topic: str, body: str, message_id: str, event_type: str) -> None:
        with self._lock:
            self.published += 1
            for sub in TOPOLOGY.get(topic, []):
                self.queues[(topic, sub)].append(Message(message_id, body, event_type))

    def receive(self, topic: str, subscription: str, max_count: int = 20) -> list[Message]:
        out = []
        with self._lock:
            q = self.queues[(topic, subscription)]
            while q and len(out) < max_count:
                msg = q.popleft()
                msg.delivery_count += 1
                self.locked[(topic, subscription, msg.message_id)] = msg
                out.append(msg)
        return out

    def complete(self, topic: str, subscription: str, msg: Message) -> None:
        with self._lock:
            self.locked.pop((topic, subscription, msg.message_id), None)

    def abandon(self, topic: str, subscription: str, msg: Message, reason: str) -> bool:
        """Return the message for redelivery; dead-letter it after max deliveries."""
        with self._lock:
            self.locked.pop((topic, subscription, msg.message_id), None)
            if msg.delivery_count >= self.max_delivery:
                msg.dead_letter_reason = reason
                self.dead[(topic, subscription)].append(msg)
                return True
            self.queues[(topic, subscription)].append(msg)
            return False

    def dead_letter(self, topic: str, subscription: str, msg: Message, reason: str) -> None:
        with self._lock:
            self.locked.pop((topic, subscription, msg.message_id), None)
            msg.dead_letter_reason = reason
            self.dead[(topic, subscription)].append(msg)

    def replay_dead_letters(self, topic: str, subscription: str) -> int:
        with self._lock:
            msgs = self.dead.pop((topic, subscription), [])
            for m in msgs:
                m.delivery_count, m.dead_letter_reason = 0, None
                self.queues[(topic, subscription)].append(m)
            return len(msgs)

    def stats(self) -> list[dict]:
        now = time.time()
        with self._lock:
            rows = []
            for topic, subs in TOPOLOGY.items():
                for sub in subs:
                    q = self.queues[(topic, sub)]
                    rows.append({
                        "topic": topic, "subscription": sub, "active": len(q),
                        "dead_letter": len(self.dead[(topic, sub)]),
                        "oldest_age_s": round(now - q[0].enqueued_at, 1) if q else 0,
                        "dead_letter_oldest_age_s": round(now - self.dead[(topic, sub)][0].enqueued_at, 1)
                        if self.dead[(topic, sub)] else 0,
                    })
            return rows

    def dead_letters(self, topic: str, subscription: str) -> list[dict]:
        with self._lock:
            return [{"message_id": m.message_id, "event_type": m.event_type, "reason": m.dead_letter_reason,
                     "delivery_count": m.delivery_count} for m in self.dead[(topic, subscription)]]


class HttpBus:
    """Client for the local event-broker service (mirrors Service Bus semantics)."""

    def __init__(self):
        import httpx

        self._httpx = httpx

    def _call(self, method, path, **kw):
        from .http import _TRANSPORT

        with self._httpx.Client(transport=_TRANSPORT["transport"], timeout=5) as c:
            r = c.request(method, service_url("event_broker") + path, **kw)
            r.raise_for_status()
            return r.json()

    def publish(self, topic, body, message_id, event_type):
        self._call("POST", f"/topics/{topic}/messages",
                   json={"body": body, "message_id": message_id, "event_type": event_type})

    def receive(self, topic, subscription, max_count=20):
        rows = self._call("POST", f"/topics/{topic}/subscriptions/{subscription}/receive", params={"max": max_count})
        return [Message(**r) for r in rows]

    def complete(self, topic, subscription, msg):
        self._call("POST", f"/topics/{topic}/subscriptions/{subscription}/complete/{msg.message_id}")

    def abandon(self, topic, subscription, msg, reason):
        return self._call("POST", f"/topics/{topic}/subscriptions/{subscription}/abandon/{msg.message_id}",
                          json={"reason": reason})["dead_lettered"]

    def dead_letter(self, topic, subscription, msg, reason):
        self._call("POST", f"/topics/{topic}/subscriptions/{subscription}/deadletter/{msg.message_id}",
                   json={"reason": reason})

    def stats(self):
        return self._call("GET", "/stats")

    def dead_letters(self, topic, subscription):
        return self._call("GET", f"/topics/{topic}/subscriptions/{subscription}/deadletters")

    def replay_dead_letters(self, topic, subscription):
        return self._call("POST", f"/topics/{topic}/subscriptions/{subscription}/deadletters/replay")["replayed"]


class ServiceBusBus:  # pragma: no cover - requires Azure
    """Azure Service Bus with DefaultAzureCredential (managed identity)."""

    def __init__(self):
        from azure.identity import DefaultAzureCredential
        from azure.servicebus import ServiceBusClient

        self.client = ServiceBusClient(env("SERVICEBUS_NAMESPACE"), DefaultAzureCredential(
            managed_identity_client_id=env("AZURE_CLIENT_ID")))
        self._senders, self._receivers, self._pending = {}, {}, {}
        self._lock = threading.Lock()

    def publish(self, topic, body, message_id, event_type):
        from azure.servicebus import ServiceBusMessage

        sender = self._senders.get(topic) or self._senders.setdefault(topic, self.client.get_topic_sender(topic))
        sender.send_messages(ServiceBusMessage(body, message_id=message_id,
                                               application_properties={"event_type": event_type}))

    def _receiver(self, topic, sub):
        key = (topic, sub)
        if key not in self._receivers:
            self._receivers[key] = self.client.get_subscription_receiver(topic, sub)
        return self._receivers[key]

    def receive(self, topic, subscription, max_count=20):
        out = []
        for m in self._receiver(topic, subscription).receive_messages(max_message_count=max_count, max_wait_time=1):
            props = m.application_properties or {}
            et = props.get(b"event_type") or props.get("event_type") or b""
            msg = Message(m.message_id, str(m), et.decode() if isinstance(et, bytes) else et,
                          delivery_count=m.delivery_count or 1)
            self._pending[(topic, subscription, m.message_id)] = m
            out.append(msg)
        return out

    def complete(self, topic, subscription, msg):
        self._receiver(topic, subscription).complete_message(self._pending.pop((topic, subscription, msg.message_id)))

    def abandon(self, topic, subscription, msg, reason):
        raw = self._pending.pop((topic, subscription, msg.message_id))
        if msg.delivery_count >= env_int("MAX_DELIVERY_COUNT", 5):
            self._receiver(topic, subscription).dead_letter_message(raw, reason=reason)
            return True
        self._receiver(topic, subscription).abandon_message(raw)
        return False

    def dead_letter(self, topic, subscription, msg, reason):
        raw = self._pending.pop((topic, subscription, msg.message_id))
        self._receiver(topic, subscription).dead_letter_message(raw, reason=reason)

    def stats(self):
        return []  # Azure Monitor provides Service Bus metrics


_BUS: dict = {}


def get_bus():
    kind = env("EVENT_BUS", "memory")
    if kind not in _BUS:
        _BUS[kind] = {"memory": MemoryBus, "http": HttpBus, "servicebus": ServiceBusBus}[kind]()
    return _BUS[kind]


def set_bus(bus, kind: str = "memory") -> None:
    _BUS[kind] = bus


# ---------------------------------------------------------------- producer side

def publish_event(session, base, event_type: str, data: dict, patient_id: str | None = None) -> dict:
    """Write the event to the outbox in the same transaction as the business change."""
    envelope = make_envelope(event_type, data, service_name(), patient_id)
    session.add(base.Outbox(event_id=envelope["event_id"], event_type=event_type,
                            topic=EVENT_TOPICS[event_type], payload=json.dumps(envelope)))
    return envelope


def relay_outbox(db: ServiceDB, limit: int = 50) -> int:
    """Publish pending outbox rows and mark them sent."""
    Outbox = db.base.Outbox
    sent = 0
    with db.session() as s:
        rows = s.query(Outbox).filter(Outbox.status == "pending").order_by(Outbox.id).limit(limit).all()
        for row in rows:
            envelope = json.loads(row.payload)
            ctx = extract_context({"traceparent": envelope.get("traceparent") or ""})
            try:
                with span("event.publish", kind=SpanKind.PRODUCER, context=ctx,
                          event_type=row.event_type, event_id=row.event_id, topic=row.topic):
                    get_bus().publish(row.topic, row.payload, row.event_id, row.event_type)
            except Exception:
                row.attempts += 1
                inc("sh.events.publish_failed", event_type=row.event_type, service=service_name())
                log_event("event.publish_failed", level="ERROR", error_code="EVENT_PUBLISH_FAILED",
                          event_type=row.event_type, event_id=row.event_id)
                break
            row.status, row.sent_at = "sent", utcnow()
            inc("sh.events.published", event_type=row.event_type, service=service_name())
            sent += 1
    return sent


def outbox_backlog(db: ServiceDB) -> int:
    with db.session() as s:
        return s.query(db.base.Outbox).filter(db.base.Outbox.status == "pending").count()


# ---------------------------------------------------------------- consumer side

class EventConsumer:
    """Validates envelopes, skips duplicates, continues the trace, and acknowledges
    or dead-letters. Handlers receive (event, session) and run in the same
    transaction as the processed-event marker, so effects happen exactly once."""

    def __init__(self, db: ServiceDB | None, subscription: str, handlers: dict):
        self.db, self.subscription, self.handlers = db, subscription, handlers
        self.topics = sorted({EVENT_TOPICS[e] for e in handlers})

    def consume_once(self, max_count: int = 20) -> int:
        handled = 0
        bus = get_bus()
        for topic in self.topics:
            for msg in bus.receive(topic, self.subscription, max_count):
                self._handle(bus, topic, msg)
                handled += 1
        return handled

    def _handle(self, bus, topic: str, msg: Message) -> None:
        try:
            event = json.loads(msg.body)
            validate_envelope(event)
        except (ValueError, TypeError) as exc:
            bus.dead_letter(topic, self.subscription, msg, f"malformed: {exc}")
            self._dead_lettered(msg.event_type or "unknown", msg, "malformed")
            return
        handler = self.handlers.get(event["event_type"])
        if handler is None:  # not interesting for this subscriber
            bus.complete(topic, self.subscription, msg)
            return
        ctx = extract_context({"traceparent": event.get("traceparent") or ""})
        token = correlation_id_var.set(event["correlation_id"])
        try:
            with span("event.consume", kind=SpanKind.CONSUMER, context=ctx, event_type=event["event_type"],
                      event_id=event["event_id"], delivery_count=msg.delivery_count,
                      subscription=self.subscription):
                if self.db is None:
                    handler(event, None)
                else:
                    P = self.db.base.ProcessedEvent
                    with self.db.session() as s:
                        if s.get(P, event["event_id"]) is not None:
                            log_event("event.duplicate_ignored", event_type=event["event_type"],
                                      event_id=event["event_id"])
                        else:
                            handler(event, s)
                            s.add(P(event_id=event["event_id"], event_type=event["event_type"]))
            bus.complete(topic, self.subscription, msg)
            inc("sh.events.consumed", event_type=event["event_type"], service=service_name())
            observe("sh.events.latency_ms", _age_ms(event["occurred_at"]), event_type=event["event_type"])
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            log_event("event.handler_failed", level="ERROR", error_code=str(code), event_type=event["event_type"],
                      event_id=event["event_id"], delivery_count=msg.delivery_count, patient_ref=event.get("patient_ref"))
            if bus.abandon(topic, self.subscription, msg, str(code)):
                self._dead_lettered(event["event_type"], msg, str(code))
        finally:
            correlation_id_var.reset(token)

    def _dead_lettered(self, event_type: str, msg: Message, reason: str) -> None:
        inc("sh.events.dead_lettered", event_type=event_type, service=service_name())
        log_event("event.dead_lettered", level="ERROR", error_code="EVENT_DEAD_LETTER", event_type=event_type,
                  event_id=msg.message_id, reason=reason, subscription=self.subscription)
        if self.db is not None:
            record_failed_work(self.db, "dead_letter", msg.message_id, "EVENT_DEAD_LETTER",
                               {"event_type": event_type, "reason": reason, "subscription": self.subscription})


def _age_ms(occurred_at: str) -> float:
    try:
        ts = datetime.strptime(occurred_at, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0.0
    return max(0.0, (datetime.now(timezone.utc) - ts).total_seconds() * 1000)


def require_event_field(event: dict, key: str):
    try:
        return event["data"][key]
    except KeyError as exc:
        raise AppError("VALIDATION_ERROR", f"event missing data.{key}") from exc
