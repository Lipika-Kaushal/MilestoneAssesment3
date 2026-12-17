"""Request-scoped context shared by logging, telemetry and outbound calls."""
from __future__ import annotations

import uuid
from contextvars import ContextVar

correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)
user_role_var: ContextVar[str | None] = ContextVar("user_role", default=None)
token_var: ContextVar[str | None] = ContextVar("token", default=None)
service_var: ContextVar[str | None] = ContextVar("service", default=None)


def new_correlation_id() -> str:
    return "c-" + uuid.uuid4().hex[:12]


def get_correlation_id() -> str:
    cid = correlation_id_var.get()
    if not cid:
        cid = new_correlation_id()
        correlation_id_var.set(cid)
    return cid
