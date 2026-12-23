"""Events that steer the connection: ``retry:`` hints and ``displaced``."""

import httpx
import pytest
import respx

from sharpapi import SharpAPI

URL = "https://api.sharpapi.io/api/v1/stream"
CONNECTED = "retry: 5000\nevent: connected\ndata: {}\n\n"
UPDATE = 'event: odds:update\ndata: {"n": 1}\n\n'
DISPLACED = 'event: displaced\ndata: {"code": "too_many_streams", "reconnect": false}\n\n'
STOP = "event: stop\ndata: {}\n\n"


@pytest.fixture
def stream(monkeypatch):
    """A stream that never sleeps, with the bodies of its connections in ``stream.bodies``."""
    monkeypatch.setattr("sharpapi.streaming.time.sleep", lambda seconds: None)
    with SharpAPI("control-test-key") as client, respx.mock as router:
        stream = client.stream.odds()
        stream.bodies, stream.connections = [], 0  # type: ignore[attr-defined]

        def respond(request: httpx.Request) -> httpx.Response:
            stream.connections += 1  # type: ignore[attr-defined]
            body = stream.bodies[min(stream.connections, len(stream.bodies)) - 1]  # type: ignore[attr-defined]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=body)

        router.get(URL).mock(side_effect=respond)
        yield stream


def test_iter_events_yields_the_events_and_not_the_retry_hint(stream):
    stream.bodies = [CONNECTED + UPDATE]
    assert list(stream.iter_events()) == [("connected", {}), ("odds:update", {"n": 1})]
    # The hint still sets the delay that connect() waits before a reconnect.
    assert stream._retry_ms == 5000


def test_connect_returns_when_a_newer_connection_takes_the_stream(stream):
    # A second connection would get STOP, so a wrong reconnect ends the test too.
    stream.bodies = [CONNECTED + DISPLACED, STOP]
    received = []
    stream.on("displaced", received.append)
    stream.on("stop", lambda data: stream.disconnect())
    stream.connect()
    assert received == [{"code": "too_many_streams", "reconnect": False}]
    assert stream.connections == 1


@pytest.mark.parametrize("data", ['{"reconnect": true}', "{}", '"soon"'])
def test_connect_reconnects_after_any_other_displaced_event(stream, data):
    stream.bodies = [CONNECTED + f"event: displaced\ndata: {data}\n\n", STOP]
    stream.on("stop", lambda data: stream.disconnect())
    stream.connect()
    assert stream.connections == 2


def test_connect_can_be_called_again_after_a_displacement(stream):
    stream.bodies = [DISPLACED, UPDATE + STOP]
    received = []
    stream.on("odds:update", received.append)
    stream.on("stop", lambda data: stream.disconnect())
    stream.connect()
    assert received == []
    stream.connect()
    assert received == [{"n": 1}]


def test_iter_events_ends_after_a_displacement(stream):
    stream.bodies = [CONNECTED + DISPLACED + UPDATE]
    assert [event_type for event_type, _ in stream.iter_events()] == ["connected", "displaced"]
