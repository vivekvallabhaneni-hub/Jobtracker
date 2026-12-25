"""The few Google calls the Gmail integration needs. GoogleGmailClient talks to Google over HTTPS (only the read-only
Gmail scope is ever requested); tests plug in a fake with set_client()."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
MAX_BODY = 20_000


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_at: datetime
    scope: str


@dataclass(frozen=True)
class GmailMessage:
    """One email as read from Gmail. body_text is used in memory for classification and never stored."""
    id: str
    thread_id: str
    sender: str  # the raw "From" header
    subject: str
    snippet: str
    received_at: datetime
    body_text: str


class AuthError(Exception):
    """The refresh token / access was revoked or expired: the user has to connect Gmail again."""


class GmailClient(Protocol):
    def configured(self) -> bool: ...
    def authorization_url(self, state: str) -> str: ...
    def exchange_code(self, code: str) -> TokenSet: ...
    def refresh(self, refresh_token: str) -> TokenSet: ...
    def profile_email(self, access_token: str) -> str: ...
    def search(self, access_token: str, query: str, max_results: int) -> list[str]: ...
    def fetch(self, access_token: str, message_id: str) -> GmailMessage: ...
    def revoke(self, token: str) -> None: ...


class GoogleGmailClient:
    def __init__(self) -> None:
        self._http = httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0))

    @staticmethod
    def _cfg():
        return get_settings()

    def configured(self) -> bool:
        s = self._cfg()
        return bool(s.gmail_client_id.strip()) and bool(s.gmail_client_secret.strip())

    def authorization_url(self, state: str) -> str:
        s = self._cfg()
        params = {
            "client_id": s.gmail_client_id,
            "redirect_uri": s.gmail_redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",  # a refresh token is needed to sync in the background
            "prompt": "consent",  # makes Google always return that refresh token
            "include_granted_scopes": "false",
            "state": state,
        }
        return str(httpx.URL("https://accounts.google.com/o/oauth2/v2/auth", params=params))

    def exchange_code(self, code: str) -> TokenSet:
        s = self._cfg()
        return self._tokens({"code": code, "client_id": s.gmail_client_id, "client_secret": s.gmail_client_secret,
                             "redirect_uri": s.gmail_redirect_uri, "grant_type": "authorization_code"}, None)

    def refresh(self, refresh_token: str) -> TokenSet:
        s = self._cfg()
        return self._tokens({"refresh_token": refresh_token, "client_id": s.gmail_client_id,
                             "client_secret": s.gmail_client_secret, "grant_type": "refresh_token"}, refresh_token)

    def _tokens(self, form: dict[str, str], existing_refresh: str | None) -> TokenSet:
        r = self._http.post("https://oauth2.googleapis.com/token", data=form)
        if r.status_code in (400, 401):
            raise AuthError("Google rejected the token request")
        r.raise_for_status()
        n = r.json()
        return TokenSet(n["access_token"], n.get("refresh_token") or existing_refresh,
                        datetime.now(timezone.utc) + timedelta(seconds=int(n.get("expires_in", 3600))), n.get("scope", ""))

    def _get(self, url: str, access_token: str, params: dict | None = None) -> dict:
        r = self._http.get(url, params=params, headers={"Authorization": f"Bearer {access_token}"})
        if r.status_code == 401:
            raise AuthError("Gmail access was rejected")
        r.raise_for_status()
        return r.json()

    def profile_email(self, access_token: str) -> str:
        return self._get("https://gmail.googleapis.com/gmail/v1/users/me/profile", access_token).get("emailAddress", "")

    def search(self, access_token: str, query: str, max_results: int) -> list[str]:
        ids: list[str] = []
        page: str | None = None
        while True:
            params = {"q": query, "maxResults": min(100, max_results - len(ids))}
            if page:
                params["pageToken"] = page
            n = self._get("https://gmail.googleapis.com/gmail/v1/users/me/messages", access_token, params)
            ids.extend(m["id"] for m in n.get("messages", []))
            page = n.get("nextPageToken")
            if not page or len(ids) >= max_results:
                return ids

    def fetch(self, access_token: str, message_id: str) -> GmailMessage:
        m = self._get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{message_id}", access_token, {"format": "full"})
        sender, subject = "", ""
        for h in m.get("payload", {}).get("headers", []):
            name = h.get("name", "").lower()
            if name == "from":
                sender = h.get("value", "")
            elif name == "subject":
                subject = h.get("value", "")
        plain: list[str] = []
        html: list[str] = []
        _collect(m.get("payload", {}), plain, html)
        body = "".join(plain) if plain else BeautifulSoup("".join(html), "html.parser").get_text(" ", strip=True)
        body = body[:MAX_BODY]
        internal = m.get("internalDate")
        received = datetime.fromtimestamp(int(internal) / 1000, timezone.utc) if internal else datetime.now(timezone.utc)
        return GmailMessage(message_id, m.get("threadId", ""), sender, subject, m.get("snippet", ""), received, body)

    def revoke(self, token: str) -> None:
        try:
            self._http.post("https://oauth2.googleapis.com/revoke", data={"token": token})
        except httpx.HTTPError:
            pass  # best effort: the local copy is deleted regardless


def _collect(part: dict, plain: list[str], html: list[str]) -> None:
    mime = part.get("mimeType", "")
    data = (part.get("body") or {}).get("data", "")
    if data:
        text = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
        if mime == "text/plain":
            plain.append(text + "\n")
        elif mime == "text/html":
            html.append(text + "\n")
    for child in part.get("parts", []) or []:
        _collect(child, plain, html)


_client: GmailClient | None = None


def get_client() -> GmailClient:
    global _client
    if _client is None:
        _client = GoogleGmailClient()
    return _client


def set_client(client: GmailClient | None) -> None:
    """Tests: plug in a fake (None = back to Google)."""
    global _client
    _client = client
