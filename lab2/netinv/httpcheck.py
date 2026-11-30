"""HTTP check of the application through the web proxy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

BODY_PREVIEW = 200


@dataclass(frozen=True)
class HttpResult:
    ok: bool
    status: int | None
    elapsed: float | None
    body: Any
    error: str | None

    @property
    def json(self) -> dict[str, Any]:
        return self.body if isinstance(self.body, dict) else {}


@dataclass(frozen=True)
class ChainResult:
    requests: list[HttpResult]
    proxy_to_app: bool
    app_to_db: bool

    @property
    def ok(self) -> bool:
        return self.proxy_to_app and self.app_to_db


def probe(url: str, timeout: float) -> HttpResult:
    try:
        response = requests.get(url, timeout=timeout)
    except requests.RequestException as e:
        return HttpResult(False, None, None, None, f"{type(e).__name__}: {e}")
    try:
        body: Any = response.json()
    except ValueError:
        body = response.text[:BODY_PREVIEW]
    # elapsed is the time until the response headers arrived.
    elapsed = round(response.elapsed.total_seconds(), 4)
    return HttpResult(response.status_code == 200, response.status_code, elapsed, body, None)


def check_chain(url: str, app_ids: list[str], timeout: float) -> ChainResult:
    """Two requests: app container ID in the body -> proxy->app; visits +1 -> app->db."""
    first, second = probe(url, timeout), probe(url, timeout)
    replies = [first.json, second.json]
    proxy_to_app = all(
        "container" in reply and any(cid.startswith(str(reply["container"])) for cid in app_ids)
        for reply in replies
    )
    before, after = (reply.get("visits") for reply in replies)
    app_to_db = isinstance(before, int) and isinstance(after, int) and after == before + 1
    return ChainResult([first, second], proxy_to_app, app_to_db)
