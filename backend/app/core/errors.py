"""Consistent error envelope + correlation IDs."""
from __future__ import annotations

import contextvars
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("stratum")
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")


class DomainError(Exception):
    """Raised by domain services for invariant violations. Mapped to HTTP status by code."""

    status_code = 400

    def __init__(self, message: str, code: str = "domain_error", details: dict | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}
        if status_code:
            self.status_code = status_code


class NotFound(DomainError):
    status_code = 404

    def __init__(self, what: str):
        super().__init__(f"{what} not found", code="not_found")


class Forbidden(DomainError):
    status_code = 403

    def __init__(self, message: str = "Not permitted"):
        super().__init__(message, code="forbidden")


class Conflict(DomainError):
    status_code = 409


def _body(code: str, message: str, details=None):
    return {"error": {"code": code, "message": message, "details": details or {}, "correlation_id": correlation_id_var.get()}}


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def correlation(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        token = correlation_id_var.set(cid)
        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(token)
        response.headers["x-correlation-id"] = cid
        return response

    @app.exception_handler(DomainError)
    async def domain_handler(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message, exc.details))

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(_: Request, exc: StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code, content=_body("http_error", str(exc.detail)), headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        errs = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse(status_code=422, content=_body("validation_error", "Request validation failed", {"errors": errs}))

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content=_body("internal_error", "Internal server error"))
