"""Local event broker used by docker compose and scripts/run_local.py.
It mirrors the Azure Service Bus semantics the platform relies on: topics,
one subscription per consumer, peek-lock, max delivery count and a dead-letter
queue. In Azure, EVENT_BUS=servicebus is used instead and this is not deployed."""
from __future__ import annotations

from dataclasses import asdict

from fastapi import Query
from pydantic import BaseModel

from common.app_factory import create_app
from common.errors import AppError
from common.events import TOPOLOGY, MemoryBus, Message

SERVICE = "event-broker"
app = create_app(SERVICE, None, title="Local Event Broker (Service Bus emulator)")
BUS = MemoryBus()


class PublishIn(BaseModel):
    body: str
    message_id: str
    event_type: str = ""


class ReasonIn(BaseModel):
    reason: str = "abandoned"


def _locked(topic: str, sub: str, message_id: str) -> Message:
    msg = BUS.locked.get((topic, sub, message_id))
    if msg is None:
        raise AppError("NOT_FOUND", "Message lock not found")
    return msg


@app.post("/topics/{topic}/messages", status_code=201)
def publish(topic: str, body: PublishIn):
    if topic not in TOPOLOGY:
        raise AppError("NOT_FOUND", "Unknown topic")
    BUS.publish(topic, body.body, body.message_id, body.event_type)
    return {"published": True}


@app.post("/topics/{topic}/subscriptions/{sub}/receive")
def receive(topic: str, sub: str, max_count: int = Query(20, alias="max", le=100)):
    return [asdict(m) for m in BUS.receive(topic, sub, max_count)]


@app.post("/topics/{topic}/subscriptions/{sub}/complete/{message_id}")
def complete(topic: str, sub: str, message_id: str):
    BUS.complete(topic, sub, _locked(topic, sub, message_id))
    return {"completed": True}


@app.post("/topics/{topic}/subscriptions/{sub}/abandon/{message_id}")
def abandon(topic: str, sub: str, message_id: str, body: ReasonIn):
    return {"dead_lettered": BUS.abandon(topic, sub, _locked(topic, sub, message_id), body.reason)}


@app.post("/topics/{topic}/subscriptions/{sub}/deadletter/{message_id}")
def dead_letter(topic: str, sub: str, message_id: str, body: ReasonIn):
    BUS.dead_letter(topic, sub, _locked(topic, sub, message_id), body.reason)
    return {"dead_lettered": True}


@app.get("/topics/{topic}/subscriptions/{sub}/deadletters")
def dead_letters(topic: str, sub: str):
    return BUS.dead_letters(topic, sub)


@app.post("/topics/{topic}/subscriptions/{sub}/deadletters/replay")
def replay(topic: str, sub: str):
    return {"replayed": BUS.replay_dead_letters(topic, sub)}


@app.get("/stats")
def stats():
    return BUS.stats()
