"""Configuration loader (Appendix B keys). Values come from environment variables;
in Azure they are injected from Key Vault secret references."""
from __future__ import annotations

import os
from pathlib import Path

# Local default ports. In Docker and Azure every service listens on 8000 and
# the *_URL variables point at the internal DNS name.
SERVICE_PORTS = {
    "gateway": 8100,
    "identity": 8101,
    "patient": 8102,
    "doctor_staff": 8103,
    "appointment": 8104,
    "emr": 8105,
    "lab": 8106,
    "pharmacy": 8107,
    "billing": 8108,
    "bed_ward": 8109,
    "notification": 8110,
    "event_broker": 8120,
    "mcp": 8130,
    "agents": 8140,
    "orchestrator": 8150,
}

SERVICE_URL_ENV = {
    "identity": "IDENTITY_URL",
    "patient": "PATIENT_URL",
    "doctor_staff": "DOCTOR_STAFF_URL",
    "appointment": "APPOINTMENT_URL",
    "emr": "EMR_URL",
    "lab": "LAB_URL",
    "pharmacy": "PHARMACY_URL",
    "billing": "BILLING_URL",
    "bed_ward": "BED_WARD_URL",
    "notification": "NOTIFICATION_URL",
    "event_broker": "BROKER_URL",
    "mcp": "MCP_URL",
    "orchestrator": "ORCHESTRATOR_URL",
}

AGENT_NAMES = [
    "concierge",
    "triage",
    "clinical_docs",
    "lab_results",
    "pharmacy_safety",
    "billing_insurance",
    "operations",
]


def env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return default if value in (None, "") else value


def env_int(name: str, default: int) -> int:
    return int(env(name, str(default)))


def env_float(name: str, default: float) -> float:
    return float(env(name, str(default)))


def env_bool(name: str, default: bool) -> bool:
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


def app_env() -> str:
    return env("APP_ENV", "dev")


def service_url(name: str) -> str:
    key = SERVICE_URL_ENV.get(name)
    default = f"http://127.0.0.1:{SERVICE_PORTS[name]}"
    return (env(key, default) if key else default).rstrip("/")


def agent_url(agent: str) -> str:
    return env(f"A2A_{agent.upper()}_URL", f"http://127.0.0.1:{SERVICE_PORTS['agents']}").rstrip("/")


def data_dir() -> Path:
    path = Path(env("DATA_DIR", ".data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent
