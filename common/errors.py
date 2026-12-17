"""Error taxonomy (section 7.9) and the consistent error response format."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from .context import get_correlation_id
from .logging import log_event

ERROR_CATALOGUE = {
    "DEP_TIMEOUT": (504, True),
    "DEP_UNAVAILABLE": (503, True),
    "DB_ERROR": (500, True),
    "DB_CONFLICT": (409, False),
    "EVENT_PUBLISH_FAILED": (503, True),
    "EVENT_DEAD_LETTER": (500, False),
    "AUTH_INVALID": (401, False),
    "AUTH_FORBIDDEN": (403, False),
    "VALIDATION_ERROR": (422, False),
    "NOT_FOUND": (404, False),
    "CONFLICT": (409, False),
    "LLM_RATE_LIMIT": (429, True),
    "LLM_TIMEOUT": (504, True),
    "GUARDRAIL_BLOCKED": (422, False),
    "APPROVAL_EXPIRED": (410, False),
    "APPROVAL_REQUIRED": (409, False),
    "CONFIG_ERROR": (500, False),
    "RATE_LIMITED": (429, True),
    "INTERNAL": (500, False),
}


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int | None = None, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status or ERROR_CATALOGUE.get(code, (500, False))[0]
        self.details = details or {}

    @property
    def retryable(self) -> bool:
        return ERROR_CATALOGUE.get(self.code, (500, False))[1]


def not_found(what: str) -> AppError:
    return AppError("NOT_FOUND", f"{what} not found")


def error_body(code: str, message: str, details: dict | None = None) -> dict:
    body = {"error": {"code": code, "message": message, "correlation_id": get_correlation_id()}}
    if details:
        body["error"]["details"] = details
    return body


def _mark_span(code: str) -> None:
    span = trace.get_current_span()
    span.set_attribute("error.code", code)
    span.set_status(Status(StatusCode.ERROR, code))


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        _mark_span(exc.code)
        level = "ERROR" if exc.status >= 500 else "WARNING"
        log_event("request.error", level=level, error_code=exc.code, status=exc.status,
                  operation=f"{request.method} {request.url.path}")
        return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        _mark_span("VALIDATION_ERROR")
        fields = [".".join(str(p) for p in e.get("loc", [])) for e in exc.errors()]
        log_event("request.invalid", level="WARNING", error_code="VALIDATION_ERROR", status=422,
                  operation=f"{request.method} {request.url.path}", fields=fields)
        return JSONResponse(error_body("VALIDATION_ERROR", "Invalid input", {"fields": fields}), status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        _mark_span("INTERNAL")
        log_event("request.failed", level="ERROR", error_code="INTERNAL", status=500,
                  operation=f"{request.method} {request.url.path}", exc_info=exc)
        return JSONResponse(error_body("INTERNAL", "Unexpected error"), status_code=500)
