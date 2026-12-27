"""Anonymous usage log (0.17): one line per Shiny session, without any client address.

Each WebSocket connection to Shiny (one browser tab) writes on standard error::

    [usage] session visitor=3f9a0c1d2e automated=no

- ``visitor``: keyed hash (HMAC-SHA256, first 10 hex digits) of the client address. The key is drawn at random in
  memory and renewed every UTC day: the same visitor gets the same code within one day and one process, and nothing
  allows going back to the address (it is never written, the key is never stored). A restart draws a new key, so
  « distinct visitors per day » is an upper bound.
- client address: the peer of the connection, or, when that peer is a trusted proxy (``POLICY_APP_TRUSTED_PROXIES``,
  comma-separated addresses), the last address of its ``X-Forwarded-For`` header (the one the proxy added).
  Uvicorn's own access log keeps showing the proxy address: do not set ``FORWARDED_ALLOW_IPS`` if addresses must stay
  out of the logs.
- ``automated``: ``yes`` when the user agent is a headless browser (Playwright, our deployment checks), else ``no``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import secrets
import sys
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

TRUSTED_PROXIES_VARIABLE = "POLICY_APP_TRUSTED_PROXIES"
AUTOMATED_MARKERS = ("headlesschrome", "playwright")

Scope = MutableMapping[str, Any]
ASGIApp = Callable[[Scope, Any, Any], Awaitable[None]]


class DailyKey:
    """Random key renewed when the UTC day changes; never stored."""

    def __init__(self, today: Callable[[], dt.date] | None = None) -> None:
        self._today = today or (lambda: dt.datetime.now(dt.UTC).date())
        self._day: dt.date | None = None
        self._key = b""

    def __call__(self) -> bytes:
        day = self._today()
        if day != self._day:
            self._day, self._key = day, secrets.token_bytes(32)
        return self._key


def client_address(scope: Scope, trusted: frozenset[str]) -> str:
    peer = (scope.get("client") or ("", 0))[0] or ""
    if peer in trusted:
        for name, value in scope.get("headers") or ():
            if name.lower() == b"x-forwarded-for":
                forwarded = [x.strip() for x in value.decode("latin-1").split(",") if x.strip()]
                if forwarded:
                    return forwarded[-1]
    return peer


def header(scope: Scope, wanted: bytes) -> str:
    return next((v.decode("latin-1") for n, v in scope.get("headers") or () if n.lower() == wanted), "")


class UsageLog:
    """ASGI middleware writing one anonymous line per Shiny WebSocket session."""

    def __init__(self, app: ASGIApp, trusted: str | None = None, key: DailyKey | None = None,
                 write: Callable[[str], None] | None = None) -> None:
        self.app = app
        value = os.environ.get(TRUSTED_PROXIES_VARIABLE, "") if trusted is None else trusted
        self.trusted = frozenset(x.strip() for x in value.split(",") if x.strip())
        self.key = key or DailyKey()
        self.write = write or (lambda line: print(line, file=sys.stderr, flush=True))

    async def __call__(self, scope: Scope, receive: Any, send: Any) -> None:
        if scope.get("type") == "websocket" and str(scope.get("path", "")).rstrip("/").endswith("websocket"):
            address = client_address(scope, self.trusted)
            visitor = hmac.new(self.key(), address.encode(), hashlib.sha256).hexdigest()[:10]
            automated = any(m in header(scope, b"user-agent").lower() for m in AUTOMATED_MARKERS)
            self.write(f"[usage] session visitor={visitor} automated={'yes' if automated else 'no'}")
        await self.app(scope, receive, send)
