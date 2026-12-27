"""Anonymous usage log (``openfisca_policy_app.shiny.usage``)."""

import asyncio
import datetime as dt

from openfisca_policy_app.shiny.usage import DailyKey, UsageLog, client_address


def scope(peer="10.131.1.1", forwarded=None, agent="Mozilla/5.0", path="/websocket/", kind="websocket"):
    headers = [(b"user-agent", agent.encode())]
    if forwarded:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    return {"type": kind, "path": path, "client": (peer, 1234), "headers": headers}


def run(middleware, s):
    seen = []

    async def app(scope, receive, send):
        seen.append(scope["type"])

    middleware.app = app
    asyncio.run(middleware(s, None, None))
    return seen


def test_client_address_trusts_only_the_proxy():
    trusted = frozenset({"10.131.1.1"})
    assert client_address(scope(forwarded="1.2.3.4, 5.6.7.8"), trusted) == "5.6.7.8"
    assert client_address(scope(peer="9.9.9.9", forwarded="1.2.3.4"), trusted) == "9.9.9.9"
    assert client_address(scope(), trusted) == "10.131.1.1"


def test_one_line_per_session_without_address():
    lines = []
    middleware = UsageLog(None, trusted="10.131.1.1", write=lines.append)
    assert run(middleware, scope(forwarded="1.2.3.4")) == ["websocket"]
    run(middleware, scope(forwarded="1.2.3.4", agent="Mozilla/5.0 HeadlessChrome/120"))
    run(middleware, scope(forwarded="5.6.7.8"))
    run(middleware, scope(kind="http", path="/"))
    assert len(lines) == 3
    assert all("1.2.3.4" not in line and "5.6.7.8" not in line for line in lines)
    codes = [line.split("visitor=")[1].split()[0] for line in lines]
    assert codes[0] == codes[1] != codes[2]
    assert [line.endswith("automated=yes") for line in lines] == [False, True, False]


def test_key_renewed_each_day():
    day = [dt.date(2026, 12, 27)]
    key = DailyKey(today=lambda: day[0])
    first = key()
    assert key() == first
    day[0] = dt.date(2026, 12, 28)
    assert key() != first
