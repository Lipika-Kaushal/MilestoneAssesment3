"""JWT validation and role-based access (section 6.2, 6.3).

Tokens are signed by the identity service. Every service validates the token
again (defence in depth) and enforces role and patient-scope checks itself."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

import jwt
from fastapi import Request

from .config import app_env, env, env_int
from .context import token_var, user_role_var
from .errors import AppError
from .logging import log_event
from .telemetry import inc, service_name

ROLES = (
    "patient", "receptionist", "doctor", "nurse", "lab_technician", "pharmacist",
    "billing_officer", "administrator", "sre", "service",
)


def _secret() -> str:
    secret = env("JWT_SECRET")
    if not secret:
        if app_env() not in ("dev", "test"):
            raise AppError("CONFIG_ERROR", "JWT_SECRET is not configured")
        secret = "dev-only-jwt-secret-change-me-0123456789"
    return secret


def issuer() -> str:
    return env("JWT_ISSUER", "smarthospital-identity")


def audience() -> str:
    return env("JWT_AUDIENCE", "smarthospital")


@dataclass
class User:
    sub: str
    role: str
    patient_id: str | None = None
    doctor_id: str | None = None
    token: str | None = None
    claims: dict = field(default_factory=dict)

    @property
    def is_service(self) -> bool:
        return self.role == "service"


def issue_token(sub: str, role: str, ttl_seconds: int | None = None, **extra) -> str:
    now = int(time.time())
    claims = {
        "sub": sub, "role": role, "iss": issuer(), "aud": audience(), "iat": now,
        "exp": now + (ttl_seconds or env_int("JWT_TTL_SECONDS", 900)), "jti": uuid.uuid4().hex,
    }
    claims.update({k: v for k, v in extra.items() if v is not None})
    return jwt.encode(claims, _secret(), algorithm="HS256")


_service_tokens: dict = {}


def service_token(name_override: str | None = None) -> str:
    """Short-lived token used for service-to-service calls and event handlers."""
    name = name_override or service_name()
    cached = _service_tokens.get(name)
    if cached and cached[1] - time.time() > 60:
        return cached[0]
    token = issue_token(name, "service", ttl_seconds=600)
    _service_tokens[name] = (token, time.time() + 600)
    return token


def decode_token(token: str) -> User:
    try:
        claims = jwt.decode(token, _secret(), algorithms=["HS256"], audience=audience(), issuer=issuer())
    except jwt.ExpiredSignatureError as exc:
        raise AppError("AUTH_INVALID", "Token expired", details={"reason": "expired"}) from exc
    except jwt.PyJWTError as exc:
        raise AppError("AUTH_INVALID", "Invalid token", details={"reason": "invalid"}) from exc
    if claims.get("role") not in ROLES:
        raise AppError("AUTH_INVALID", "Unknown role", details={"reason": "role"})
    return User(sub=claims["sub"], role=claims["role"], patient_id=claims.get("patient_id"),
                doctor_id=claims.get("doctor_id"), token=token, claims=claims)


def authenticate(request: Request) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        _auth_failure(request, "missing")
        raise AppError("AUTH_INVALID", "Missing bearer token")
    try:
        user = decode_token(header.split(" ", 1)[1].strip())
    except AppError as exc:
        _auth_failure(request, exc.details.get("reason", "invalid"))
        raise
    user_role_var.set(user.role)
    token_var.set(user.token)
    request.state.user = user
    return user


def _auth_failure(request: Request, reason: str) -> None:
    inc("sh.auth.failures", reason=reason, service=service_name())
    log_event("auth.token_invalid", level="WARNING", error_code="AUTH_INVALID", reason=reason,
              operation=f"{request.method} {request.url.path}", source=_client_ip(request), audit=True)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def forbid(user: User, request: Request | None, reason: str) -> AppError:
    inc("sh.auth.failures", reason="forbidden", service=service_name())
    log_event("access.denied", level="WARNING", error_code="AUTH_FORBIDDEN", user_role=user.role,
              reason=reason, operation=f"{request.method} {request.url.path}" if request else None,
              source=_client_ip(request) if request else None, audit=True)
    return AppError("AUTH_FORBIDDEN", "You do not have permission for this action")


def require_role(*roles: str, allow_service: bool = True):
    """FastAPI dependency: deny by default unless the caller has one of the roles."""
    allowed = set(roles) | ({"service"} if allow_service else set())

    def dependency(request: Request) -> User:
        user = authenticate(request)
        if user.role not in allowed:
            raise forbid(user, request, f"role {user.role} not in {sorted(allowed)}")
        return user

    return dependency


def ensure_patient_scope(user: User, patient_id: str, request: Request | None = None) -> None:
    """Patients may only touch their own records."""
    if user.role == "patient" and user.patient_id != patient_id:
        raise forbid(user, request, "patient scope")
