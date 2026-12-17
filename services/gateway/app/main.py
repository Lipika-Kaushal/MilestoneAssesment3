"""Local API gateway (Azure API Management plays this role in Azure; see
infra/apim). Validates JWTs, applies per-client rate limits and request size
limits, propagates the correlation id and trace context, and routes by path."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import httpx
from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, Response
from opentelemetry.trace import SpanKind

from common.app_factory import create_app
from common.auth import decode_token
from common.config import env_int, service_url
from common.context import get_correlation_id
from common.errors import AppError, error_body
from common.http import _TRANSPORT
from common.logging import log_event
from common.telemetry import inc, inject_headers, span

SERVICE = "gateway"

ROUTES = [
    (("/v1/auth", "/v1/roles", "/v1/users"), "identity"),
    (("/v1/patients",), "patient"),
    (("/v1/departments", "/v1/doctors", "/v1/slots"), "doctor_staff"),
    (("/v1/appointments", "/v1/waitlist"), "appointment"),
    (("/v1/encounters", "/v1/prescriptions", "/v1/allergies"), "emr"),
    (("/v1/lab",), "lab"),
    (("/v1/pharmacy",), "pharmacy"),
    (("/v1/invoices", "/v1/charges", "/v1/claims", "/v1/payments", "/v1/insurer"), "billing"),
    (("/v1/wards", "/v1/beds", "/v1/admissions", "/v1/occupancy"), "bed_ward"),
    (("/v1/notifications",), "notification"),
    (("/v1/chat", "/v1/approvals", "/v1/workflows", "/v1/agents"), "orchestrator"),
]
PUBLIC = {"/v1/auth/login"}
UI_DIR = Path(__file__).resolve().parents[3] / "frontend"

app = create_app(SERVICE, None, title="Smart Hospital API Gateway (local)")


class RateLimiter:
    def __init__(self):
        self.hits: dict = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self.hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


LIMITER = RateLimiter()


def resolve(path: str) -> str | None:
    for prefixes, target in ROUTES:
        if any(path == p or path.startswith(p + "/") for p in prefixes):
            return target
    return None


@app.get("/", include_in_schema=False)
def ui_root():
    return FileResponse(UI_DIR / "index.html")


UI_TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".woff2": "font/woff2",
            ".json": "application/json", ".html": "text/html"}


@app.get("/ui/{name:path}", include_in_schema=False)
def ui_file(name: str):
    path = (UI_DIR / name).resolve()
    if UI_DIR.resolve() not in path.parents or not path.is_file() or path.suffix.lower() not in UI_TYPES:
        raise AppError("NOT_FOUND", "Not found")
    return FileResponse(path, media_type=UI_TYPES[path.suffix.lower()])


@app.api_route("/v1/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], tags=["gateway"])
async def proxy(rest: str, request: Request):
    path = "/v1/" + rest
    target = resolve(path)
    if target is None:
        raise AppError("NOT_FOUND", "No route")
    body = await request.body()
    if len(body) > env_int("GATEWAY_MAX_BODY_BYTES", 256 * 1024):
        raise AppError("VALIDATION_ERROR", "Request body too large", status=413)
    role, client_key = "anonymous", request.client.host if request.client else "unknown"
    if path not in PUBLIC:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            inc("sh.auth.failures", reason="missing", service=SERVICE)
            log_event("auth.token_invalid", level="WARNING", error_code="AUTH_INVALID", reason="missing",
                      source=client_key, audit=True)
            return JSONResponse(error_body("AUTH_INVALID", "Missing bearer token"), status_code=401)
        try:
            user = decode_token(header.split(" ", 1)[1].strip())
        except AppError as exc:
            inc("sh.auth.failures", reason=exc.details.get("reason", "invalid"), service=SERVICE)
            log_event("auth.token_invalid", level="WARNING", error_code="AUTH_INVALID",
                      reason=exc.details.get("reason"), source=client_key, audit=True)
            return JSONResponse(error_body(exc.code, exc.message), status_code=401)
        role, client_key = user.role, f"user:{user.sub}"
    if not LIMITER.allow(client_key, env_int("GATEWAY_RATE_LIMIT_PER_MINUTE", 600)):
        log_event("gateway.rate_limited", level="WARNING", error_code="RATE_LIMITED", user_role=role)
        return JSONResponse(error_body("RATE_LIMITED", "Too many requests"), status_code=429,
                            headers={"retry-after": "60"})
    headers = {k: v for k, v in request.headers.items()
               if k.lower() in ("authorization", "content-type", "accept")}
    headers["x-correlation-id"] = get_correlation_id()
    headers["x-forwarded-for"] = request.client.host if request.client else "unknown"
    with span("gateway.request", kind=SpanKind.INTERNAL, route=path.split("?")[0][:80], role=role,
              target=target) as s:
        inject_headers(headers)
        try:
            async with httpx.AsyncClient(transport=_async_transport(), timeout=60) as c:
                upstream = await c.request(request.method, service_url(target) + path, params=request.query_params,
                                           content=body, headers=headers)
        except httpx.HTTPError:
            s.set_attribute("status", 503)
            return JSONResponse(error_body("DEP_UNAVAILABLE", f"{target} unavailable"), status_code=503)
        s.set_attribute("status", upstream.status_code)
    passthrough = {k: v for k, v in upstream.headers.items() if k.lower() in ("content-type", "content-disposition")}
    passthrough["x-correlation-id"] = get_correlation_id()
    return Response(content=upstream.content, status_code=upstream.status_code, headers=passthrough)


def _async_transport():
    t = _TRANSPORT.get("async_transport")
    return t
