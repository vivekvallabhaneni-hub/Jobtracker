"""Applications: list / summary / lookup / create / edit / status / timeline (port of ApplicationService.java).

Every query filters on user_id (strict per-user isolation). Creating applications from Gmail lives in app/gmail.
"""
from __future__ import annotations

import ipaddress
import math
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app import companies
from app.applications.schemas import (AddEventRequest, ApplicationDetail, ApplicationSummary, CreateApplicationRequest,
                                      EventDto, LatestEvent, LookupResponse, PageResponse, Stats, StatusChangeRequest,
                                      SummaryResponse, UpdateApplicationRequest)
from app.db import utcnow
from app.enrichment import trigger
from app.enums import ApplicationStatus, CaptureSource, EventSource, EventType, Platform, View
from app.errors import ApiError
from app.models import Application, ApplicationEvent, Company

# Shown until the real values are read from the job link or entered by the user.
UNKNOWN_TITLE = "Role not detected"
UNKNOWN_COMPANY = "Unknown company"

TRACKING_PARAMS = {"trk", "trackingid", "refid", "fbclid", "gclid", "ref", "src"}
INTERVIEW_OR_LATER = (ApplicationStatus.INTERVIEW, ApplicationStatus.OFFER)


# ---------------------------------------------------------------- queries

def list_applications(db: Session, user_id: uuid.UUID, view: View | None, q: str | None, platform: Platform | None,
                      from_: date | None, to: date | None, sort: str | None, page: int, size: int
                      ) -> PageResponse[ApplicationSummary]:
    conds = [Application.user_id == user_id]
    v = view or View.ALL
    if v == View.ARCHIVED:
        conds.append(Application.archived_at.is_not(None))
    else:
        conds.append(Application.archived_at.is_(None))
        if v != View.ALL:
            conds.append(Application.current_status == ApplicationStatus(v.value))
    if q is not None and q.strip():
        like = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conds.append(or_(func.lower(Application.job_title).like(like, escape="\\"),
                         func.lower(Company.name).like(like, escape="\\")))
    if platform is not None:
        conds.append(Application.platform == platform)
    if from_ is not None:
        conds.append(Application.application_date >= _start_of_day(from_))
    if to is not None:
        conds.append(Application.application_date < _start_of_day(to + timedelta(days=1)))
    where = and_(*conds)

    s = sort or "latest"
    if s == "updated":
        order = [Application.updated_at.desc()]
    elif s == "company":
        order = [Company.name.asc(), Application.application_date.desc()]
    else:
        order = [Application.application_date.desc(), Application.created_at.desc()]

    safe_size = min(max(size, 1), 100)
    safe_page = max(page, 0)
    total = db.scalar(select(func.count()).select_from(Application)
                      .join(Company, Company.id == Application.company_id).where(where)) or 0
    rows = db.scalars(select(Application).join(Company, Company.id == Application.company_id).where(where)
                      .order_by(*order).offset(safe_page * safe_size).limit(safe_size)).unique().all()

    latest = _latest_events(db, [a.id for a in rows])
    items = [to_summary(a, latest.get(a.id)) for a in rows]
    return PageResponse[ApplicationSummary](items=items, page=safe_page, size=safe_size, total_items=total,
                                            total_pages=math.ceil(total / safe_size))


def summary(db: Session, user_id: uuid.UUID) -> SummaryResponse:
    active: dict[ApplicationStatus, int] = {
        status: n for status, n in db.execute(
            select(Application.current_status, func.count()).where(Application.user_id == user_id,
                                                                   Application.archived_at.is_(None))
            .group_by(Application.current_status))}

    views: dict[str, int] = {"all": sum(active.values())}
    for v in (View.APPLIED, View.ASSESSMENT, View.INTERVIEW, View.OFFER, View.REJECTED):
        views[v.value.lower()] = active.get(ApplicationStatus(v.value), 0)
    views["archived"] = _count(db, Application.user_id == user_id, Application.archived_at.is_not(None))

    total = _count(db, Application.user_id == user_id)
    submitted = total - _count(db, Application.user_id == user_id, Application.current_status == ApplicationStatus.SAVED)
    # Applications that reached interview / offer at any point (now or in their history).
    reached = _count(db, Application.user_id == user_id, or_(
        Application.current_status.in_(INTERVIEW_OR_LATER),
        exists().where(ApplicationEvent.application_id == Application.id,
                       ApplicationEvent.to_status.in_(INTERVIEW_OR_LATER))))
    now = utcnow()
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    stats = Stats(
        total=total,
        applied_this_month=_count(db, Application.user_id == user_id, Application.application_date >= month_start),
        interview_rate_percent=0 if submitted == 0 else math.floor(reached * 100.0 / submitted + 0.5),  # Math.round
        reached_interview=reached,
        awaiting_response=active.get(ApplicationStatus.APPLIED, 0) + active.get(ApplicationStatus.NO_RESPONSE, 0),
        needs_details=_count(db, Application.user_id == user_id, Application.archived_at.is_(None),
                             or_(Application.needs_company.is_(True), Application.needs_title.is_(True))))

    by_platform = {p.value: n for p, n in db.execute(
        select(Application.platform, func.count()).where(Application.user_id == user_id).group_by(Application.platform))}
    return SummaryResponse(views=views, stats=stats, by_platform=by_platform)


def get(db: Session, user_id: uuid.UUID, id: uuid.UUID) -> ApplicationDetail:
    return to_detail(db, load(db, user_id, id))


def lookup(db: Session, user_id: uuid.UUID, platform: Platform | None, external_job_id: str | None,
           job_url: str | None) -> LookupResponse:
    """Duplicate check used by the extension before it saves. External job ID wins over URL."""
    by_id = (_find_by_external_id(db, user_id, platform, external_job_id.strip())
             if platform is not None and external_job_id is not None and external_job_id.strip() else None)
    if by_id is not None:
        return LookupResponse(match=summary_of(db, by_id), matched_by="EXTERNAL_JOB_ID")
    url = normalize_url_or_null(job_url)
    by_url = None if url is None else _find_by_url(db, user_id, url)
    if by_url is not None:
        return LookupResponse(match=summary_of(db, by_url), matched_by="JOB_URL")
    return LookupResponse(match=None, matched_by=None)


def export_all(db: Session, user_id: uuid.UUID) -> list[ApplicationDetail]:
    rows = db.scalars(select(Application).where(Application.user_id == user_id)
                      .order_by(Application.application_date.desc())).unique().all()
    return [to_detail(db, a) for a in rows]


# ---------------------------------------------------------------- commands

@dataclass(frozen=True)
class CreateResult:
    application: ApplicationDetail
    created: bool


def create(db: Session, user_id: uuid.UUID, req: CreateApplicationRequest, allow_duplicate: bool) -> CreateResult:
    status = req.status or ApplicationStatus.APPLIED
    source = req.capture_source or CaptureSource.MANUAL
    external_id = blank_to_null(req.external_job_id)
    url = normalize_url(req.job_url)
    applied_at = req.application_date or utcnow()
    if applied_at.tzinfo is None:
        applied_at = applied_at.replace(tzinfo=timezone.utc)

    # The job link is the anchor: without a company/role we still save it, and read them from the link afterwards.
    missing_company = blank_to_null(req.company_name) is None
    missing_title = blank_to_null(req.job_title) is None
    if (missing_company or missing_title) and url is None:
        raise ApiError.bad_request("DETAILS_REQUIRED", "Company and job title are required unless a job link is provided")

    by_external_id = None if external_id is None else _find_by_external_id(db, user_id, req.platform, external_id)
    existing = by_external_id if by_external_id is not None else (None if url is None else _find_by_url(db, user_id, url))

    if existing is not None:
        old = existing
        # The user saved the job earlier and has now submitted it: promote the saved record.
        if old.current_status == ApplicationStatus.SAVED and status == ApplicationStatus.APPLIED:
            old.current_status = ApplicationStatus.APPLIED
            old.application_date = applied_at
            old.capture_source = source
            e = ApplicationEvent.of(old.id, EventType.APPLIED, event_source_for(source),
                                    describe_capture(source, req.platform, old.source_site, ApplicationStatus.APPLIED))
            e.from_status = ApplicationStatus.SAVED
            e.to_status = ApplicationStatus.APPLIED
            e.event_date = applied_at
            db.add(e)
            db.flush()
            return CreateResult(to_detail(db, old), False)
        if not allow_duplicate:
            raise ApiError.conflict("DUPLICATE_APPLICATION", "You already have this application", {
                "existingApplicationId": str(old.id),
                "matchedBy": "EXTERNAL_JOB_ID" if by_external_id is not None else "JOB_URL",
                "existing": summary_of(db, old).model_dump(mode="json")})
        # Explicit re-application: the job ID is unique per user, so the new record doesn't carry it.
        if by_external_id is not None:
            external_id = None

    a = Application(user_id=user_id)
    a.source_site = site_of(req.source_site, url)
    a.company = companies.find_or_create(
        db, (companies.guess_from_host(a.source_site) or UNKNOWN_COMPANY) if missing_company else req.company_name)
    a.needs_company = missing_company
    a.job_title = UNKNOWN_TITLE if missing_title else req.job_title.strip()
    a.needs_title = missing_title
    a.platform = req.platform
    a.job_url = url
    a.location = blank_to_null(req.location)
    a.job_type = req.job_type
    a.job_description = blank_to_null(req.job_description)
    a.external_job_id = external_id
    a.application_date = applied_at
    a.current_status = status
    a.capture_source = source
    a.notes = blank_to_null(req.notes)
    a.enrichment_attempts = 0
    db.add(a)
    db.flush()

    saved_only = status == ApplicationStatus.SAVED
    first = ApplicationEvent.of(a.id, EventType.SAVED if saved_only else EventType.APPLIED, event_source_for(source),
                                describe_capture(source, req.platform, a.source_site, status))
    first.to_status = ApplicationStatus.SAVED if saved_only else ApplicationStatus.APPLIED
    first.event_date = applied_at
    db.add(first)
    if not saved_only and status != ApplicationStatus.APPLIED:
        change = ApplicationEvent.of(a.id, EventType.STATUS_CHANGED, EventSource.USER, "Status set when adding the application")
        change.from_status = ApplicationStatus.APPLIED
        change.to_status = status
        db.add(change)
    db.flush()
    if a.needs_details:
        trigger.after_commit(db, a.id)  # handled after commit
    return CreateResult(to_detail(db, a), True)


def update(db: Session, user_id: uuid.UUID, id: uuid.UUID, req: UpdateApplicationRequest) -> ApplicationDetail:
    a = load(db, user_id, id)
    if req.company_name is not None:
        a.company = companies.find_or_create(db, req.company_name)
        a.needs_company = False  # the user confirmed it
    if req.job_title is not None:
        if not req.job_title.strip():
            raise ApiError.bad_request("VALIDATION_FAILED", "Job title can't be empty")
        a.job_title = req.job_title.strip()
        a.needs_title = False
    if req.platform is not None:
        a.platform = req.platform
    if req.job_url is not None:
        a.job_url = normalize_url(req.job_url)
        a.source_site = site_of(None, a.job_url)
    if req.location is not None:
        a.location = blank_to_null(req.location)
    if req.job_type is not None:
        a.job_type = req.job_type
    if req.job_description is not None:
        a.job_description = blank_to_null(req.job_description)
    if req.external_job_id is not None:
        a.external_job_id = blank_to_null(req.external_job_id)
    if req.application_date is not None:
        d = req.application_date
        a.application_date = d if d.tzinfo is not None else d.replace(tzinfo=timezone.utc)
    if req.notes is not None:
        a.notes = blank_to_null(req.notes)
    db.flush()
    return to_detail(db, a)


def change_status(db: Session, user_id: uuid.UUID, id: uuid.UUID, req: StatusChangeRequest) -> ApplicationDetail:
    a = load(db, user_id, id)
    from_status = a.current_status
    if from_status != req.status:
        a.current_status = req.status
        note = blank_to_null(req.note)
        e = ApplicationEvent.of(a.id, EventType.STATUS_CHANGED, EventSource.USER, note if note is not None else "Status changed")
        e.from_status = from_status
        e.to_status = req.status
        db.add(e)
        db.flush()
    return to_detail(db, a)


def add_event(db: Session, user_id: uuid.UUID, id: uuid.UUID, req: AddEventRequest) -> ApplicationDetail:
    a = load(db, user_id, id)
    e = ApplicationEvent.of(a.id, EventType.NOTE, EventSource.USER, req.description.strip())
    if req.event_date is not None:
        d = req.event_date
        e.event_date = d if d.tzinfo is not None else d.replace(tzinfo=timezone.utc)
    db.add(e)
    a.updated_at = utcnow()
    db.flush()
    return to_detail(db, a)


def set_archived(db: Session, user_id: uuid.UUID, id: uuid.UUID, archived: bool) -> ApplicationDetail:
    a = load(db, user_id, id)
    if (a.archived_at is not None) != archived:
        a.archived_at = utcnow() if archived else None
        db.add(ApplicationEvent.of(a.id, EventType.ARCHIVED if archived else EventType.UNARCHIVED, EventSource.USER,
                                   "Archived" if archived else "Restored from archive"))
        db.flush()
    return to_detail(db, a)


def delete(db: Session, user_id: uuid.UUID, id: uuid.UUID) -> None:
    db.delete(load(db, user_id, id))  # events cascade in the database
    db.flush()


# ---------------------------------------------------------------- mapping & helpers

def load(db: Session, user_id: uuid.UUID, id: uuid.UUID) -> Application:
    a = db.scalar(select(Application).where(Application.id == id, Application.user_id == user_id))
    if a is None:
        raise ApiError.not_found("Application")
    return a


def _count(db: Session, *conds) -> int:
    return db.scalar(select(func.count()).select_from(Application).where(*conds)) or 0


def _find_by_external_id(db: Session, user_id: uuid.UUID, platform: Platform | None, external_id: str) -> Application | None:
    return db.scalars(select(Application).where(Application.user_id == user_id, Application.platform == platform,
                                                Application.external_job_id == external_id).limit(1)).first()


def _find_by_url(db: Session, user_id: uuid.UUID, url: str) -> Application | None:
    return db.scalars(select(Application).where(Application.user_id == user_id, Application.job_url == url)
                      .order_by(Application.created_at.desc()).limit(1)).first()


def _latest_events(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, LatestEvent]:
    if not ids:
        return {}
    out: dict[uuid.UUID, LatestEvent] = {}
    for e in db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id.in_(ids))
                        .order_by(ApplicationEvent.event_date.desc(), ApplicationEvent.created_at.desc())):
        out.setdefault(e.application_id, LatestEvent(description=e.event_description, date=e.event_date))
    return out


def summary_of(db: Session, a: Application) -> ApplicationSummary:
    return to_summary(a, _latest_events(db, [a.id]).get(a.id))


def to_summary(a: Application, latest: LatestEvent | None) -> ApplicationSummary:
    return ApplicationSummary(
        id=a.id, company_name=a.company.name, job_title=a.job_title, platform=a.platform, source_site=a.source_site,
        location=a.location, job_type=a.job_type, status=a.current_status, application_date=a.application_date,
        updated_at=a.updated_at, capture_source=a.capture_source, archived=a.archived_at is not None, job_url=a.job_url,
        latest_event=latest, needs_details=a.needs_details)


def to_detail(db: Session, a: Application) -> ApplicationDetail:
    timeline = [
        EventDto(id=e.id, type=e.event_type, source=e.event_source, description=e.event_description,
                 from_status=e.from_status, to_status=e.to_status, event_date=e.event_date,
                 confidence=e.confidence_score, created_at=e.created_at)
        for e in db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == a.id)
                            .order_by(ApplicationEvent.event_date.asc(), ApplicationEvent.created_at.asc()))]
    return ApplicationDetail(
        id=a.id, company_name=a.company.name, job_title=a.job_title, platform=a.platform, source_site=a.source_site,
        job_url=a.job_url, location=a.location, job_type=a.job_type, job_description=a.job_description,
        external_job_id=a.external_job_id, application_date=a.application_date, status=a.current_status,
        capture_source=a.capture_source, notes=a.notes, archived=a.archived_at is not None, created_at=a.created_at,
        updated_at=a.updated_at, needs_company=a.needs_company, needs_title=a.needs_title, events=timeline)


def event_source_for(source: CaptureSource) -> EventSource:
    return {CaptureSource.MANUAL: EventSource.USER, CaptureSource.EMAIL: EventSource.EMAIL,
            CaptureSource.EXTENSION_AUTO: EventSource.EXTENSION, CaptureSource.EXTENSION_MANUAL: EventSource.EXTENSION}[source]


def describe_capture(source: CaptureSource, platform: Platform, site: str | None, status: ApplicationStatus) -> str:
    where = site if platform in (Platform.CAREER_PAGE, Platform.OTHER) and site is not None else platform_label(platform)
    if status == ApplicationStatus.SAVED:
        return "Saved to apply later" if source == CaptureSource.MANUAL else "Saved from the extension on " + where
    return {
        CaptureSource.EXTENSION_AUTO: f"Application submitted on {where} (captured automatically)",
        CaptureSource.EXTENSION_MANUAL: f"Application saved from the extension on {where}",
        CaptureSource.MANUAL: "Application added manually",
        CaptureSource.EMAIL: "Application found in your Gmail",
    }[source]


_PLATFORM_LABELS = {
    Platform.LINKEDIN: "LinkedIn", Platform.NAUKRI: "Naukri", Platform.INDEED: "Indeed", Platform.WELLFOUND: "Wellfound",
    Platform.INSTAHYRE: "Instahyre", Platform.CUTSHORT: "Cutshort", Platform.GLASSDOOR: "Glassdoor",
    Platform.INTERNSHALA: "Internshala", Platform.FOUNDIT: "Foundit", Platform.UNSTOP: "Unstop", Platform.HIRIST: "Hirist",
    Platform.IIMJOBS: "iimjobs", Platform.APNA: "Apna", Platform.CAREER_PAGE: "a company career page",
    Platform.OTHER: "another site",
}


def platform_label(p: Platform) -> str:
    return _PLATFORM_LABELS[p]


def site_of(explicit: str | None, url: str | None) -> str | None:
    """"https://www.Careers.Acme.com/jobs/1" -> "careers.acme.com"; an explicit site wins over the URL."""
    raw = blank_to_null(explicit)
    if raw is None and url is not None:
        try:
            raw = _parse_uri(url).host
        except _UriSyntaxError:
            raw = None
    if raw is None:
        return None
    host = raw.lower()
    host = re.sub(r"^[a-z]+://", "", host, count=1)
    host = re.sub(r"[/:?#].*$", "", host, count=1, flags=re.S)
    host = re.sub(r"^www\.", "", host, count=1)
    return host[:255] if host else None


def blank_to_null(s: str | None) -> str | None:
    return None if s is None or not s.strip() else s.strip()


def _start_of_day(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def normalize_url_or_null(raw: str | None) -> str | None:
    """For lookups: an unusable link just means "no match" instead of an error."""
    try:
        return normalize_url(raw)
    except ApiError:
        return None


def normalize_url(raw: str | None) -> str | None:
    """Drops the fragment and tracking parameters so the same posting always yields the same URL.
    Only http(s) links are accepted: the dashboard renders this as a clickable link, so "javascript:" or "data:" URLs
    must never be stored.
    """
    s = blank_to_null(raw)
    if s is None:
        return None
    try:
        uri = _parse_uri(s)
    except _UriSyntaxError:
        raise ApiError.bad_request("INVALID_URL", "The job link isn't a valid web address")
    scheme = (uri.scheme or "").lower()
    if scheme not in ("http", "https") or uri.host is None:
        raise ApiError.bad_request("INVALID_URL", "The job link must be a web address starting with http:// or https://")
    query = None
    if uri.query is not None:
        kept = []
        for p in uri.query.split("&"):
            if not p:
                continue
            key = p.split("=", 1)[0].lower()
            if not key.startswith("utm_") and key not in TRACKING_PARAMS:
                kept.append(p)
        query = "&".join(kept)
    path = uri.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return scheme + "://" + uri.authority.lower() + path + (f"?{query}" if query else "")


# ---- a strict URI parser with java.net.URI's rules (Python's urlsplit accepts almost anything)

class _UriSyntaxError(ValueError):
    pass


@dataclass(frozen=True)
class _Uri:
    scheme: str | None
    authority: str | None
    host: str | None  # None when the authority isn't a server name (like java.net.URI.getHost())
    path: str | None
    query: str | None


_ILLEGAL = re.compile(r'[\x00-\x20\x7f"<>\\^`{|}]')
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*:")
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_HOSTNAME = re.compile(rf"(?:{_LABEL}\.)*[A-Za-z](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.?|{_LABEL}\.?")
_IPV4 = re.compile(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}")
_USERINFO = re.compile(r"[A-Za-z0-9\-_.!~*'();:&=+$,%]*")


def _parse_uri(s: str) -> _Uri:
    if _ILLEGAL.search(s) or _BAD_ESCAPE.search(s):
        raise _UriSyntaxError(s)
    s, hash_, fragment = s.partition("#")
    if "#" in fragment or "[" in fragment or "]" in fragment:
        raise _UriSyntaxError(s)
    m = _SCHEME.match(s)
    if m:
        scheme, rest = s[:m.end() - 1], s[m.end():]
        if rest == "":
            raise _UriSyntaxError("Expected scheme-specific part")
        if not rest.startswith("/"):  # opaque, e.g. "javascript:..." / "mailto:..."
            if "[" in rest or "]" in rest:
                raise _UriSyntaxError(s)
            return _Uri(scheme, None, None, None, None)
    else:
        if s.startswith(":"):
            raise _UriSyntaxError("Expected scheme name")
        scheme, rest = None, s

    authority = host = None
    if rest.startswith("//"):
        end = len(rest)
        for ch in "/?":
            i = rest.find(ch, 2)
            if i != -1:
                end = min(end, i)
        authority = rest[2:end]
        rest = rest[end:]
        if authority == "":
            if rest == "" and not hash_:
                raise _UriSyntaxError("Expected authority")
            authority = None
        else:
            host = _server_host(authority)
    path, qmark, query = rest.partition("?")
    if "[" in path or "]" in path or "[" in query or "]" in query:
        raise _UriSyntaxError(s)
    return _Uri(scheme, authority, host, path, query if qmark else None)


def _server_host(authority: str) -> str | None:
    """[userinfo@]host[:port] -> host; None for a registry-based authority (java.net.URI falls back to that)."""
    rest = authority
    if "@" in rest:
        userinfo, rest = rest.split("@", 1)
        if not _USERINFO.fullmatch(userinfo):
            return None
    if rest.startswith("["):
        close = rest.find("]")
        if close == -1:
            raise _UriSyntaxError("Expected closing bracket for IPv6 address")
        literal = rest[1:close]
        try:
            ipaddress.IPv6Address(literal)
        except ValueError:
            raise _UriSyntaxError("Malformed IPv6 address")
        host, after = rest[:close + 1], rest[close + 1:]
    else:
        if "[" in rest or "]" in rest:
            raise _UriSyntaxError(authority)
        host, colon, port = rest.partition(":")
        after = colon + port
        if _IPV4.fullmatch(host):
            if any(int(p) > 255 for p in host.split(".")):
                return None
        elif not _HOSTNAME.fullmatch(host):
            return None
    if after and not re.fullmatch(r":\d*", after):
        return None
    return host
