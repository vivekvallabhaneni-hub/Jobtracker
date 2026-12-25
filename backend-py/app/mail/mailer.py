"""Sends a plain-text email. Implementations: SMTP (default) or a logging stub (MAIL_ENABLED=false).

Tests swap in their own with set_mailer() (see tests/mail_capture.py).
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Protocol

from app.config import Settings, get_settings

log = logging.getLogger(__name__)


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    """Real delivery through the configured SMTP server (MAIL_HOST, MAIL_PORT, MAIL_USERNAME, ...)."""

    TIMEOUT_SECONDS = 8

    def __init__(self, settings: Settings):
        self.s = settings

    def send(self, to: str, subject: str, body: str) -> None:
        s = self.s
        msg = EmailMessage()
        msg["From"] = s.mail_from
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid()
        msg.set_content(body, charset="utf-8")
        with smtplib.SMTP(s.mail_host, s.mail_port, timeout=self.TIMEOUT_SECONDS) as smtp:
            if s.mail_starttls:
                smtp.starttls()
            if s.mail_smtp_auth and s.mail_username:
                smtp.login(s.mail_username, s.mail_password)
            smtp.send_message(msg)


class LoggingMailer:
    """MAIL_ENABLED=false: nothing is sent, the email is only logged. For tests/local experiments, never for production."""

    def send(self, to: str, subject: str, body: str) -> None:
        log.info("[mail disabled] to=%s subject=%s\n%s", to, subject, body)


_mailer: Mailer | None = None


def get_mailer() -> Mailer:
    global _mailer
    if _mailer is None:
        s = get_settings()
        _mailer = SmtpMailer(s) if s.mail_enabled else LoggingMailer()
    return _mailer


def set_mailer(mailer: Mailer | None) -> None:
    """Tests: replace the mailer (None = back to the configured one)."""
    global _mailer
    _mailer = mailer
