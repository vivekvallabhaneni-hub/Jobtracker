"""Wording of the account emails. Links always point at the dashboard (FRONTEND_URL)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import get_settings


@dataclass(frozen=True)
class Message:
    subject: str
    body: str


def _base() -> str:
    return re.sub(r"/+$", "", get_settings().frontend_url)


def _greeting(name: str | None) -> str:
    return ("Hi," if name is None or name.strip() == "" else f"Hi {name.strip()},") + "\n\n"


def verify_email(name: str | None, token: str) -> Message:
    return Message("Confirm your email for Job Tracker",
                   _greeting(name) + "Confirm your email address to finish creating your Job Tracker account:\n\n"
                   + _base() + "/verify-email?token=" + token + "\n\n"
                   + "This link works once and expires in 24 hours. If you didn't create an account, you can ignore this email.\n")


def already_registered(name: str | None) -> Message:
    base = _base()
    return Message("You already have a Job Tracker account",
                   _greeting(name) + "Someone (hopefully you) tried to sign up with this email address, but an account already exists.\n\n"
                   + "Sign in: " + base + "/login\n"
                   + "Forgot your password? " + base + "/forgot-password\n\n"
                   + "If this wasn't you, nothing has changed and you can ignore this email.\n")


def password_reset(name: str | None, token: str) -> Message:
    return Message("Reset your Job Tracker password",
                   _greeting(name) + "Use this link to choose a new password:\n\n"
                   + _base() + "/reset-password?token=" + token + "\n\n"
                   + "It works once and expires in 30 minutes. If you didn't ask for this, ignore this email: your password is unchanged.\n")


def password_changed(name: str | None) -> Message:
    return Message("Your Job Tracker password was changed",
                   _greeting(name) + "The password for your Job Tracker account was just changed, and you were signed out of all other devices.\n\n"
                   + "If this was you, no action is needed. If it wasn't, reset your password right away: " + _base() + "/forgot-password\n")
