"""Resilient service-to-service HTTP client: timeout, retry with backoff for
idempotent calls, circuit breaker, and propagation of correlation id,
traceparent and caller identity."""
from __future__ import annotations

import threading
import time

import httpx
from opentelemetry.trace import SpanKind

from .auth import service_token
from .config import env_float, service_url
from .context import get_correlation_id, token_var
from .errors import AppError
from .logging import log_event
from .telemetry import inc, inject_headers, span

# Tests replace this with a transport that routes hosts to in-process apps.
_TRANSPORT: dict = {"transport": None}


def set_transport(transport: httpx.BaseTransport | None) -> None:
    _TRANSPORT["transport"] = transport


class CircuitBreaker:
    def __init__(self, threshold: int = 5, reset_seconds: float = 30.0):
        self.threshold, self.reset_seconds = threshold, reset_seconds
        self.failures, self.opened_at = 0, 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self.failures < self.threshold:
                return True
            if time.monotonic() - self.opened_at > self.reset_seconds:
                self.failures = self.threshold - 1  # half-open: one trial call
                return True
            return False

    def success(self) -> None:
        with self._lock:
            self.failures = 0

    def failure(self) -> bool:
        with self._lock:
            self.failures += 1
            if self.failures == self.threshold:
                self.opened_at = time.monotonic()
                return True
            return False


_BREAKERS: dict[str, CircuitBreaker] = {}


class ServiceClient:
    def __init__(self, target: str, base_url: str | None = None):
        self.target = target
        self._base_url = base_url

    @property
    def base_url(self) -> str:
        return self._base_url or service_url(self.target)

    def _breaker(self) -> CircuitBreaker:
        return _BREAKERS.setdefault(self.target, CircuitBreaker())

    def request(self, method: str, path: str, *, json=None, params=None, token: str | None = None,
                as_service: bool = False, timeout: float | None = None, retries: int | None = None,
                idempotent: bool | None = None, headers: dict | None = None) -> httpx.Response:
        method = method.upper()
        idempotent = method in ("GET", "PUT", "DELETE", "HEAD") if idempotent is None else idempotent
        retries = (2 if idempotent else 0) if retries is None else retries
        timeout = timeout or env_float("HTTP_TIMEOUT_SECONDS", 5.0)
        breaker = self._breaker()
        if not breaker.allow():
            inc("sh.circuit_breaker.open", target=self.target)
            raise AppError("DEP_UNAVAILABLE", f"{self.target} circuit open")
        caller_token = service_token() if as_service else (token or token_var.get() or service_token())
        hdrs = {"x-correlation-id": get_correlation_id(), "authorization": f"Bearer {caller_token}"}
        hdrs.update(headers or {})
        last_error: AppError | None = None
        for attempt in range(retries + 1):
            with span(f"{method} {self.target}{path.split('?')[0]}", kind=SpanKind.CLIENT,
                      peer_service=self.target, attempt=attempt) as s:
                inject_headers(hdrs)
                try:
                    with httpx.Client(transport=_TRANSPORT["transport"], timeout=timeout) as client:
                        response = client.request(method, self.base_url + path, json=json, params=params, headers=hdrs)
                except httpx.TimeoutException:
                    last_error = AppError("DEP_TIMEOUT", f"{self.target} timed out")
                except httpx.TransportError:
                    last_error = AppError("DEP_UNAVAILABLE", f"{self.target} unavailable")
                else:
                    s.set_attribute("http.status_code", response.status_code)
                    if response.status_code < 500:
                        breaker.success()
                        if response.status_code >= 400:
                            raise _downstream_error(self.target, response)
                        return response
                    last_error = AppError("DEP_UNAVAILABLE", f"{self.target} returned {response.status_code}")
            if breaker.failure():
                inc("sh.circuit_breaker.open", target=self.target)
                log_event("circuit_breaker.opened", level="WARNING", target=self.target, error_code="DEP_UNAVAILABLE")
            if attempt < retries:
                time.sleep(min(0.2 * (2 ** attempt), 2.0))
        log_event("dependency.failed", level="ERROR", target=self.target, error_code=last_error.code,
                  operation=f"{method} {path.split('?')[0]}")
        raise last_error

    def get(self, path, **kw):
        return self.request("GET", path, **kw).json()

    def post(self, path, json=None, **kw):
        return self.request("POST", path, json=json, **kw).json()

    def put(self, path, json=None, **kw):
        return self.request("PUT", path, json=json, **kw).json()


def _downstream_error(target: str, response: httpx.Response) -> AppError:
    try:
        err = response.json().get("error", {})
    except ValueError:
        err = {}
    return AppError(err.get("code", "DEP_UNAVAILABLE"), err.get("message", f"{target} error"),
                    status=response.status_code, details=err.get("details"))


def client(target: str) -> ServiceClient:
    return ServiceClient(target)
