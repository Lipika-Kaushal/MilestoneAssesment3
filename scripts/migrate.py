"""Apply the versioned schema of one or all services (controlled migration step).

Each service also runs this at start-up; run it on its own before switching traffic:
    DATABASE_URL=postgresql://... python scripts/migrate.py appointment
    python scripts/migrate.py --all          # local SQLite / compose
"""
import argparse
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SERVICES = ["identity", "patient", "doctor_staff", "appointment", "emr", "lab",
            "pharmacy", "billing", "bed_ward", "notification"]


def migrate(name: str) -> None:
    sys.path.insert(0, str(ROOT / "services" / name))
    module = importlib.import_module(f"services.{name}.app.main")
    module.db.migrate()
    print(f"{name}: migrated")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("service", nargs="?", choices=SERVICES)
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    for s in (SERVICES if a.all else [a.service] if a.service else p.error("give a service or --all")):
        migrate(s)
