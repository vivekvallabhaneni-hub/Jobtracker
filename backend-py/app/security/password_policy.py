"""Server-side password rules (the UI only mirrors them): at least 10 characters, at most 72 bytes (bcrypt's limit),
not a well-known password, and not built from the user's own name or email.
"""
from __future__ import annotations

import re

from app.errors import ApiError

MIN_LENGTH = 10
MAX_BYTES = 72

COMMON = frozenset({
    "password", "passwrd", "passw", "passwort", "qwerty", "qwertyuiop", "qwertyui", "asdfghjkl", "zxcvbnm", "letmein", "welcome", "admin",
    "administrator", "iloveyou", "monkey", "dragon", "football", "baseball", "basketball", "abcdef", "abcdefgh", "abcdefghij",
    "trustno", "sunshine", "princess", "master", "shadow", "superman", "batman", "login", "whatever", "starwars", "hello",
    "helloworld", "freedom", "jobtracker", "changeme", "secret", "computer", "internet", "samsung", "google",
    "mustang", "michael", "jennifer", "charlie", "access", "flower", "loveme", "ninja", "cricket", "india",
    "iloveindia", "krishna", "ganesh", "sachin", "nxtwave", "naukri", "linkedin"})


def _java_length(s: str) -> int:
    """Length the way Java's String.length() counts it (UTF-16 code units), so limits match the old backend."""
    return len(s.encode("utf-16-le")) // 2


def validate(password: str | None, email: str | None, name: str | None) -> None:
    """Raises ApiError 400 WEAK_PASSWORD with a message the user can act on."""
    if password is None or _java_length(password) < MIN_LENGTH:
        raise _weak(f"Use at least {MIN_LENGTH} characters.")
    if len(password.encode("utf-8")) > MAX_BYTES:
        raise _weak("Use at most 72 bytes (about 72 characters).")
    if len(set(password)) < 4:
        raise _weak("That password is too repetitive.")

    lower = password.lower()
    letters = re.sub(r"[^a-z]", "", lower)
    if not letters:
        raise _weak("Include some letters, not only numbers and symbols.")
    if letters in COMMON or any(len(c) >= 5 and letters == c + c for c in COMMON):
        raise _weak("That password is too common. Try a longer phrase that is unique to you.")
    for personal in _personal_parts(email, name):
        if personal in lower:
            raise _weak("Don't build your password from your name or email.")


def _personal_parts(email: str | None, name: str | None) -> list[str]:
    parts: list[str] = []
    if email is not None:
        local = re.sub(r"[^a-z0-9]", "", email.lower().split("@")[0])
        if len(local) >= 4:
            parts.append(local)
    if name is not None:
        parts.extend(t for t in re.split(r"[^a-z0-9]+", name.lower()) if len(t) >= 4)
    return parts


def _weak(message: str) -> ApiError:
    return ApiError(400, "WEAK_PASSWORD", message)
