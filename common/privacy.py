"""Pseudonymisation and masking helpers (section 6.1 and 7.12)."""
from __future__ import annotations

import hashlib
import hmac
import re

from .config import app_env, env

# Keys that must never reach logs, traces or metric dimensions.
DENY_KEYS = {
    "name", "full_name", "first_name", "last_name", "patient_name", "phone", "email",
    "address", "dob", "date_of_birth", "insurance_id", "notes", "note", "text",
    "free_text", "prompt", "response", "message_text", "symptoms", "value", "values",
    "contact", "password", "token", "authorization",
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?<![\d-])(?:\+\d{1,3}[\s-]?)?\d{5}[\s-]?\d{5}(?![\d-])")


def _hmac_key() -> bytes:
    key = env("PATIENT_REF_HMAC_KEY")
    if not key:
        if app_env() not in ("dev", "test"):
            raise RuntimeError("CONFIG_ERROR: PATIENT_REF_HMAC_KEY is required")
        key = "dev-only-patient-ref-key"
    return key.encode()


def patient_ref(patient_id: str | None) -> str | None:
    """Keyed hash so support staff can follow a case without seeing identity."""
    if not patient_id:
        return None
    digest = hmac.new(_hmac_key(), str(patient_id).encode(), hashlib.sha256).hexdigest()
    return "p_" + digest[:10]


def mask_text(value: str) -> str:
    value = EMAIL_RE.sub("[email]", value)
    return PHONE_RE.sub("[phone]", value)


def scrub(fields: dict) -> dict:
    """Remove denied keys and mask contact patterns from telemetry fields."""
    clean = {}
    for key, value in fields.items():
        if key.lower() in DENY_KEYS:
            continue
        if isinstance(value, str):
            value = mask_text(value)
        elif isinstance(value, dict):
            value = scrub(value)
        clean[key] = value
    return clean


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    return "******" + digits[-4:]
