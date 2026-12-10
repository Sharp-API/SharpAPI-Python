"""SSE resume: a reconnect sends the id of the last event received as Last-Event-ID."""

from collections.abc import Iterator

import httpx
import pytest
import respx

from sharpapi import SharpAPI
from sharpapi.streaming import _parse_sse

KEY = "resume-test-key"
URL = "https://api.sharpapi.io/api/v1/stream"
# The server's cross-process resume token: <filter_hash>:s:<stream entry id>.
TOKEN_1 = "9f1c2b3a:s:1733850000000-0"
TOKEN_2 = "9f1c2b3a:s:1733850000000-7"
# The older per-process token, <filter_hash>:<seq>, is sent back the same way.
LEGACY = "9f1c2b3a:42"

# Two resumable events with a heartbeat (no id) between them, then an event the
# connection loses before its closing blank line: its id was never received.
FIRST = (
    'event: connected\ndata: {"resumed": false}\n\n'
    f'id: {TOKEN_1}\nevent: odds:update\ndata: {{"n": 1}}\n\n'
    "event: heartbeat\ndata: {}\n\n"
    f'id: {TOKEN_2}\nevent: odds:update\ndata: {{"n": 2}}\n\n'
    'id: 9f1c2b3a:s:1733850000999-0\nevent: odds:update\ndata: {"n": 3}\n'
)
STOP = "event: stop\ndata: {}\n\n"


def _body(text: str, drop: bool) -> Iterator[bytes]:
    yield text.encode()
    if drop:
        raise httpx.RemoteProtocolError("peer closed connection mid-stream")


def _serve(router: respx.MockRouter, bodies: list[tuple[str, bool]]) -> list[str | None]:
    """Answer the n-th connect with bodies[n]; record each request's Last-Event-ID."""
    seen: list[str | None] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Last-Event-ID"))
        text, drop = bodies[min(len(seen), len(bodies)) - 1]
        return httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=_body(text, drop)
        )

    router.get(URL).mock(side_effect=respond)
    return seen


@pytest.mark.parametrize("drop", [True, False], ids=["connection-dropped", "server-closed"])
def test_reconnect_sends_last_received_id_as_last_event_id(monkeypatch, drop):
    sleeps: list[float] = []
    monkeypatch.setattr("sharpapi.streaming.time.sleep", sleeps.append)
    received: list[int] = []
    with SharpAPI(KEY) as client, respx.mock as router:
        seen = _serve(router, [(FIRST, drop), (STOP, False)])
        stream = client.stream.odds()
        stream.on("odds:update", lambda data: received.append(data["n"]))
        stream.on("stop", lambda data: stream.disconnect())
        stream.connect()

    assert seen == [None, TOKEN_2]
    assert received == [1, 2]
    assert stream.last_event_id == TOKEN_2
    assert len(sleeps) == (1 if drop else 0)


def test_token_carries_over_a_connection_without_ids_and_clears_on_empty_id():
    bodies = [
        (f'id: {TOKEN_1}\nevent: odds:update\ndata: {{"n": 1}}\n\n', False),
        ("event: heartbeat\ndata: {}\n\n", False),
        ("id:\nevent: heartbeat\ndata: {}\n\n", False),
        (STOP, False),
    ]
    with SharpAPI(KEY) as client, respx.mock as router:
        seen = _serve(router, bodies)
        stream = client.stream.odds()
        stream.on("stop", lambda data: stream.disconnect())
        stream.connect()

    assert seen == [None, TOKEN_1, TOKEN_1, None]
    assert stream.last_event_id is None


def test_iter_events_again_resumes_from_last_id():
    body = f'id: {LEGACY}\nevent: odds:update\ndata: {{"n": 1}}\n\n'
    with SharpAPI(KEY) as client, respx.mock as router:
        seen = _serve(router, [(body, False)])
        stream = client.stream.odds()
        assert list(stream.iter_events()) == [("odds:update", {"n": 1})]
        assert list(stream.iter_events()) == [("odds:update", {"n": 1})]

    assert seen == [None, LEGACY]
    assert stream.last_event_id == LEGACY


def test_parse_sse_reports_the_last_event_id_per_the_spec():
    lines = [
        "data: 0", "",  # no id: field yet on this connection
        "id:a", "data: 1", "",
        "data: 2", "",  # no id: field, the last one still holds
        "id: b", "data: 3", "",  # one leading space is not part of the value
        "id: c\0", "data: 4", "",  # an id holding NULL is ignored
        "id", "data: 5", "",  # a bare id field resets it
    ]
    assert list(_parse_sse(iter(lines))) == [
        ("message", 0, None),
        ("message", 1, "a"),
        ("message", 2, "a"),
        ("message", 3, "b"),
        ("message", 4, "b"),
        ("message", 5, ""),
    ]
