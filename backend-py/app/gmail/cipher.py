"""Encrypts Google tokens before they reach the database (AES-256-GCM, random 12-byte IV per value) and signs the
OAuth "state". Byte-for-byte compatible with the Java TokenCipher, so Gmail connections made there keep working.

Stored format: "v1:" + base64(iv || ciphertext || 16-byte tag).
Key = GMAIL_ENCRYPTION_KEY (base64, 32 bytes). Without it a key is derived from JWT_SECRET, which is fine for local
development only (the production guard refuses to start without a dedicated key once Gmail is configured).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

log = logging.getLogger("app.gmail.cipher")
PREFIX = "v1:"


class TokenCipher:
    def __init__(self, encryption_key: str | None = None, jwt_secret: str | None = None):
        s = get_settings()
        configured = s.gmail_encryption_key if encryption_key is None else encryption_key
        if configured and configured.strip():
            raw = base64.b64decode(configured.strip())
            if len(raw) != 32:
                raise RuntimeError("GMAIL_ENCRYPTION_KEY must be base64 of exactly 32 bytes")
        else:
            log.warning("GMAIL_ENCRYPTION_KEY is not set: deriving the token key from JWT_SECRET (development only)")
            secret = s.jwt_secret if jwt_secret is None else jwt_secret
            raw = hashlib.sha256(("gmail-token-key|" + secret).encode("utf-8")).digest()
        self._key = raw
        self._aes = AESGCM(raw)
        self._state_key = hashlib.sha256(("state|" + base64.b64encode(raw).decode("ascii")).encode("utf-8")).digest()

    def encrypt(self, plain: str | None) -> str | None:
        if plain is None:
            return None
        iv = os.urandom(12)
        return PREFIX + base64.b64encode(iv + self._aes.encrypt(iv, plain.encode("utf-8"), None)).decode("ascii")

    def decrypt(self, stored: str | None) -> str | None:
        if stored is None:
            return None
        if not stored.startswith(PREFIX):
            raise RuntimeError("Unknown token format")
        try:
            data = base64.b64decode(stored[len(PREFIX):])
            return self._aes.decrypt(data[:12], data[12:], None).decode("utf-8")
        except (InvalidTag, ValueError) as e:
            raise RuntimeError("Could not decrypt token (was the encryption key changed?)") from e

    def sign(self, value: str) -> str:
        """HMAC-SHA256 of value, with a key derived separately from the encryption key (signs the OAuth state)."""
        mac = hmac.new(self._state_key, value.encode("utf-8"), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")

    def verify_signature(self, value: str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(value).encode("utf-8"), signature.encode("utf-8"))


_cipher: TokenCipher | None = None


def get_cipher() -> TokenCipher:
    global _cipher
    if _cipher is None:
        _cipher = TokenCipher()
    return _cipher
