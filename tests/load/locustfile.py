"""Load test for booking and check-in (section 10.1: 200 users for 10 minutes).

    locust -f tests/load/locustfile.py --host http://localhost:8100 -u 200 -r 20 -t 10m --headless
Compare p95 of 'search slots' and 'book' with the SLO (800 ms)."""
import os
import random
from datetime import date, timedelta

from locust import HttpUser, between, task

DEPTS = ["dermatology", "general_medicine", "cardiology", "ent", "orthopaedics"]


class Receptionist(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        r = self.client.post("/v1/auth/login", json={"username": "reception.meera", "password": os.environ.get("SEED_USER_PASSWORD", "Demo@12345")})
        self.client.headers["authorization"] = "Bearer " + r.json()["access_token"]

    @task(4)
    def search(self):
        day = (date.today() + timedelta(days=random.randint(1, 10))).isoformat()
        self.client.get("/v1/appointments/slots", params={"department": random.choice(DEPTS), "date": day},
                        name="search slots")

    @task(1)
    def book(self):
        day = (date.today() + timedelta(days=random.randint(1, 10))).isoformat()
        slots = self.client.get("/v1/appointments/slots", params={"department": random.choice(DEPTS), "date": day},
                                name="search slots").json().get("slots", [])
        if slots:
            with self.client.post("/v1/appointments", json={"patient_id": f"P-{random.randint(1001, 1010)}",
                                                            "slot_id": random.choice(slots)["slot_id"],
                                                            "channel": "reception"},
                                  name="book", catch_response=True) as r:
                if r.status_code == 409:
                    r.success()  # a lost race is the expected, correct outcome
