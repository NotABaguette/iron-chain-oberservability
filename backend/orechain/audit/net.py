"""Single-attempt HTTP clients for the audit's re-fetch checks.

They are the collectors' own clients (``collectors.ime._Http`` and
``collectors.fx_tgju._Http``: same URL, body, honest User-Agent ``orechain-monitor/0.1``
and at least ``MIN_INTERVAL_S`` (1 s) between requests) with one change: a request is
sent once. A refusal (401/403/429/451), any other non-200 status, a network error or
an answer that is not the source's JSON raises ``NetworkStop`` and the check stops
there. Nothing is retried, nothing is stored.

``transport`` (an ``httpx`` transport) is for tests only.
"""
from __future__ import annotations

import json
import time

import httpx

from orechain.audit.base import NetworkStop
from orechain.collectors import fx_tgju
from orechain.collectors import ime as ime_collector

REFUSED = (401, 403, 429, 451)


def _rebuild(client: httpx.Client, transport: httpx.BaseTransport | None) -> httpx.Client:
    if transport is None:
        return client
    headers, timeout = dict(client.headers), client.timeout
    client.close()
    return httpx.Client(headers=headers, timeout=timeout, follow_redirects=True,
                        transport=transport)


def _check(resp: httpx.Response, what: str) -> None:
    if resp.status_code in REFUSED:
        raise NetworkStop("refused", f"HTTP {resp.status_code} from {what}")
    if resp.status_code != 200:
        raise NetworkStop("error_status", f"HTTP {resp.status_code} from {what}")


class ImeOnce(ime_collector._Http):
    """``ime._Http`` with exactly one attempt per request."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        super().__init__()
        self.client = _rebuild(self.client, transport)

    def post(self, method: str, body: dict) -> bytes:
        wait = ime_collector.MIN_INTERVAL_S - (time.monotonic() - self._last)
        if wait > 0 and self._last:
            time.sleep(wait)
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        try:
            self.requests += 1
            resp = self.client.post(ime_collector.BASE_URL + method, content=payload)
        except httpx.HTTPError as exc:
            raise NetworkStop("unreachable", f"{type(exc).__name__}: {exc}") from None
        finally:
            self._last = time.monotonic()
        _check(resp, f"IME {method}")
        return resp.content


def fetch_ime_window(http: ImeOnce, main: int, cat: int, date_from: str, date_to: str
                     ) -> list[dict]:
    """The collector's ``fetch_window`` (same body and decoding), one attempt."""
    try:
        _, rows = ime_collector.fetch_window(http, main, cat, date_from, date_to)
    except NetworkStop:
        raise
    except ime_collector.TooLarge as exc:
        raise NetworkStop("not_data", str(exc)) from None
    except (ValueError, UnicodeDecodeError) as exc:  # HTML (captcha/error page), bad JSON
        raise NetworkStop("not_data", f"{type(exc).__name__}: {str(exc)[:200]}") from None
    return rows


class TgjuOnce(fx_tgju._Http):
    """``fx_tgju._Http`` with exactly one attempt per request."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        super().__init__()
        self.client = _rebuild(self.client, transport)
        self.requests = 0

    def get(self, url: str, params: dict) -> httpx.Response:
        wait = fx_tgju.MIN_INTERVAL_S - (time.monotonic() - self._last)
        if wait > 0 and self._last:
            time.sleep(wait)
        try:
            self.requests += 1
            resp = self.client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise NetworkStop("unreachable", f"{type(exc).__name__}: {exc}") from None
        finally:
            self._last = time.monotonic()
        _check(resp, url)
        return resp


def fetch_tgju_recent(http: TgjuOnce, slug: str) -> list:
    """The collector's recent fetch (``fetch_series(full=False)``), one attempt → data rows."""
    try:
        pages = fx_tgju.fetch_series(http, slug, full=False)
    except NetworkStop:
        raise
    except (ValueError, UnicodeDecodeError, AttributeError) as exc:  # not JSON / not a table
        raise NetworkStop("not_data", f"{type(exc).__name__}: {str(exc)[:200]}") from None
    data = pages[0][2] if pages else []
    if not isinstance(data, list):
        raise NetworkStop("not_data", "TGJU answer has no data table")
    return data
