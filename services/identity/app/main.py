"""Identity and Access service: sign-in, token issue, roles, access audit (IAM-1)."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ROLES, issue_token, require_role
from common.config import app_env, env, env_int
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError
from common.logging import log_event
from common.telemetry import inc

SERVICE = "identity-service"
Base = make_base()

# Role-based access matrix of section 6.2 (R read, W write, O own, A approve).
PERMISSIONS = {
    "patient": {"patient": "R/W (O)", "appointments": "R/W (O)", "emr": "R summary (O)", "lab": "R released (O)",
                "billing": "R (O)"},
    "receptionist": {"patient": "R/W", "appointments": "R/W", "beds": "R"},
    "doctor": {"patient": "R", "appointments": "R", "emr": "R/W/A", "lab": "R, order", "pharmacy": "R, prescribe",
               "beds": "R"},
    "nurse": {"patient": "R", "appointments": "R", "emr": "R/W (vitals)", "lab": "R", "pharmacy": "R", "beds": "R/W"},
    "lab_technician": {"patient": "R minimal", "lab": "R/W"},
    "pharmacist": {"patient": "R minimal", "emr": "R prescriptions", "pharmacy": "R/W/A"},
    "billing_officer": {"patient": "R minimal", "appointments": "R", "billing": "R/W/A"},
    "administrator": {"patient": "R", "appointments": "R", "pharmacy": "R", "billing": "R", "beds": "R/W",
                      "telemetry": "R aggregates"},
    "sre": {"telemetry": "R (no patient content)"},
}


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(32))
    patient_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    doctor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SignInAudit(Base):
    __tablename__ = "signin_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    username_hash: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(32))
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)


ITERATIONS = 120_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, iterations, salt, digest = stored.split("$")
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(check.hex(), digest)


# Synthetic users for every persona. Passwords come from SEED_USER_PASSWORD
# (a dev-only default exists so the local demo works out of the box).
SEED_USERS = [
    ("patient.asha", "patient", "P-1001", None),
    ("patient.ravi", "patient", "P-1002", None),
    ("reception.meera", "receptionist", None, None),
    ("dr.kapoor", "doctor", None, "D-01"),
    ("dr.iyer", "doctor", None, "D-03"),
    ("nurse.joseph", "nurse", None, None),
    ("lab.tech", "lab_technician", None, None),
    ("pharma.sita", "pharmacist", None, None),
    ("billing.anil", "billing_officer", None, None),
    ("admin.rao", "administrator", None, None),
    ("sre.oncall", "sre", None, None),
]

db = ServiceDB("identity", Base)


def seed_users() -> int:
    password = env("SEED_USER_PASSWORD")
    if not password:
        if app_env() not in ("dev", "test"):
            return 0
        password = "Demo@12345"
    created = 0
    with db.session() as s:
        for username, role, patient_id, doctor_id in SEED_USERS:
            if s.query(UserRow).filter_by(username=username).first() is None:
                s.add(UserRow(username=username, password_hash=hash_password(password), role=role,
                              patient_id=patient_id, doctor_id=doctor_id))
                created += 1
    return created


app = create_app(SERVICE, db, title="Identity and Access Service", startup=[seed_users])


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class CreateUser(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-z0-9._-]+$")
    password: str = Field(min_length=10, max_length=128)
    role: str
    patient_id: str | None = None
    doctor_id: str | None = None


def _username_hash(username: str) -> str:
    return hashlib.sha256(username.lower().encode()).hexdigest()[:16]


@app.post("/v1/auth/login", tags=["auth"])
def login(body: LoginRequest, request: Request):
    max_attempts = env_int("MAX_LOGIN_ATTEMPTS", 5)
    source = request.client.host if request.client else None
    with db.session() as s:
        user = s.query(UserRow).filter_by(username=body.username.lower()).first()
        ok = bool(user and user.active and user.failed_attempts < max_attempts
                  and verify_password(body.password, user.password_hash))
        if not ok:
            reason = "locked" if user and user.failed_attempts >= max_attempts else "bad_credentials"
            if user:
                user.failed_attempts += 1
            s.add(SignInAudit(username_hash=_username_hash(body.username), outcome=reason, source=source))
    if not ok:
        inc("sh.auth.failures", reason=reason, service=SERVICE)
        log_event("auth.login_failed", level="WARNING", error_code="AUTH_INVALID", reason=reason, source=source,
                  audit=True)
        raise AppError("AUTH_INVALID", "Invalid username or password")
    with db.session() as s:
        user = s.query(UserRow).filter_by(username=body.username.lower()).first()
        user.failed_attempts = 0
        s.add(SignInAudit(username_hash=_username_hash(body.username), outcome="success", source=source))
    token = issue_token(str(user.id), user.role, patient_id=user.patient_id, doctor_id=user.doctor_id,
                        username=user.username)
    log_event("auth.login_succeeded", user_role=user.role, audit=True)
    return {"access_token": token, "token_type": "bearer", "expires_in": env_int("JWT_TTL_SECONDS", 900),
            "role": user.role, "patient_id": user.patient_id, "doctor_id": user.doctor_id}


@app.get("/v1/auth/me", tags=["auth"])
def me(user=Depends(require_role(*ROLES))):
    return {"sub": user.sub, "role": user.role, "patient_id": user.patient_id, "doctor_id": user.doctor_id,
            "username": user.claims.get("username")}


@app.get("/v1/roles", tags=["auth"])
def roles(user=Depends(require_role(*ROLES))):
    return {"roles": [r for r in ROLES if r != "service"], "permissions": PERMISSIONS}


@app.post("/v1/users", status_code=201, tags=["users"])
def create_user(body: CreateUser, request: Request, user=Depends(require_role("administrator", "receptionist"))):
    if body.role not in ROLES or body.role == "service":
        raise AppError("VALIDATION_ERROR", "Unknown role")
    if user.role == "receptionist" and body.role != "patient":
        raise AppError("AUTH_FORBIDDEN", "Receptionists may only create patient accounts")
    if body.role == "patient" and not body.patient_id:
        raise AppError("VALIDATION_ERROR", "patient_id required for patient accounts")
    with db.session() as s:
        row = UserRow(username=body.username, password_hash=hash_password(body.password), role=body.role,
                      patient_id=body.patient_id, doctor_id=body.doctor_id)
        s.add(row)
        s.flush()
        audit(s, Base, user, "create", "user", str(row.id), patient_id=body.patient_id, request=request)
        return row_dict(row, exclude=("password_hash",))


@app.get("/v1/users", tags=["users"])
def list_users(user=Depends(require_role("administrator"))):
    with db.session() as s:
        return [row_dict(r, exclude=("password_hash",)) for r in s.query(UserRow).all()]
