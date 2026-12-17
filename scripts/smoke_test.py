"""Smoke test against a running platform (local, docker compose or Azure gateway).

    python scripts/smoke_test.py --base-url http://localhost:8100
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date, timedelta

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8100")
    ap.add_argument("--password", default=os.environ.get("SEED_USER_PASSWORD", "Demo@12345"))
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base_url, timeout=30)
    checks = []

    def check(name, ok):
        checks.append((name, ok))
        print(("PASS " if ok else "FAIL ") + name)

    check("gateway /health", c.get("/health").status_code == 200)
    check("401 without token", c.get("/v1/patients/P-1001").status_code == 401)
    tok = c.post("/v1/auth/login", json={"username": "patient.asha", "password": args.password}).json()["access_token"]
    h = {"authorization": f"Bearer {tok}"}
    check("403 for another patient", c.get("/v1/patients/P-1002", headers=h).status_code == 403)
    day = date.today() + timedelta(days=2)
    day += timedelta(days=1) if day.weekday() == 6 else timedelta()
    started = time.perf_counter()
    slots = c.get("/v1/appointments/slots", params={"department": "dermatology", "date": day.isoformat()}, headers=h)
    check(f"slot search ({(time.perf_counter() - started) * 1000:.0f} ms)", slots.status_code == 200)
    chat = c.post("/v1/chat", json={"message": "What are the visiting hours?"}, headers=h)
    check("orchestrator FAQ answer with citation", chat.status_code == 200 and bool(chat.json().get("citations")))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
