"""JSON conventions shared by every response model, matching what the Java backend (Jackson) sent:

- camelCase field names (snake_case in Python): inherit from ApiModel.
- times as ISO-8601 UTC with a trailing "Z" (e.g. "2026-12-25T04:45:12.656Z"): annotate fields as UtcDateTime.
- enums as their names, UUIDs as strings, absent values as null.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel


def iso_z(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    s = dt.astimezone(timezone.utc).isoformat()
    s = s.replace("+00:00", "Z")
    # Jackson trims trailing zeros of the fraction: .656000 -> .656, .000000 -> (none)
    if "." in s:
        main, frac = s[:-1].split(".")
        frac = frac.rstrip("0")
        s = f"{main}.{frac}Z" if frac else f"{main}Z"
    return s


UtcDateTime = Annotated[datetime, PlainSerializer(iso_z, return_type=str, when_used="json")]


class ApiModel(BaseModel):
    """Base for request and response bodies: camelCase in JSON, snake_case in Python."""
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True,
                              serialize_by_alias=True)
