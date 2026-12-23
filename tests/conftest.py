"""A stand-in for the API, shared by the tests: every read address gives a recorded answer.

``fixtures/answers/`` has one real answer per call, cut down to a few rows and to the
fields that the API documents. The two account answers are the documented examples.
"""

import asyncio
import json
from collections.abc import Callable
from operator import attrgetter
from pathlib import Path
from typing import Any

import httpx
import pytest

from sharpapi import AsyncSharpAPI, SharpAPI

ANSWERS = Path(__file__).parent / "fixtures" / "answers"
EVENT_ID = "nba_grizzlies_raptors_2026-12-23_b3"
FINAL_ID = "ebasketball_h2h_gg_league_-_4x5mins_miaheatdefiant_torraptorssaintjr_2026-12-23_b2"

# Address below /api/v1, and the file with its answer.
ADDRESSES = {
    "/odds": "odds",
    "/odds/best": "odds_best",
    "/odds/comparison": "odds_comparison",
    "/odds/batch": "odds_batch",
    "/odds/closing": "odds_closing",
    "/opportunities/ev": "ev",
    "/opportunities/arbitrage": "arbitrage",
    "/opportunities/middles": "middles",
    "/opportunities/low_hold": "low_hold",
    "/gamestate": "gamestate",
    "/sports": "sports",
    "/leagues": "leagues",
    "/sportsbooks": "sportsbooks",
    "/events": "events",
    f"/events/{EVENT_ID}": "event",
    f"/events/{FINAL_ID}": "event_final",
    f"/events/{EVENT_ID}/markets": "event_markets",
    "/account": "account",
    "/account/usage": "account_usage",
}


def recorded(name: str) -> dict[str, Any]:
    """The recorded answer ``fixtures/answers/<name>.json``."""
    return json.loads((ANSWERS / f"{name}.json").read_text(encoding="utf-8"))


class RecordedAPI:
    """Answers as the API does, and remembers what it was asked.

    The recorded page is followed by one empty page, the last. An address that the API
    does not have answers 404. A test can replace an answer: ``api.answers["ev"] = {...}``.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answers: dict[str, dict[str, Any]] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        params = request.url.params
        name = ADDRESSES.get(request.url.path.removeprefix("/api/v1"))
        if name == "odds" and params.get("group_by") == "event":
            name = "odds_by_event"
        if name is None:
            error = {"code": "not_found", "message": "Endpoint not found"}
            return httpx.Response(404, json={"error": error})
        answer = self.answers.get(name) or recorded(name)
        if params.get("cursor") or int(params.get("offset", 0)) > 0:
            last = {"limit": 50, "offset": 0, "count": 0, "has_more": False, "next_offset": None}
            answer = {**answer, "data": [], "pagination": last}
        return httpx.Response(200, json=answer)

    def connect(self, client: SharpAPI) -> SharpAPI:
        """Make ``client`` talk to this stand-in instead of to the API."""
        base_url, headers = client._http.base_url, client._http.headers
        client._http.close()
        client._http = httpx.Client(
            base_url=base_url, headers=headers, transport=httpx.MockTransport(self)
        )
        return client


@pytest.fixture
def api() -> RecordedAPI:
    return RecordedAPI()


@pytest.fixture
def client(api: RecordedAPI) -> SharpAPI:
    return api.connect(SharpAPI("sk_test"))


@pytest.fixture(params=["sync", "async"])
def call(request: pytest.FixtureRequest, api: RecordedAPI) -> Callable[..., Any]:
    """``call("odds.batch", ["evt_1"])``: a test that uses it runs on both clients."""

    def sync_call(method: str, *args: Any, **kwargs: Any) -> Any:
        with api.connect(SharpAPI("sk_test")) as client:
            return attrgetter(method)(client)(*args, **kwargs)

    def async_call(method: str, *args: Any, **kwargs: Any) -> Any:
        async def run() -> Any:
            async with AsyncSharpAPI("sk_test") as client:
                base_url = client._http.base_url
                await client._http.aclose()
                client._http = httpx.AsyncClient(
                    base_url=base_url, transport=httpx.MockTransport(api)
                )
                return await attrgetter(method)(client)(*args, **kwargs)

        return asyncio.run(run())

    return sync_call if request.param == "sync" else async_call
