"""Bodies for /api/v1/me (and the user object inside every sign-in response)."""
from __future__ import annotations

import uuid
from typing import Annotated, Any, Optional

from pydantic import BeforeValidator, Field, model_validator

from app.jsonutil import ApiModel, UtcDateTime
from app.models import User


def _not_blank(v):
    """Bean Validation's @NotBlank: null, "" and whitespace-only are all refused with the same message."""
    if v is None or (isinstance(v, str) and v.strip() == ""):
        raise ValueError("must not be blank")
    return v


NotBlank = Annotated[Optional[str], BeforeValidator(_not_blank)]


class RequestModel(ApiModel):
    """Request body whose missing fields are validated as null, so @NotBlank fields report "must not be blank"
    under their JSON name (pydantic would otherwise report a default-value error under the Python name)."""

    @model_validator(mode="before")
    @classmethod
    def _missing_as_null(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            for name, f in cls.model_fields.items():
                alias = f.alias or name
                if alias not in data and name not in data:
                    data[alias] = None
        return data


class UserDto(ApiModel):
    id: uuid.UUID
    name: Optional[str]
    email: str
    profile_image: Optional[str]
    has_password: bool
    google_linked: bool
    email_verified: bool
    created_at: UtcDateTime

    @staticmethod
    def of(u: User) -> "UserDto":
        return UserDto(id=u.id, name=u.name, email=u.email, profile_image=u.profile_image,
                       has_password=u.password_hash is not None, google_linked=u.google_sub is not None,
                       email_verified=bool(u.email_verified), created_at=u.created_at)


class UpdateProfileRequest(RequestModel):
    name: Optional[str] = Field(None, max_length=255)
    profile_image: Optional[str] = Field(None, max_length=2048)


class ChangePasswordRequest(RequestModel):
    current_password: Optional[str] = Field(None, max_length=200)
    new_password: NotBlank = Field(None, max_length=200)


class SecurityEvent(ApiModel):
    id: uuid.UUID
    type: str
    ip: Optional[str]
    device: Optional[str]
    at: UtcDateTime


class ExportResponse(ApiModel):
    exported_at: UtcDateTime
    user: UserDto
    applications: list[Any]
