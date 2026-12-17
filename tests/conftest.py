"""Session-wide in-process platform: all services, MCP tools, agents and the
orchestrator, wired through the routing transport and the in-memory bus."""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update({"DATA_DIR": tempfile.mkdtemp(prefix="sh-test-"), "APP_ENV": "test", "BACKGROUND_WORKERS": "false",
                   "EVENT_BUS": "memory", "LLM_MODE": "offline", "GATEWAY_RATE_LIMIT_PER_MINUTE": "100000"})
for key in ("DATABASE_URL", "AOAI_ENDPOINT", "SEARCH_ENDPOINT", "APPLICATIONINSIGHTS_CONNECTION_STRING"):
    os.environ.pop(key, None)

import pytest  # noqa: E402

from common.testing import LocalPlatform  # noqa: E402

SERVICES = ["identity", "patient", "doctor_staff", "appointment", "emr", "lab", "pharmacy", "billing", "bed_ward",
            "notification", "gateway"]
PASSWORD = "Demo@12345"
# Remote mode: E2E_BASE_URL=https://<gateway> runs the same scenario tests against the deployed platform.
REMOTE = os.environ.get("E2E_BASE_URL", "").rstrip("/")
if REMOTE:
    PASSWORD = os.environ.get("SEED_USER_PASSWORD", PASSWORD)


class _RemotePlatform:
    """Deployed platform: events are delivered by the services' background workers, so pump() waits."""

    def pump(self, seconds: float = 6.0) -> None:
        import time
        time.sleep(seconds)

    def __getattr__(self, name):  # stop/start/bus access are only possible in-process
        pytest.skip(f"'{name}' needs the in-process platform")


@pytest.fixture(scope="session")
def platform():
    if REMOTE:
        yield _RemotePlatform()
        return
    apps = {n: importlib.import_module(f"services.{n}.app.main").app for n in SERVICES}
    apps["mcp"] = importlib.import_module("agents.mcp_servers.server").app
    apps["agents"] = importlib.import_module("agents.runtime").app
    apps["orchestrator"] = importlib.import_module("agents.orchestrator.app").app
    with LocalPlatform(apps) as p:
        yield p


@pytest.fixture(scope="session")
def gw(platform):
    if REMOTE:
        import httpx
        with httpx.Client(base_url=REMOTE, timeout=60) as c:
            yield c
        return
    yield platform.clients["gateway"]


@pytest.fixture(scope="session")
def login(gw):
    cache = {}

    def _login(username: str) -> dict:
        if username not in cache:
            r = gw.post("/v1/auth/login", json={"username": username, "password": PASSWORD})
            assert r.status_code == 200, r.text
            cache[username] = {"authorization": "Bearer " + r.json()["access_token"]}
        return cache[username]
    return _login
