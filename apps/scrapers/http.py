"""Polite, bounded HTTP requests for source scrapers."""

from __future__ import annotations

import random
import threading
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from apps.api.app.config import get_settings

_DOMAIN_LOCK = threading.Lock()
_DOMAIN_NEXT_REQUEST: dict[str, float] = {}
_MAX_RESPONSE_BYTES = 5_000_000
_MAX_ATTEMPTS = 4
_MAX_REDIRECTS = 5
_RATE_INTERVAL_SECONDS = 1.0


class ResponseTooLargeError(ValueError):
    """Raised when a response exceeds the configured safety bound."""


class ScraperHttp:
    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_response_bytes: int = _MAX_RESPONSE_BYTES,
        max_attempts: int = _MAX_ATTEMPTS,
        rate_interval: float = _RATE_INTERVAL_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._max_response_bytes = max_response_bytes
        self._max_attempts = max_attempts
        self._rate_interval = rate_interval
        self._client = httpx.Client(
            headers={"User-Agent": get_settings().scraper_user_agent},
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
        )

    def get(self, url: str) -> httpx.Response:
        if urlsplit(url).hostname is None:
            raise ValueError(f"Invalid scraper URL: {url!r}")

        for attempt in range(self._max_attempts):
            try:
                response, retry_after = self._request_with_redirects(url)
                retryable = response.status_code == 429 or response.status_code >= 500
                if retryable and attempt + 1 < self._max_attempts:
                    self._backoff(attempt, retry_after)
                    continue
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.ConnectError):
                if attempt + 1 >= self._max_attempts:
                    raise
                self._backoff(attempt)
        raise RuntimeError("HTTP retry loop ended unexpectedly")

    def _request_with_redirects(self, url: str) -> tuple[httpx.Response, float | None]:
        current_url = url
        for redirect_count in range(_MAX_REDIRECTS + 1):
            domain = urlsplit(current_url).hostname
            if domain is None:
                raise ValueError(f"Invalid scraper URL: {current_url!r}")
            self._wait_for_domain(domain)
            with self._client.stream("GET", current_url) as response:
                if response.is_redirect:
                    if redirect_count == _MAX_REDIRECTS:
                        raise httpx.TooManyRedirects(
                            f"Exceeded {_MAX_REDIRECTS} redirects", request=response.request
                        )
                    location = response.headers.get("Location")
                    if location is None:
                        response.raise_for_status()
                    current_url = str(response.url.join(location))
                    continue

                if response.status_code == 429 or response.status_code >= 500:
                    retry_after = self._retry_after(response.headers.get("Retry-After"))
                    return (
                        httpx.Response(
                            status_code=response.status_code,
                            headers=response.headers,
                            request=response.request,
                        ),
                        retry_after,
                    )
                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > self._max_response_bytes:
                    raise ResponseTooLargeError(
                        f"Response exceeds {self._max_response_bytes} byte limit"
                    )
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ResponseTooLargeError(
                            f"Response exceeds {self._max_response_bytes} byte limit"
                        )
                return (
                    httpx.Response(
                        status_code=response.status_code,
                        headers=response.headers,
                        content=bytes(body),
                        request=response.request,
                    ),
                    None,
                )
        raise RuntimeError("Redirect loop ended unexpectedly")

    def close(self) -> None:
        self._client.close()

    def _wait_for_domain(self, domain: str) -> None:
        with _DOMAIN_LOCK:
            now = time.monotonic()
            wait = max(0.0, _DOMAIN_NEXT_REQUEST.get(domain, 0.0) - now)
            _DOMAIN_NEXT_REQUEST[domain] = max(now, _DOMAIN_NEXT_REQUEST.get(domain, 0.0)) + (
                self._rate_interval
            )
        if wait:
            time.sleep(wait)

    @staticmethod
    def _retry_after(value: str | None) -> float | None:
        if value is None:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return None
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())

    @staticmethod
    def _backoff(attempt: int, retry_after: float | None = None) -> None:
        delay = min(8.0, 0.5 * (2**attempt)) + random.uniform(0.0, 0.25)
        time.sleep(max(delay, retry_after or 0.0))
