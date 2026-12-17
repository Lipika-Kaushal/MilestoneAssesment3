"""Run the whole platform locally without Docker: one uvicorn process per
service on the ports in common/config.py, the event broker as the bus, SQLite
databases under .data/. Open http://localhost:8100 afterwards.

    python scripts/run_local.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.config import SERVICE_PORTS  # noqa: E402

MODULES = {
    "event_broker": "services.event_broker.app.main:app",
    **{n: f"services.{n}.app.main:app" for n in ("identity", "patient", "doctor_staff", "appointment", "emr", "lab",
                                                  "pharmacy", "billing", "bed_ward", "notification", "gateway")},
    "mcp": "agents.mcp_servers.server:app",
    "agents": "agents.runtime:app",
    "orchestrator": "agents.orchestrator.app:app",
}


def main() -> None:
    env = {**os.environ, "EVENT_BUS": "http", "APP_ENV": os.environ.get("APP_ENV", "dev"), "PYTHONPATH": str(ROOT)}
    procs = []
    for name, module in MODULES.items():
        port = SERVICE_PORTS[name]
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", module, "--port", str(port), "--log-level", "warning"],
                                      cwd=ROOT, env={**env, "SERVICE_NAME": name}))
        print(f"started {name:<14} http://localhost:{port}")
        if name == "event_broker":
            time.sleep(2)
    print("\nConsole: http://localhost:8100   (Ctrl+C to stop)")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
