"""Request/response bodies for /api/v1/auth. Password strength itself is enforced by app.security.password_policy.

Field checks mirror the Java Bean Validation annotations (@NotBlank, @Email, @Size) and report the same messages.
"""
from __future__ import annotations

import re
from typing import Annotated, Optional

from pydantic import AfterValidator, BeforeValidator, Field

from app.jsonutil import ApiModel, UtcDateTime
from app.users.schemas import NotBlank, RequestModel, UserDto, _not_blank

# Hibernate Validator's @Email: a dot-atom local part and a domain of dot-separated labels (or an [IP literal]).
_ATOM = r"[a-z0-9!#$%&'*+/=?^_`{|}~\u0080-\uffff-]+"
_LABEL = r"[a-z0-9\u0080-\uffff](?:[a-z0-9\u0080-\uffff-]{0,61}[a-z0-9\u0080-\uffff])?"
_EMAIL = re.compile(rf"^{_ATOM}(?:\.{_ATOM})*@(?:{_LABEL}(?:\.{_LABEL})*|\[[0-9a-f:.]+\])$", re.IGNORECASE)


def _email(v: Optional[str]) -> Optional[str]:
    if v is not None and v != "" and (len(v) > 320 or not _EMAIL.match(v)):
        raise ValueError("must be a well-formed email address")
    return v


NotBlankEmail = Annotated[Optional[str], BeforeValidator(_not_blank), AfterValidator(_email)]


def _required(max_length: int | None = None):
    """A field that may be missing in the JSON but then fails @NotBlank (RequestModel validates it as null)."""
    return Field(None, max_length=max_length)


class SignupRequest(RequestModel):
    name: NotBlank = _required(255)
    email: NotBlankEmail = _required(320)
    password: NotBlank = _required(200)


class LoginRequest(RequestModel):
    email: NotBlankEmail = _required()
    password: NotBlank = _required(200)


class GoogleLoginRequest(RequestModel):
    id_token: NotBlank = _required()


class ForgotPasswordRequest(RequestModel):
    email: NotBlankEmail = _required()


class ResetPasswordRequest(RequestModel):
    token: NotBlank = _required()
    password: NotBlank = _required(200)


class VerifyEmailRequest(RequestModel):
    token: NotBlank = _required()


class ResendVerificationRequest(RequestModel):
    email: NotBlankEmail = _required()


class MessageResponse(ApiModel):
    """Signup never says whether the email was new, so the response is always the same."""
    status: str


class AuthResponse(ApiModel):
    token: str
    expires_at: UtcDateTime
    user: UserDto

