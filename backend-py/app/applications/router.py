"""Endpoints under /api/v1/applications (port of ApplicationController.java)."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Query, Response
from sqlalchemy.exc import IntegrityError

from app.applications import service
from app.applications.schemas import (AddEventRequest, ApplicationDetail, ApplicationSummary, CreateApplicationRequest,
                                      EnrichResponse, LookupResponse, PageResponse, StatusChangeRequest, SummaryResponse,
                                      UpdateApplicationRequest)
from app.db import DB
from app.enrichment import service as enrichment
from app.enums import Platform, View, parse_enum
from app.errors import ApiError
from app.security.tokens import CurrentUserId

router = APIRouter(prefix="/api/v1/applications")


def _enum_param(enum_cls, raw: str | None, name: str):
    """Query params use any case for enums: ?view=interview and ?view=INTERVIEW both work."""
    try:
        return parse_enum(enum_cls, raw)
    except ValueError:
        raise ApiError(400, "BAD_REQUEST", f"Invalid value for parameter '{name}'")


@router.post("/{id}/enrich", response_model=EnrichResponse)
def enrich(id: uuid.UUID, user_id: CurrentUserId, db: DB):
    """"Try again": reads the company / role from the job link for an application that still needs them."""
    service.get(db, user_id, id)  # 404 unless it belongs to this user
    outcome = enrichment.enrich(id)  # its own transactions
    db.expire_all()  # see what enrichment wrote
    return EnrichResponse(application=service.get(db, user_id, id), outcome=outcome.value)


@router.get("", response_model=PageResponse[ApplicationSummary])
def list_applications(user_id: CurrentUserId, db: DB, view: str = "ALL", q: str | None = None, platform: str | None = None,
                      from_: date | None = Query(None, alias="from"), to: date | None = None, sort: str = "latest",
                      page: int = 0, size: int = 25):
    """Dashboard list. view = all|applied|assessment|interview|offer|rejected|archived; sort = latest|updated|company."""
    return service.list_applications(db, user_id, _enum_param(View, view, "view"), q,
                                     _enum_param(Platform, platform, "platform"), from_, to, sort, page, size)


@router.get("/summary", response_model=SummaryResponse)
def summary(user_id: CurrentUserId, db: DB):
    """Tab counts and headline stats for the dashboard."""
    return service.summary(db, user_id)


@router.get("/lookup", response_model=LookupResponse)
def lookup(user_id: CurrentUserId, db: DB, platform: str | None = None, externalJobId: str | None = None,  # noqa: N803
           jobUrl: str | None = None):  # noqa: N803
    """Used by the extension to warn about duplicates before saving."""
    return service.lookup(db, user_id, _enum_param(Platform, platform, "platform"), externalJobId, jobUrl)


@router.post("", response_model=ApplicationDetail)
def create(req: CreateApplicationRequest, user_id: CurrentUserId, db: DB, response: Response,
           allowDuplicate: bool = False):  # noqa: N803
    """Creates an application. 201 when created; 200 when an existing SAVED record was promoted to APPLIED;
    409 DUPLICATE_APPLICATION when it already exists (pass allowDuplicate=true for a genuine re-application)."""
    try:
        result = service.create(db, user_id, req, allowDuplicate)
    except IntegrityError:
        # Two saves of the same job arrived together (e.g. two tabs, or a retry): the unique index stopped the second.
        # Running it again finds the first and answers DUPLICATE_APPLICATION like any other repeat.
        db.rollback()
        result = service.create(db, user_id, req, allowDuplicate)
    response.status_code = 201 if result.created else 200
    return result.application


@router.get("/{id}", response_model=ApplicationDetail)
def get(id: uuid.UUID, user_id: CurrentUserId, db: DB):
    return service.get(db, user_id, id)


@router.patch("/{id}", response_model=ApplicationDetail)
def update(id: uuid.UUID, req: UpdateApplicationRequest, user_id: CurrentUserId, db: DB):
    return service.update(db, user_id, id, req)


@router.patch("/{id}/status", response_model=ApplicationDetail)
def change_status(id: uuid.UUID, req: StatusChangeRequest, user_id: CurrentUserId, db: DB):
    return service.change_status(db, user_id, id, req)


@router.post("/{id}/events", response_model=ApplicationDetail, status_code=201)
def add_event(id: uuid.UUID, req: AddEventRequest, user_id: CurrentUserId, db: DB):
    return service.add_event(db, user_id, id, req)


@router.post("/{id}/archive", response_model=ApplicationDetail)
def archive(id: uuid.UUID, user_id: CurrentUserId, db: DB):
    return service.set_archived(db, user_id, id, True)


@router.post("/{id}/unarchive", response_model=ApplicationDetail)
def unarchive(id: uuid.UUID, user_id: CurrentUserId, db: DB):
    return service.set_archived(db, user_id, id, False)


@router.delete("/{id}", status_code=204)
def delete(id: uuid.UUID, user_id: CurrentUserId, db: DB):
    service.delete(db, user_id, id)
    return Response(status_code=204)
