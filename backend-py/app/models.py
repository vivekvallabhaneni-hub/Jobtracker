"""ORM mapping of the tables created by the SQL migrations (migrations/ owns the schema; this module never creates it)."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, utcnow
from app.enums import ApplicationStatus, CaptureSource, EventSource, EventType, JobType, Platform


def _enum(cls, length: int = 32):
    """Stored as the enum's name in a VARCHAR column (the database has its own CHECK constraints)."""
    return SAEnum(cls, native_enum=False, create_constraint=False, length=length, validate_strings=True,
                  values_callable=lambda e: [m.value for m in e])


def _ts(nullable: bool = True, **kw):
    return mapped_column(DateTime(timezone=True), nullable=nullable, **kw)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    # Spring's delegating format: "{bcrypt}$2a$10$...". NULL for Google-only accounts.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    profile_image: Mapped[str | None] = mapped_column(Text)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    google_sub: Mapped[str | None] = mapped_column(String(255))
    # A JWT is only valid while its "ver" claim equals this; bumping it signs out every device.
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = _ts(False, default=utcnow)
    updated_at: Mapped[datetime] = _ts(False, default=utcnow, onupdate=utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 hex; the raw token is never stored
    expires_at: Mapped[datetime] = _ts(False)
    used_at: Mapped[datetime | None] = _ts()
    created_at: Mapped[datetime] = _ts(False, default=utcnow)


class EmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = _ts(False)
    used_at: Mapped[datetime | None] = _ts()
    created_at: Mapped[datetime] = _ts(False, default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _ts(False, default=utcnow)


class Company(Base):
    """Shared across users: "Zoho Corporation Pvt. Ltd." and "Zoho" are one row (same normalized_name)."""
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    website: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _ts(False, default=utcnow)


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Owner. Every query filters on this column (strict per-user isolation).
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id"), nullable=False)
    company: Mapped[Company] = relationship(lazy="joined")
    job_title: Mapped[str] = mapped_column(String(255), nullable=False)
    job_url: Mapped[str | None] = mapped_column(Text)
    platform: Mapped[Platform] = mapped_column(_enum(Platform), nullable=False)
    # Website the application was made on, e.g. "careers.acme.com" (no "www.").
    source_site: Mapped[str | None] = mapped_column(String(255))
    location: Mapped[str | None] = mapped_column(String(255))
    job_type: Mapped[JobType | None] = mapped_column(_enum(JobType))
    job_description: Mapped[str | None] = mapped_column(Text)
    external_job_id: Mapped[str | None] = mapped_column(String(255))
    application_date: Mapped[datetime] = _ts(False)
    current_status: Mapped[ApplicationStatus] = mapped_column(_enum(ApplicationStatus), nullable=False)
    capture_source: Mapped[CaptureSource] = mapped_column(_enum(CaptureSource), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = _ts()
    # True while the company / role are placeholders (saved from a job link only). Cleared by enrichment or the user.
    needs_company: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    needs_title: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enrichment_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enrichment_attempted_at: Mapped[datetime | None] = _ts()
    created_at: Mapped[datetime] = _ts(False, default=utcnow)
    updated_at: Mapped[datetime] = _ts(False, default=utcnow, onupdate=utcnow)

    @property
    def needs_details(self) -> bool:
        return self.needs_company or self.needs_title


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[EventType] = mapped_column(_enum(EventType, 48), nullable=False)
    event_source: Mapped[EventSource] = mapped_column(_enum(EventSource), nullable=False)
    event_description: Mapped[str | None] = mapped_column(Text)
    from_status: Mapped[ApplicationStatus | None] = mapped_column(_enum(ApplicationStatus))
    to_status: Mapped[ApplicationStatus | None] = mapped_column(_enum(ApplicationStatus))
    event_date: Mapped[datetime] = _ts(False, default=utcnow)
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    created_at: Mapped[datetime] = _ts(False, default=utcnow)

    @staticmethod
    def of(application_id: uuid.UUID, type_: EventType, source: EventSource, description: str | None) -> "ApplicationEvent":
        return ApplicationEvent(application_id=application_id, event_type=type_, event_source=source,
                                event_description=description, event_date=utcnow())


class ConnectedAccount(Base):
    __tablename__ = "connected_accounts"

    GMAIL = "GMAIL"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_email: Mapped[str | None] = mapped_column(String(320))
    access_token_encrypted: Mapped[str | None] = mapped_column(Text)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text)
    token_expiry: Mapped[datetime | None] = _ts()
    scopes: Mapped[str | None] = mapped_column(Text)
    connection_status: Mapped[str] = mapped_column(String(32), nullable=False, default=ACTIVE)
    last_synced_at: Mapped[datetime | None] = _ts()
    sync_cursor: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _ts(False, default=utcnow)
    updated_at: Mapped[datetime] = _ts(False, default=utcnow, onupdate=utcnow)


class EmailMessage(Base):
    """Metadata only (sender, subject, a short snippet): full bodies are read in memory and discarded."""
    __tablename__ = "email_messages"

    MATCHED = "MATCHED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    IGNORED = "IGNORED"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    connected_account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("connected_accounts.id", ondelete="CASCADE"))
    provider_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_thread_id: Mapped[str | None] = mapped_column(String(255))
    sender: Mapped[str | None] = mapped_column(String(320))
    sender_name: Mapped[str | None] = mapped_column(String(255))
    sender_domain: Mapped[str | None] = mapped_column(String(255))
    subject: Mapped[str | None] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime | None] = _ts()
    classification: Mapped[str | None] = mapped_column(String(48))
    classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    suggested_status: Mapped[ApplicationStatus | None] = mapped_column(_enum(ApplicationStatus))
    reason: Mapped[str | None] = mapped_column(Text)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    reviewed_at: Mapped[datetime | None] = _ts()
    created_at: Mapped[datetime] = _ts(False, default=utcnow)


class ApplicationEmailMapping(Base):
    __tablename__ = "application_email_mappings"

    AUTO = "AUTO"
    PENDING_USER = "PENDING_USER"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    email_message_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("email_messages.id", ondelete="CASCADE"), nullable=False)
    matching_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    confirmation_status: Mapped[str] = mapped_column(String(32), nullable=False, default=AUTO)
    created_at: Mapped[datetime] = _ts(False, default=utcnow)
