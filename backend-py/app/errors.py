"""Every error leaves the API as RFC 9457 problem JSON with a stable "code" field the clients switch on.

Shape (same as Spring's ProblemDetail): {"type":"about:blank","title":"Not Found","status":404,"detail":"...",
"instance":"/api/v1/...","code":"NOT_FOUND", ...extra fields}.
"""
from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("app.errors")


class ApiError(Exception):
    """Business error with an HTTP status, a stable machine-readable code and optional extra fields."""

    def __init__(self, status: int, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = int(status)
        self.code = code
        self.message = message
        self.details = details or {}

    @staticmethod
    def not_found(what: str) -> "ApiError":
        return ApiError(404, "NOT_FOUND", f"{what} not found")

    @staticmethod
    def bad_request(code: str, message: str) -> "ApiError":
        return ApiError(400, code, message)

    @staticmethod
    def conflict(code: str, message: str, details: dict[str, Any] | None = None) -> "ApiError":
        return ApiError(409, code, message, details)


def problem(request: Request | None, status: int, detail: str | None, **props: Any) -> JSONResponse:
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status}
    if detail is not None:
        body["detail"] = detail
    if request is not None:
        body["instance"] = request.url.path
    body.update(props)
    headers = {}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if isinstance(props.get("retryAfterSeconds"), int):
        headers["Retry-After"] = str(props["retryAfterSeconds"])
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


# Jakarta Bean Validation wording, which the dashboard shows next to fields.
def _message(err: dict[str, Any]) -> str:
    t = err.get("type", "")
    ctx = err.get("ctx") or {}
    if t == "missing":
        return "must not be null"
    if t == "string_too_long":
        return f"size must be between 0 and {ctx.get('max_length')}"
    if t == "string_too_short":
        return "must not be blank" if ctx.get("min_length") == 1 else f"size must be at least {ctx.get('min_length')}"
    if t == "value_error" and "email" in str(err.get("msg", "")).lower():
        return "must be a well-formed email address"
    if t == "enum":
        return "invalid value"
    msg = str(err.get("msg", "invalid value"))
    return msg.removeprefix("Value error, ")


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError):
        return problem(request, exc.status, exc.message, code=exc.code, **exc.details)

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        log.warning("Data integrity violation: %s", getattr(exc, "orig", exc))
        return problem(request, 409, "The request conflicts with existing data", code="CONFLICT")

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors: dict[str, str] = {}
        body_level = False
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
            if not loc:
                body_level = True
                continue
            errors.setdefault(loc[-1] if err.get("loc", ())[0] in ("query", "path") else ".".join(loc), _message(err))
        if body_level and not errors:
            # missing or malformed JSON body: Spring answers a plain 400 for an unreadable request
            return problem(request, 400, "Failed to read request", code="BAD_REQUEST")
        return problem(request, 400, "Some fields are invalid", code="VALIDATION_FAILED", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "ERROR")
        detail = exc.detail if isinstance(exc.detail, str) else None
        return problem(request, exc.status_code, detail, code=code)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        log.exception("Unexpected error on %s %s", request.method, request.url.path)
        return problem(request, 500, "Something went wrong", code="INTERNAL_ERROR")
