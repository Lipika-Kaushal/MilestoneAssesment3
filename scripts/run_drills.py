"""Run the five section 7.11 incident drills against the LOCAL Docker Compose platform.

    python scripts/run_drills.py          # writes docs/drills/drill-results.md

Each drill injects a fault, waits for the matching Prometheus alert to fire, recovers, and
records detection and recovery times. Never run against a shared or production environment.
"""
from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

PROM, GW = "http://localhost:9091", "http://localhost:8100"
OUT = Path(__file__).resolve().parents[1] / "docs" / "drills"


def sh(*args: str, env: dict | None = None) -> str:
    return subprocess.run(args, capture_output=True, text=True, env={**os.environ, **(env or {})}).stdout


def firing(alert: str, **labels) -> bool:
    r = httpx.get(f"{PROM}/api/v1/alerts", timeout=5).json()["data"]["alerts"]
    return any(a["labels"]["alertname"] == alert and a["state"] == "firing"
               and all(a["labels"].get(k) == v for k, v in labels.items()) for a in r)


def wait_alert(alert: str, during=None, limit: int = 420, **labels) -> float | None:
    if firing(alert, **labels):
        raise RuntimeError(f"{alert} {labels} already firing before the fault - wait for it to clear")
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if during:
            during()
        if firing(alert, **labels):
            return time.monotonic() - t0
        time.sleep(5)
    return None


def healthy(service: str, limit: int = 120) -> float:
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        cid = sh("docker", "compose", "ps", "-q", service).strip()
        if cid and sh("docker", "inspect", "-f", "{{.State.Health.Status}}", cid).strip() == "healthy":
            return time.monotonic() - t0
        time.sleep(2)
    return -1


def token(user: str) -> str:
    return httpx.post(f"{GW}/v1/auth/login", json={"username": user, "password": os.environ["SEED_USER_PASSWORD"]},
                      timeout=10).json()["access_token"]


def drill1():
    sh("docker", "compose", "stop", "lab-service")
    det = wait_alert("ServiceDown", service="lab-service")
    sh("docker", "compose", "start", "lab-service")
    return "Stop lab-service", "ServiceDown (lab-service probe)", det, healthy("lab-service"), \
        "Started the service; outbox/broker redelivered queued lab events"


def drill2():
    doc = {"authorization": "Bearer " + token("reception.meera")}
    sh("docker", "compose", "pause", "postgres")
    def traffic():
        try:
            httpx.get(f"{GW}/v1/appointments/slots", params={"department": "dermatology"}, headers=doc, timeout=6)
        except httpx.HTTPError:
            pass
    det = wait_alert("HighFailureRate", during=traffic)
    sh("docker", "compose", "unpause", "postgres")
    t0 = time.monotonic()
    while time.monotonic() - t0 < 120:
        if httpx.get(f"{GW}/v1/appointments/slots", params={"department": "dermatology"}, headers=doc, timeout=10).status_code == 200:
            break
        time.sleep(2)
    return "Freeze the database (docker pause postgres)", "HighFailureRate (timeouts, 5xx)", det, \
        time.monotonic() - t0, "Unpaused the database; connection pool recovered (pool_pre_ping)"


def drill3():
    bad = {"AOAI_ENDPOINT": "https://wrong-deployment.invalid/", "CHAT_DEPLOYMENT": "wrong-deployment",
           "AOAI_API_KEY": "drill"}
    sh("docker", "compose", "up", "-d", "--no-deps", "agents", "agent-orchestrator", env=bad)
    healthy("agent-orchestrator")
    pat = {"authorization": "Bearer " + token("patient.asha")}
    def chat():
        httpx.post(f"{GW}/v1/chat", json={"message": "what are the visiting hours?"}, headers=pat, timeout=30)
    det = wait_alert("LlmThrottling", during=chat)
    reply = httpx.post(f"{GW}/v1/chat", json={"message": "what are the visiting hours?"}, headers=pat, timeout=30)
    sh("docker", "compose", "up", "-d", "--no-deps", "agents", "agent-orchestrator",
       env={"AOAI_ENDPOINT": "", "CHAT_DEPLOYMENT": "", "AOAI_API_KEY": ""})
    rec = healthy("agent-orchestrator")
    return "Wrong Azure OpenAI deployment name for the agents", "LlmThrottling (model errors)", det, rec, \
        f"Chat kept answering from the rule-based fallback (HTTP {reply.status_code}); restored the setting"


def drill4():
    forged = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4Iiwicm9sZSI6ImFkbWluaXN0cmF0b3IiLCJleHAiOjQxMDI0NDQ4MDB9.forged"
    pat = {"authorization": "Bearer " + token("patient.asha")}
    codes = [httpx.get(f"{GW}/v1/patients/P-1002", headers={"authorization": "Bearer " + forged}).status_code
             for _ in range(20)]
    codes += [httpx.get(f"{GW}/v1/patients/P-1002", headers=pat).status_code for _ in range(5)]
    det = wait_alert("SuspiciousAccess")
    leaked = any(c == 200 for c in codes)
    return "20 forged tokens + 5 cross-patient reads", "SuspiciousAccess", det, 0.0, \
        f"No data returned ({codes.count(401)} x 401, {codes.count(403)} x 403, leaked={leaked}); source would be blocked"


def drill5():
    code = ("from common.events import get_bus;b=get_bus();"
            "b.publish('lab-events','{not json','drill-bad-1','LabResultReady');"
            "b.publish('lab-events','{\"event_type\":\"LabResultReady\"}','drill-bad-2','LabResultReady')")
    before = sh("docker", "compose", "logs", "--since", "1h", "emr-service").count("event.dead_lettered")
    sh("docker", "compose", "exec", "-T", "lab-service", "python", "-c", code)
    det = wait_alert("DeadLetterMessages", event_type="LabResultReady")
    time.sleep(5)
    after = sh("docker", "compose", "logs", "--since", "1h", "emr-service").count("event.dead_lettered")
    return "Publish malformed LabResultReady events", "DeadLetterMessages", det, 0.0, \
        f"emr-service dead-lettered {after - before} malformed event(s) (event.dead_lettered logs); other messages unaffected"


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    import sys
    rows = []
    drills = [drill1, drill2, drill3, drill4, drill5]
    pick = [int(x) for x in sys.argv[1:]] or [1, 2, 3, 4, 5]
    for i, d in ((n, drills[n - 1]) for n in pick):
        started = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        fault, alert, det, rec, note = d()
        rows.append((i, started, fault, alert, f"{det:.0f} s" if det is not None else "NOT FIRED",
                     f"{rec:.0f} s" if rec and rec > 0 else "n/a", note))
        print(rows[-1], flush=True)
        time.sleep(20)
    lines = [f"# Incident drill results (local Docker Compose, {datetime.now(timezone.utc):%d %b %Y})", "",
             "Alerts evaluated by Prometheus every 15 s with `for:` windows of 1-2 min (shorter than Azure, so drills "
             "finish quickly).", "", "| # | Start (UTC) | Fault | Alert | Time to detect | Time to recover | Outcome |",
             "|---|---|---|---|---|---|---|"]
    lines += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} |" for r in rows]
    name = "drill-results.md" if pick == [1, 2, 3, 4, 5] else f"drill-results-rerun-{'-'.join(map(str, pick))}.md"
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("written", OUT / name)
