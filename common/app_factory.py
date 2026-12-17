"""Service template: every service is built with create_app so that it ships
with health checks, correlation ids, tracing, RED metrics, structured logs,
the error model and the background event worker from its first commit."""
from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager
from typing import Callable

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry.trace import SpanKind

from .auth import require_role
from .config import env_bool, env_float
from .context import correlation_id_var, new_correlation_id, service_var, token_var, user_role_var
from .db import ServiceDB, row_dict
from .errors import AppError, error_body, install_error_handlers
from .events import EventConsumer, get_bus, outbox_backlog, relay_outbox
from .logging import log_event, setup_logging
from .telemetry import METRICS, extract_context, inc, observe, setup_telemetry, span


class Worker:
    """Background loop: outbox relay, event consumption and periodic jobs.
    Tests disable the thread (BACKGROUND_WORKERS=false) and call run_once()."""

    def __init__(self, service: str, db: ServiceDB | None, consumer: EventConsumer | None, periodic: list[Callable]):
        self.service, self.db, self.consumer, self.periodic = service, db, consumer, periodic
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> int:
        token = service_var.set(self.service)
        try:
            return self._run_once()
        finally:
            service_var.reset(token)

    def _run_once(self) -> int:
        work = 0
        if self.db is not None:
            work += relay_outbox(self.db)
        if self.consumer is not None:
            work += self.consumer.consume_once()
        for job in self.periodic:
            work += job() or 0
        return work

    def _loop(self) -> None:
        interval = env_float("EVENT_POLL_INTERVAL", 0.5)
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:  # keep the loop alive; the failure is logged
                log_event("worker.error", level="ERROR", error_code=getattr(exc, "code", "INTERNAL"), exc_info=exc)
                time.sleep(2)
            self._stop.wait(interval)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="event-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


def create_app(service: str, db: ServiceDB | None = None, *, title: str | None = None,
               handlers: dict | None = None, periodic: list[Callable] | None = None,
               subscription: str | None = None, startup: list[Callable] | None = None) -> FastAPI:
    setup_logging(service)
    setup_telemetry(service)
    consumer = EventConsumer(db, subscription or service, handlers) if handlers else None
    worker = Worker(service, db, consumer, periodic or [])

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if db is not None:
            db.migrate()
        for fn in startup or []:
            fn()
        if env_bool("BACKGROUND_WORKERS", True):
            worker.start()
        log_event("service.started")
        yield
        worker.stop()

    app = FastAPI(title=title or service, version="1.0", lifespan=lifespan,
                  description=f"Smart Hospital Platform - {service}. Synthetic data only.")
    app.state.worker = worker
    app.state.db = db
    install_error_handlers(app)

    @app.middleware("http")
    async def telemetry_middleware(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or new_correlation_id()
        cid_token = correlation_id_var.set(cid)
        role_token = user_role_var.set(None)
        tok_token = token_var.set(None)
        svc_token = service_var.set(service)
        started = time.perf_counter()
        ctx = extract_context(dict(request.headers))
        status = 500
        try:
            with span(f"{request.method} {request.url.path}", kind=SpanKind.SERVER, context=ctx,
                      http_method=request.method, service=service) as s:
                try:
                    response = await call_next(request)
                except Exception as exc:  # pragma: no cover - handled by error handlers
                    log_event("request.failed", level="ERROR", error_code="INTERNAL", exc_info=exc)
                    response = JSONResponse(error_body("INTERNAL", "Unexpected error"), status_code=500)
                status = response.status_code
                route = _route_template(request)
                s.update_name(f"{request.method} {route}")
                s.set_attribute("http.route", route)
                s.set_attribute("http.status_code", status)
                if user_role_var.get():
                    s.set_attribute("enduser.role", user_role_var.get())
            response.headers["x-correlation-id"] = cid
            return response
        finally:
            duration = (time.perf_counter() - started) * 1000
            route = _route_template(request)
            if route not in ("/health", "/ready", "/metrics"):
                inc("sh.http.requests", service=service, route=f"{request.method} {route}",
                    status_class=f"{status // 100}xx")
                observe("sh.http.duration_ms", duration, service=service, route=f"{request.method} {route}")
                log_event("http.request", operation=f"{request.method} {route}", status=status,
                          duration_ms=round(duration, 1))
            correlation_id_var.reset(cid_token)
            user_role_var.reset(role_token)
            token_var.reset(tok_token)
            service_var.reset(svc_token)

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok", "service": service}

    @app.get("/ready", tags=["health"])
    def ready():
        checks = {}
        try:
            if db is not None:
                db.ping()
                checks["database"] = "ok"
            if handlers or db is not None:
                get_bus()
                checks["event_bus"] = "ok"
        except Exception as exc:
            checks["error"] = type(exc).__name__
            return JSONResponse({"status": "not_ready", "checks": checks}, status_code=503)
        return {"status": "ready", "checks": checks}

    @app.get("/metrics", tags=["observability"])
    def metrics(user=Depends(require_role("sre", "administrator"))):
        snap = METRICS.snapshot()
        if db is not None:
            snap["outbox_backlog"] = outbox_backlog(db)
        return snap

    if db is not None:
        @app.get("/v1/internal/failed-work", tags=["operations"])
        def failed_work(user=Depends(require_role("sre", "administrator"))):
            with db.session() as s:
                rows = s.query(db.base.FailedWork).filter(db.base.FailedWork.resolved.is_(False)).all()
                return [row_dict(r, exclude=("payload",)) for r in rows]

        @app.post("/v1/internal/failed-work/{item_id}/redrive", tags=["operations"])
        def redrive(item_id: int, user=Depends(require_role("sre", "administrator"))):
            with db.session() as s:
                row = s.get(db.base.FailedWork, item_id)
                if row is None:
                    raise AppError("NOT_FOUND", "failed work not found")
                row.status, row.resolved = "redriven", True
            bus = get_bus()
            replayed = 0
            if hasattr(bus, "replay_dead_letters") and consumer is not None:
                for topic in consumer.topics:
                    replayed += bus.replay_dead_letters(topic, consumer.subscription)
            log_event("failed_work.redriven", item_id=item_id, replayed=replayed)
            return {"id": item_id, "status": "redriven", "replayed": replayed}

        @app.get("/v1/internal/audit", tags=["operations"])
        def audit_records(limit: int = 100, user=Depends(require_role("administrator"))):
            with db.session() as s:
                rows = s.query(db.base.AuditRecord).order_by(db.base.AuditRecord.id.desc()).limit(limit).all()
                return [row_dict(r) for r in rows]

    return app
