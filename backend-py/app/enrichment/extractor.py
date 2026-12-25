"""Reads role / company (and extras) from a job page (port of JobPageExtractor.java), in order of trust:
schema.org JobPosting data, then explicit "Role at Company" / "Company hiring Role" page titles,
then (on a company's own site only) the main heading and site name.
It deliberately returns nothing rather than guessing, because a wrong role is worse than a flagged one.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from app import companies
from app.enums import JobType


@dataclass(frozen=True)
class Extracted:
    title: str | None = None
    company: str | None = None
    location: str | None = None
    job_type: JobType | None = None
    description: str | None = None

    def is_empty(self) -> bool:
        return (self.title is None and self.company is None and self.location is None and self.job_type is None
                and self.description is None)


LINKEDIN_TITLE = re.compile(r"^(.{2,80}?) hiring (.{2,120}?)(?: in (.{2,80}?))?(?: \| .*)?$")
AT_TITLE = re.compile(r"^(.{2,120}?) (?:at|@) (.{2,80}?)(?: [|–—-] .*)?$")
GENERIC = {"careers", "career", "jobs", "job", "home", "apply", "application", "login", "sign in"}
_JAVA_WS = re.compile(r"[ \t\n\x0b\f\r]+")  # Java's \s
_ANY_WS = re.compile(r"\s+")

# Elements jsoup's text() separates with a space (block-level and line breaks).
_BLOCK = {"address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset", "figcaption", "figure",
          "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
          "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul", "title", "body", "head", "html"}
_SKIP = {"script", "style", "template", "noscript"}


def extract(doc: BeautifulSoup, page_url: str | None) -> Extracted:
    host = _host_of(page_url)
    own_site = host is not None and companies.guess_from_host(host) is not None

    title = company = location = description = None
    job_type = None

    # 1) schema.org JobPosting
    job = _find_job_posting(doc)
    if job is not None:
        title = _text(job.get("title"))
        org = job.get("hiringOrganization")
        if org is None:
            company = None
        elif isinstance(org, str):
            company = _text(org)
        else:
            company = _text(_get(org, "name"))
        location = _location_of(job.get("jobLocation"), job.get("jobLocationType"))
        job_type = _job_type_of(job.get("employmentType"))
        description = _plain(_text(job.get("description")))

    # 2) explicit page-title patterns
    page_title = _first_non_blank(_meta(doc, "og:title"), doc_title(doc))
    if (title is None or company is None) and page_title is not None:
        t = page_title.strip()
        m = LINKEDIN_TITLE.fullmatch(t)
        if m:
            if company is None:
                company = _clean(m.group(1))
            if title is None:
                title = _clean(m.group(2))
            if location is None and m.group(3) is not None:
                location = _clean(m.group(3))
        else:
            m = AT_TITLE.fullmatch(t)
            if m:
                if title is None:
                    title = _clean(m.group(1))
                if company is None:
                    company = _clean(m.group(2))

    # 3) company's own site: main heading + site name / hostname
    if own_site:
        if title is None:
            h1 = doc.find("h1")
            t = None if h1 is None else _clean(element_text(h1))
            if t is not None and len(t) <= 120:
                title = t
        if company is None:
            company = _first_non_blank(_strip_careers(_meta(doc, "og:site_name")), companies.guess_from_host(host))

    if description is None:
        desc = doc.select_one("#job-details, #jobDescriptionText, [class*=job-desc], [class*=jobDescription], "
                              "[itemprop=description]")
        description = None if desc is None else _plain(_whole_text(desc))
    return Extracted(_not_generic(title), _not_generic(company), location, job_type, description)


# ------------------------------------------------------------------ text like jsoup

def element_text(el: Tag) -> str:
    """jsoup Element.text(): the visible text, whitespace collapsed, blocks separated by a space."""
    out: list[str] = []

    def walk(node):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                out.append(str(child))
            elif isinstance(child, Tag):
                if child.name in _SKIP:
                    continue
                block = child.name in _BLOCK
                if block:
                    out.append(" ")
                walk(child)
                if block:
                    out.append(" ")

    walk(el)
    return _ANY_WS.sub(" ", "".join(out)).strip()


def _whole_text(el: Tag) -> str:
    """jsoup Element.wholeText(): every text node as-is (line breaks for <br>)."""
    out: list[str] = []
    for node in el.descendants:
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString):
            out.append(str(node))
        elif isinstance(node, Tag) and node.name == "br":
            out.append("\n")
    return "".join(out)


def doc_title(doc: BeautifulSoup) -> str:
    """jsoup Document.title(): the first <title>'s text, trimmed and whitespace-normalised ("" when absent)."""
    t = doc.find("title")
    return "" if t is None else _ANY_WS.sub(" ", t.get_text()).strip()


# ------------------------------------------------------------------ helpers

def _get(node, key):
    """JsonNode.get(name): null unless the node is an object."""
    return node.get(key) if isinstance(node, dict) else None


def _find_job_posting(doc: BeautifulSoup):
    for script in doc.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            hit = _scan(json.loads(script.string or script.get_text() or ""))
            if hit is not None:
                return hit
        except (ValueError, TypeError, RecursionError):
            pass  # malformed JSON-LD is common; ignore it
    return None


def _scan(node):
    if node is None:
        return None
    if isinstance(node, list):
        for child in node:
            hit = _scan(child)
            if hit is not None:
                return hit
        return None
    if not isinstance(node, dict):
        return None
    type_ = node.get("@type")
    if isinstance(type_, list):
        is_job = any(_text(t) == "JobPosting" for t in type_)
    else:
        is_job = type_ is not None and _text(type_) == "JobPosting"
    if is_job:
        return node
    return _scan(node.get("@graph"))


def _location_of(job_location, location_type) -> str | None:
    places: dict[str, None] = {}  # ordered set
    if job_location is not None:
        items = job_location if isinstance(job_location, list) else [job_location]
        for loc in items:
            addr = _get(loc, "address")
            if addr is None:
                continue
            city = _text(_get(addr, "addressLocality"))
            region = _text(_get(addr, "addressRegion"))
            joined = ", ".join(s for s in (city, region) if s is not None and s.strip())
            if joined.strip():
                places[joined] = None
    if places:
        return " · ".join(list(places)[:3])
    lt = _text(location_type)
    return "Remote" if lt is not None and lt.lower() == "telecommute" else None


def _job_type_of(employment_type) -> JobType | None:
    if employment_type is None:
        return None
    if isinstance(employment_type, list):
        s = " ".join("null" if _text(t) is None else _text(t) for t in employment_type)
    else:
        s = _text(employment_type)
    if s is None:
        return None
    s = s.lower()
    if "intern" in s:
        return JobType.INTERNSHIP
    if "contract" in s or "temporary" in s or "freelance" in s:
        return JobType.CONTRACT
    if "part" in s:
        return JobType.PART_TIME
    if "full" in s or "permanent" in s:
        return JobType.FULL_TIME
    return None


def _text(n) -> str | None:
    return n.strip() if isinstance(n, str) else None


def _meta(doc: BeautifulSoup, prop: str) -> str | None:
    e = doc.find(lambda t: t.name == "meta" and (t.get("property") == prop or t.get("name") == prop))
    return None if e is None else (e.get("content") or "").strip()


def _plain(s: str | None) -> str | None:
    if s is None or not s.strip():
        return None
    t = element_text(BeautifulSoup(s, "html.parser")).strip()
    return t[:20_000] if t else None


def _clean(s: str | None) -> str | None:
    if s is None:
        return None
    t = _JAVA_WS.sub(" ", s).strip()
    return t[:255] if t else None


def _strip_careers(s: str | None) -> str | None:
    if s is None:
        return None
    s = re.sub(r"(?i)\b(careers?|jobs|hiring|recruitment)\b", " ", s)
    return _clean(re.sub(r"[|–—:-]+", " ", s))


def _not_generic(s: str | None) -> str | None:
    return None if s is None or s.lower() in GENERIC else s


def _first_non_blank(*values: str | None) -> str | None:
    for v in values:
        if v is not None and v.strip():
            return v
    return None


def _host_of(url: str | None) -> str | None:
    if not url:
        return None
    try:
        h = urlsplit(url).hostname
    except ValueError:
        return None
    return None if h is None else re.sub(r"^www\.", "", h.lower())
