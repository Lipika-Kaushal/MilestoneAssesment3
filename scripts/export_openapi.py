"""Write services/<name>/openapi.json for every business service and the gateway.

    python scripts/export_openapi.py
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("APP_ENV", "dev")
os.environ.setdefault("BACKGROUND_WORKERS", "false")

SERVICES = ("identity", "patient", "doctor_staff", "appointment", "emr", "lab", "pharmacy", "billing",
            "bed_ward", "notification", "gateway", "event_broker")


def main() -> None:
    for name in SERVICES:
        app = importlib.import_module(f"services.{name}.app.main").app
        out = ROOT / "services" / name / "openapi.json"
        out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
