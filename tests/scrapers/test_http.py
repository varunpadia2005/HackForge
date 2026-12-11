import uuid

import httpx
import pytest

from apps.scrapers.http import RedirectNotAllowedError, RetryAfterTooLongError, ScraperHttp


def test_retry_503_but_not_404(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    monkeypatch.setattr("apps.scrapers.http.ScraperHttp._backoff", lambda *_: None)
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=0)
    assert client.get("https://retry.example/list").status_code == 200
    assert attempts == 2
    client.close()

    attempts = 0

    def not_found(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(404, request=request)

    client = ScraperHttp(transport=httpx.MockTransport(not_found), rate_interval=0)
    with pytest.raises(httpx.HTTPStatusError):
        client.get("https://missing.example/list")
    assert attempts == 1
    client.close()


def test_retry_after_is_honoured(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0
    delays: list[float | None] = []

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "3"}, request=request)
        return httpx.Response(200, request=request)

    monkeypatch.setattr(
        "apps.scrapers.http.ScraperHttp._backoff",
        lambda _self, _attempt, retry_after=None: delays.append(retry_after),
    )
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=0)
    client.get("https://retry-after.example/list")
    client.close()
    assert delays == [3.0]


@pytest.mark.parametrize("error_type", [httpx.ReadError, httpx.RemoteProtocolError])
def test_transport_errors_are_retried_then_succeed(
    monkeypatch: pytest.MonkeyPatch, error_type: type[httpx.TransportError]
) -> None:
    attempts = 0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise error_type("temporary transport failure", request=request)
        return httpx.Response(200, request=request)

    monkeypatch.setattr("apps.scrapers.http.ScraperHttp._backoff", lambda *_: None)
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=0)
    assert client.get("https://transport.example/list").status_code == 200
    assert attempts == 2
    client.close()


def test_transport_error_attempts_are_capped_and_last_error_is_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadError(f"read failed {attempts}", request=request)

    monkeypatch.setattr("apps.scrapers.http.ScraperHttp._backoff", lambda *_: None)
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=0, max_attempts=3)
    with pytest.raises(httpx.ReadError, match="read failed 3"):
        client.get("https://exhausted.example/list")
    assert attempts == 3
    client.close()


def test_retry_after_over_sixty_seconds_raises() -> None:
    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "61"}, request=request)

    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=0)
    with pytest.raises(RetryAfterTooLongError, match="maximum allowed is 60s"):
        client.get("https://long-retry.example/list")
    client.close()


def test_http_helper_uses_user_agent_and_caps_response_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[str | None] = []
    monkeypatch.setenv("SCRAPER_USER_AGENT", "HackForge test scraper")

    def server(request: httpx.Request) -> httpx.Response:
        observed.append(request.headers.get("User-Agent"))
        return httpx.Response(200, content=b"too large", request=request)

    client = ScraperHttp(
        transport=httpx.MockTransport(server), rate_interval=0, max_response_bytes=3
    )
    with pytest.raises(ValueError, match="exceeds 3 byte limit"):
        client.get("https://size.example/list")
    client.close()
    assert observed == ["HackForge test scraper"]


def test_redirects_are_bounded_and_rate_limited_per_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_hosts: list[str] = []
    limited_hosts: list[str] = []

    def server(request: httpx.Request) -> httpx.Response:
        requested_hosts.append(request.url.host)
        if request.url.host == "first.example":
            return httpx.Response(
                302, headers={"Location": "https://second.example/data"}, request=request
            )
        return httpx.Response(200, request=request)

    monkeypatch.setattr(
        ScraperHttp,
        "_wait_for_domain",
        lambda _self, domain: limited_hosts.append(domain),
    )
    client = ScraperHttp(
        transport=httpx.MockTransport(server),
        rate_interval=0,
        allowed_hosts={"first.example", "second.example"},
    )
    assert client.get("https://first.example/list").status_code == 200
    client.close()
    assert requested_hosts == ["first.example", "second.example"]
    assert limited_hosts == requested_hosts

    def redirect_loop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": request.url.path}, request=request)

    client = ScraperHttp(transport=httpx.MockTransport(redirect_loop), rate_interval=0)
    with pytest.raises(httpx.TooManyRedirects):
        client.get("https://loop.example/list")
    client.close()


def test_redirects_keep_the_explicit_rate_group(monkeypatch: pytest.MonkeyPatch) -> None:
    limited_keys: list[str] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.host == "listing.devpost.com":
            return httpx.Response(
                302,
                headers={"Location": "https://event.devpost.com/detail"},
                request=request,
            )
        return httpx.Response(200, request=request)

    monkeypatch.setattr(
        ScraperHttp,
        "_wait_for_domain",
        lambda _self, key: limited_keys.append(key),
    )
    client = ScraperHttp(
        transport=httpx.MockTransport(server),
        rate_interval=0,
        allowed_hosts={"listing.devpost.com", "event.devpost.com"},
    )
    assert (
        client.get("https://listing.devpost.com/list", rate_group="devpost.com").status_code == 200
    )
    client.close()

    assert limited_keys == ["devpost.com", "devpost.com"]


@pytest.mark.parametrize(
    "allowed_hosts", [None, {"inside.example"}], ids=["same-host-default", "allowlist"]
)
def test_redirect_to_disallowed_host_is_rejected(
    allowed_hosts: set[str] | None,
) -> None:
    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302, headers={"Location": "https://outside.example/data"}, request=request
        )

    client = ScraperHttp(
        transport=httpx.MockTransport(server), rate_interval=0, allowed_hosts=allowed_hosts
    )
    with pytest.raises(RedirectNotAllowedError, match="outside.example.*not allowed"):
        client.get("https://inside.example/list")
    client.close()


def test_non_http_redirect_scheme_is_rejected() -> None:
    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302, headers={"Location": "ftp://inside.example/data"}, request=request
        )

    client = ScraperHttp(
        transport=httpx.MockTransport(server), rate_interval=0, allowed_hosts={"inside.example"}
    )
    with pytest.raises(RedirectNotAllowedError, match="scheme must be http or https"):
        client.get("https://inside.example/list")
    client.close()


def test_domain_rate_limit_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.scrapers import http as scraper_http

    now = 100.0
    sleeps: list[float] = []

    def fake_sleep(delay: float) -> None:
        nonlocal now
        sleeps.append(delay)
        now += delay

    monkeypatch.setattr(scraper_http.time, "monotonic", lambda: now)
    monkeypatch.setattr(scraper_http.time, "sleep", fake_sleep)
    domain = f"rate-{uuid.uuid4().hex}.example"
    client = ScraperHttp(rate_interval=1.0)
    client._wait_for_domain(domain)
    client._wait_for_domain(domain)
    client.close()
    assert sleeps == [1.0]


def test_rate_group_paces_different_subdomains_together(monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.scrapers import http as scraper_http

    now = 100.0
    sleeps: list[float] = []

    def fake_sleep(delay: float) -> None:
        nonlocal now
        sleeps.append(delay)
        now += delay

    monkeypatch.setattr(scraper_http.time, "monotonic", lambda: now)
    monkeypatch.setattr(scraper_http.time, "sleep", fake_sleep)

    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, request=request)

    group = f"devpost-{uuid.uuid4().hex}"
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=1.0)
    for host in ("one.devpost.com", "two.devpost.com", "three.devpost.com"):
        assert client.get(f"https://{host}/event", rate_group=group).status_code == 200
    client.close()

    assert sleeps == [1.0, 1.0]


def test_different_subdomains_keep_separate_pacing_without_rate_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.scrapers import http as scraper_http

    now = 100.0
    sleeps: list[float] = []

    def fake_sleep(delay: float) -> None:
        nonlocal now
        sleeps.append(delay)
        now += delay

    monkeypatch.setattr(scraper_http.time, "monotonic", lambda: now)
    monkeypatch.setattr(scraper_http.time, "sleep", fake_sleep)

    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, request=request)

    suffix = uuid.uuid4().hex
    client = ScraperHttp(transport=httpx.MockTransport(server), rate_interval=1.0)
    for host in (
        f"one-{suffix}.devpost.com",
        f"two-{suffix}.devpost.com",
        f"three-{suffix}.devpost.com",
    ):
        assert client.get(f"https://{host}/event").status_code == 200
    client.close()

    assert sleeps == []
