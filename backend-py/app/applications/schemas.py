"""Request/response bodies for /api/v1/applications (port of ApplicationDtos.java).

Field names go out in camelCase (ApiModel), times as ISO-8601 UTC with "Z" (UtcDateTime), nulls are included,
exactly like the Java records serialised by Jackson.
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import Field, PlainSerializer, field_validator

from app.enums import ApplicationStatus, CaptureSource, EventSource, EventType, JobType, Platform
from app.jsonutil import ApiModel, UtcDateTime

T = TypeVar("T")

# Jackson writes BigDecimal as a JSON number (pydantic would send a string).
JsonDecimal = Annotated[Decimal, PlainSerializer(lambda d: None if d is None else float(d), return_type=float | None,
                                                 when_used="json")]


def _not_null(v):
    if v is None:
        raise ValueError("must not be null")
    return v


class CreateApplicationRequest(ApiModel):
    """companyName / jobTitle may be blank when a jobUrl is given: the server reads them from the link later."""
    company_name: str | None = Field(None, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    platform: Platform | None = Field(None, validate_default=True)  # @NotNull
    job_url: str | None = Field(None, max_length=2048)
    location: str | None = Field(None, max_length=255)
    job_type: JobType | None = None
    job_description: str | None = Field(None, max_length=50_000)
    external_job_id: str | None = Field(None, max_length=255)
    application_date: UtcDateTime | None = None
    status: ApplicationStatus | None = None
    capture_source: CaptureSource | None = None
    notes: str | None = Field(None, max_length=10_000)
    # Optional; derived from jobUrl when absent.
    source_site: str | None = Field(None, max_length=255)

    _platform_required = field_validator("platform")(_not_null)


class UpdateApplicationRequest(ApiModel):
    """Partial update: null fields are left unchanged."""
    company_name: str | None = Field(None, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    platform: Platform | None = None
    job_url: str | None = Field(None, max_length=2048)
    location: str | None = Field(None, max_length=255)
    job_type: JobType | None = None
    job_description: str | None = Field(None, max_length=50_000)
    external_job_id: str | None = Field(None, max_length=255)
    application_date: UtcDateTime | None = None
    notes: str | None = Field(None, max_length=10_000)


class StatusChangeRequest(ApiModel):
    status: ApplicationStatus | None = Field(None, validate_default=True)  # @NotNull
    note: str | None = Field(None, max_length=1000)

    _status_required = field_validator("status")(_not_null)


class AddEventRequest(ApiModel):
    description: str | None = Field(None, max_length=1000, validate_default=True)  # @NotBlank
    event_date: UtcDateTime | None = None

    @field_validator("description")
    @classmethod
    def _not_blank(cls, v):
        if v is None or not v.strip():
            raise ValueError("must not be blank")
        return v


class LatestEvent(ApiModel):
    description: str | None
    date: UtcDateTime | None


class ApplicationSummary(ApiModel):
    id: uuid.UUID
    company_name: str
    job_title: str
    platform: Platform
    source_site: str | None
    location: str | None
    job_type: JobType | None
    status: ApplicationStatus
    application_date: UtcDateTime | None
    updated_at: UtcDateTime | None
    capture_source: CaptureSource
    archived: bool
    job_url: str | None
    latest_event: LatestEvent | None
    needs_details: bool


class EventDto(ApiModel):
    id: uuid.UUID
    type: EventType
    source: EventSource
    description: str | None
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus | None
    event_date: UtcDateTime | None
    confidence: JsonDecimal | None
    created_at: UtcDateTime | None


class ApplicationDetail(ApiModel):
    id: uuid.UUID
    company_name: str
    job_title: str
    platform: Platform
    source_site: str | None
    job_url: str | None
    location: str | None
    job_type: JobType | None
    job_description: str | None
    external_job_id: str | None
    application_date: UtcDateTime | None
    status: ApplicationStatus
    capture_source: CaptureSource
    notes: str | None
    archived: bool
    created_at: UtcDateTime | None
    updated_at: UtcDateTime | None
    needs_company: bool
    needs_title: bool
    events: list[EventDto]


class EnrichResponse(ApiModel):
    """Result of "read the details from the job link". outcome: UPDATED, NOTHING_FOUND, LOGIN_REQUIRED, BLOCKED, FETCH_FAILED, ..."""
    application: ApplicationDetail
    outcome: str


class PageResponse(ApiModel, Generic[T]):
    items: list[T]
    page: int
    size: int
    total_items: int
    total_pages: int


class LookupResponse(ApiModel):
    match: ApplicationSummary | None
    matched_by: str | None


class Stats(ApiModel):
    total: int
    applied_this_month: int
    interview_rate_percent: int
    reached_interview: int
    awaiting_response: int
    needs_details: int


class SummaryResponse(ApiModel):
    # keys are sent as-is: "all", "applied", ... / "LINKEDIN", ...
    views: dict[str, int]
    stats: Stats
    by_platform: dict[str, int]
