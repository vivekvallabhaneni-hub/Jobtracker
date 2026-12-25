"""Downloads a public web page (port of PageFetcher.java + SafePageFetcher.java). Replaceable in tests: see
app.enrichment.service.set_fetcher.
"""
from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class FetchedPage:
    """final_url: the URL after redirects; status: HTTP status of the last response;
    document: parsed HTML, or None when the response wasn't HTML."""
    final_url: str
    status: int
    document: BeautifulSoup | None


class UnsafeUrlError(Exception):
    """Raised when the URL points somewhere the server must never fetch (private networks, odd schemes/ports)."""


class PageFetcher(Protocol):
    def fetch(self, url: str) -> FetchedPage: ...


def parse_html(html: str | bytes) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


MAX_REDIRECTS = 4
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 8.0
CONNECT_TIMEOUT_SECONDS = 5.0


class SafePageFetcher:
    """Fetches a job page on behalf of the user. The URL comes from the user's browser, so it is untrusted:
    every hop (including redirects) must be http(s) on a standard port and resolve only to public IP addresses,
    so the server can't be used to reach internal services or cloud metadata endpoints (SSRF).
    Size and time are capped. Note: DNS is resolved once for the check and again by the HTTP client; for a hardened
    deployment also run this behind an egress proxy that blocks private ranges.
    """

    def __init__(self) -> None:
        # redirects are followed manually so each hop is validated; no proxy settings from the environment
        self._client = httpx.Client(follow_redirects=False, trust_env=False,
                                    timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS))

    def fetch(self, url: str) -> FetchedPage:
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            assert_safe(current)
            deadline = time.monotonic() + TIMEOUT_SECONDS
            headers = {"User-Agent": "Mozilla/5.0 (compatible; JobTrackerBot/1.0)",
                       "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en"}
            with self._client.stream("GET", current, headers=headers) as response:
                status = response.status_code
                if 300 <= status < 400:
                    location = response.headers.get("Location")
                    if location is None:
                        return FetchedPage(current, status, None)
                    current = urljoin(current, location)
                    continue

                content_type = response.headers.get("Content-Type", "").lower()
                if "html" not in content_type:
                    return FetchedPage(current, status, None)
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) >= MAX_BYTES:
                        del body[MAX_BYTES:]
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError("Page took too long to download")
                return FetchedPage(current, status, parse_html(bytes(body)))
        raise OSError("Too many redirects")


def assert_safe(url: str) -> None:
    try:
        parts = urlsplit(url)
    except ValueError:
        raise UnsafeUrlError("Link is not valid")
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise UnsafeUrlError("Only http(s) links are allowed")
    netloc = parts.netloc
    if "@" in netloc:
        raise UnsafeUrlError("Credentials in links are not allowed")
    try:
        port = parts.port
    except ValueError:
        raise UnsafeUrlError("Unusual ports are not allowed")
    if port is not None and port not in (80, 443):
        raise UnsafeUrlError("Unusual ports are not allowed")
    host = parts.hostname
    if not host or not host.strip():
        raise UnsafeUrlError("Link has no host")
    for address in _resolve(host):
        if not is_public(address):
            raise UnsafeUrlError("Link points to a non-public address")


def _resolve(host: str) -> list[str]:
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError) as e:
        raise OSError(f"Unknown host {host}") from e
    return list(dict.fromkeys(info[4][0] for info in infos))


def is_public(address: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    a = ipaddress.ip_address(address.split("%", 1)[0] if isinstance(address, str) else address)
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped is not None:
        a = a.ipv4_mapped  # Java's InetAddress turns ::ffff:a.b.c.d into the IPv4 address
    if isinstance(a, ipaddress.IPv4Address):
        b = a.packed
        first, second = b[0], b[1]
        if first == 127:
            return False                                           # loopback
        if first == 10 or (first == 172 and 16 <= second <= 31) or (first == 192 and second == 168):
            return False                                           # site-local (private)
        if first == 169 and second == 254:
            return False                                           # link-local (cloud metadata)
        if 224 <= first <= 239:
            return False                                           # multicast
        if first == 0:
            return False                                           # 0.0.0.0/8 (any-local included)
        if first == 100 and 64 <= second <= 127:
            return False                                           # 100.64.0.0/10 carrier-grade NAT
        if first == 192 and second == 0 and b[2] == 0:
            return False                                           # 192.0.0.0/24
        if first == 198 and second in (18, 19):
            return False                                           # 198.18.0.0/15 benchmarking
        if first >= 240:
            return False                                           # reserved / broadcast
        return True
    b = a.packed
    if a.is_unspecified or a.is_loopback or a.is_multicast:
        return False
    if b[0] == 0xFE and (b[1] & 0xC0) == 0x80:
        return False                                               # fe80::/10 link-local
    if b[0] == 0xFE and (b[1] & 0xC0) == 0xC0:
        return False                                               # fec0::/10 site-local
    if (b[0] & 0xFE) == 0xFC:
        return False                                               # fc00::/7 unique local
    return True
