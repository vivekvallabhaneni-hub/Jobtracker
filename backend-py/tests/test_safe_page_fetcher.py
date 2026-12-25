"""Port of SafePageFetcherTest.java: the fetcher must never be usable to reach internal services (SSRF).
IP literals are used, so no DNS is needed."""
import pytest

from app.enrichment.fetcher import UnsafeUrlError, assert_safe, is_public


def test_blocks_private_loopback_and_metadata_addresses():
    for ip in ("127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "0.0.0.0",
               "100.64.0.1", "::1", "fc00::1", "fe80::1", "224.0.0.1", "255.255.255.255", "::ffff:10.0.0.1"):
        assert is_public(ip) is False, ip


def test_allows_public_addresses():
    assert is_public("8.8.8.8") is True
    assert is_public("1.1.1.1") is True
    assert is_public("2606:4700:4700::1111") is True


def test_rejects_unsafe_url_shapes():
    for url in ("file:///etc/passwd", "ftp://example.com/a", "http://127.0.0.1/admin",
                "http://169.254.169.254/latest/meta-data", "http://[::1]/", "https://user:pw@8.8.8.8/", "http://8.8.8.8:6379/"):
        with pytest.raises(UnsafeUrlError):
            assert_safe(url)
    # a public literal on a standard port passes
    assert_safe("https://8.8.8.8/jobs/1")


def test_redirects_are_checked_hop_by_hop(monkeypatch):
    """A public page that redirects to an internal address is refused before the second request is made."""
    import httpx

    from app.enrichment.fetcher import SafePageFetcher

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    f = SafePageFetcher()
    f._client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    with pytest.raises(UnsafeUrlError):
        f.fetch("https://8.8.8.8/jobs/1")
    assert seen == ["https://8.8.8.8/jobs/1"]


def test_non_html_and_size_cap(monkeypatch):
    import httpx

    from app.enrichment import fetcher as mod

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pdf":
            return httpx.Response(200, headers={"Content-Type": "application/pdf"}, content=b"%PDF")
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<title>x</title>" + b"a" * 5000)

    monkeypatch.setattr(mod, "MAX_BYTES", 100)
    f = mod.SafePageFetcher()
    f._client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    assert f.fetch("https://8.8.8.8/pdf").document is None
    page = f.fetch("https://8.8.8.8/page")
    assert page.status == 200 and page.document.title.get_text() == "x"
    assert len(page.document.get_text()) <= 100
