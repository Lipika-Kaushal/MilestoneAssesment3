"""Structured JSON logging (section 7.4) with PII scrubbing and a separate audit sink."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

from .config import data_dir, env
from .context import correlation_id_var, service_var, user_role_var
from .privacy import scrub

_SERVICE = {"name": "unknown"}
_STD_ATTRS = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}
# Every log line written in this process (already scrubbed). Used by the
# telemetry privacy test (T9) and the local incident drill.
LOG_BUFFER: list[dict] = []
_BUFFER_MAX = 5000


def _trace_id() -> str | None:
    try:
        from .telemetry import current_trace_id

        return current_trace_id()
    except Exception:  # pragma: no cover - telemetry not initialised
        return None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "service": service_var.get() or _SERVICE["name"],
            "event": getattr(record, "event", None) or record.getMessage(),
            "trace_id": _trace_id(),
            "correlation_id": correlation_id_var.get(),
        }
        role = user_role_var.get()
        if role:
            payload["user_role"] = role
        extras = {k: v for k, v in vars(record).items() if k not in _STD_ATTRS and k != "event"}
        payload.update(scrub(extras))
        if record.exc_info and record.exc_info[0] is not None:
            # Exception type and location only: messages may contain personal data.
            payload["exception"] = record.exc_info[0].__name__
            if env("LOG_TRACEBACKS", "false") == "true":  # local debugging only
                payload["stack"] = self.formatException(record.exc_info)
        payload = {k: v for k, v in payload.items() if v is not None}
        LOG_BUFFER.append(payload)
        if len(LOG_BUFFER) > _BUFFER_MAX:
            del LOG_BUFFER[: _BUFFER_MAX // 2]
        return json.dumps(payload, default=str)


def setup_logging(service_name: str) -> None:
    _SERVICE["name"] = service_name
    root = logging.getLogger()
    root.setLevel(env("LOG_LEVEL", "INFO"))
    if not any(getattr(h, "_sh_json", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        handler._sh_json = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    audit = logging.getLogger("smarthospital.audit")
    if not any(getattr(h, "_sh_audit", False) for h in audit.handlers):
        path = env("AUDIT_LOG_PATH", str(data_dir() / "audit.log"))
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(JsonFormatter())
        handler._sh_audit = True  # type: ignore[attr-defined]
        audit.addHandler(handler)
    for noisy in ("uvicorn.access", "httpx", "httpcore", "azure"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


_log = logging.getLogger("smarthospital")
_audit = logging.getLogger("smarthospital.audit")


def log_event(event: str, level: str = "INFO", exc_info=None, **fields) -> None:
    """Log one structured event. Fields are scrubbed of personal data."""
    lvl = getattr(logging, level.upper(), logging.INFO)
    fields = {k: v for k, v in scrub(fields).items() if k not in _STD_ATTRS}
    fields["audit"] = bool(fields.get("audit", False))
    logger = _audit if fields["audit"] else _log
    logger.log(lvl, event, extra={"event": event, **fields}, exc_info=exc_info)
