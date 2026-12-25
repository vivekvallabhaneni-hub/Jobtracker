"""Stands in for Google: a mailbox the test fills with messages, and a record of what the app asked for."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.gmail.client import AuthError, GmailMessage, TokenSet


class FakeGmail:
    def __init__(self) -> None:
        self.mailbox: dict[str, GmailMessage] = {}
        self.revoked: list[str] = []
        self.queries: list[str] = []
        self.reject_access = False
        self.mailbox_address = "me@gmail.test"

    def reset(self) -> None:
        self.__init__()

    def add(self, id: str, sender: str, subject: str, body: str, at: datetime) -> None:
        self.mailbox[id] = GmailMessage(id, "t-" + id, sender, subject, body[:100], at, body)

    def configured(self) -> bool:
        return True

    def authorization_url(self, state: str) -> str:
        return "https://accounts.example.test/auth?state=" + state

    def exchange_code(self, code: str) -> TokenSet:
        if code != "good-code":
            raise AuthError("bad code")
        return TokenSet("access-token-AAA", "refresh-token-SECRET", datetime.now(timezone.utc) + timedelta(hours=1), "gmail.readonly")

    def refresh(self, refresh_token: str) -> TokenSet:
        if self.reject_access:
            raise AuthError("revoked")
        return TokenSet("access-token-BBB", refresh_token, datetime.now(timezone.utc) + timedelta(hours=1), "gmail.readonly")

    def profile_email(self, access_token: str) -> str:
        return self.mailbox_address

    def search(self, access_token: str, query: str, max_results: int) -> list[str]:
        if self.reject_access:
            raise AuthError("revoked")
        self.queries.append(query)
        return [m.id for m in sorted(self.mailbox.values(), key=lambda m: m.received_at, reverse=True)][:max_results]

    def fetch(self, access_token: str, message_id: str) -> GmailMessage:
        return self.mailbox[message_id]

    def revoke(self, token: str) -> None:
        self.revoked.append(token)
