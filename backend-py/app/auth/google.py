"""Verifies Google ID tokens from "Sign in with Google" (Google Identity Services on the dashboard):
signature against Google's JWKS, issuer, audience = our client ID, and expiry.

Tests replace the verifier with set_verifier(fake) (anything with verify(id_token) -> GoogleUser).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
import jwt

from app.config import get_settings
from app.errors import ApiError

ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"


@dataclass(frozen=True)
class GoogleUser:
    sub: str
    email: str | None
    email_verified: bool
    name: str | None
    picture: str | None


class Verifier(Protocol):
    def verify(self, id_token: str) -> GoogleUser: ...


class _InvalidToken(Exception):
    pass


class GoogleTokenVerifier:
    KEYS_TTL_SECONDS = 3600          # Google rotates keys roughly daily; refetch hourly
    MIN_REFRESH_SECONDS = 30         # an unknown "kid" forces a refetch, but not more often than this

    def __init__(self, client_id: str | None = None, jwks_url: str = JWKS_URL):
        self._client_id = client_id
        self._jwks_url = jwks_url
        self._keys: dict[str, Any] = {}
        self._fetched_at = 0.0
        self._lock = threading.Lock()

    @property
    def client_id(self) -> str:
        return self._client_id if self._client_id is not None else get_settings().google_client_id

    def verify(self, id_token: str) -> GoogleUser:
        client_id = self.client_id
        if not client_id or not client_id.strip():
            raise ApiError(503, "GOOGLE_NOT_CONFIGURED", "Google sign-in is not configured on this server")
        try:
            claims = self._decode(id_token, client_id)
            sub = claims.get("sub")
            if not isinstance(sub, str):
                raise _InvalidToken("no subject")
            return GoogleUser(sub=sub, email=_str(claims.get("email")), email_verified=_true(claims.get("email_verified")),
                              name=_str(claims.get("name")), picture=_str(claims.get("picture")))
        except (_InvalidToken, jwt.PyJWTError, httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ApiError(401, "INVALID_GOOGLE_TOKEN", "Google sign-in could not be verified")

    def _decode(self, id_token: str, client_id: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")
        alg = header.get("alg")
        if alg != "RS256":
            raise _InvalidToken("unexpected algorithm")
        key = self._key(kid)
        # 60 s clock skew, like Spring's JwtTimestampValidator; issuer is checked below (two accepted spellings).
        claims = jwt.decode(id_token, key, algorithms=["RS256"], audience=client_id, leeway=60,
                            options={"require": ["exp"], "verify_iss": False})
        if str(claims.get("iss")) not in ISSUERS:
            raise _InvalidToken("bad issuer")
        return claims

    def _key(self, kid: str | None):
        with self._lock:
            now = time.time()
            stale = now - self._fetched_at > self.KEYS_TTL_SECONDS
            unknown = kid not in self._keys and now - self._fetched_at > self.MIN_REFRESH_SECONDS
            if stale or unknown:
                self._refresh()
            if kid in self._keys:
                return self._keys[kid]
            if kid is None and len(self._keys) == 1:
                return next(iter(self._keys.values()))
            raise _InvalidToken("unknown key")

    def _refresh(self) -> None:
        resp = httpx.get(self._jwks_url, timeout=5.0)
        resp.raise_for_status()
        keys: dict[str, Any] = {}
        for jwk in resp.json().get("keys", []):
            try:
                keys[jwk.get("kid")] = jwt.PyJWK(jwk).key
            except jwt.PyJWTError:
                continue
        self._keys = keys
        self._fetched_at = time.time()


def _str(v: Any) -> str | None:
    return None if v is None else str(v)


def _true(v: Any) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


_verifier: Verifier = GoogleTokenVerifier()


def get_verifier() -> Verifier:
    return _verifier


def set_verifier(verifier: Verifier | None) -> None:
    """Tests: swap in a fake (None = the real verifier again)."""
    global _verifier
    _verifier = verifier if verifier is not None else GoogleTokenVerifier()
