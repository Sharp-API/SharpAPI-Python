"""A row carries one price, and the models still have all three.

A request with ``odds_format`` gets rows with that one price. From February 1, 2027 a
request without it gets ``odds_american`` only. ``odds_decimal`` was required on four
models, so every such answer raised.
"""

import inspect
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import EVENT_ID, recorded

from sharpapi import AsyncSharpAPI, SharpAPI, _utils, american_to_decimal
from sharpapi.models import BestOddsQuote, OddsLine
from sharpapi.streaming import _parse_sse

FORMATS = ("american", "decimal", "probability")
CALLS: dict[str, tuple[str, tuple[Any, ...], dict[str, Any]]] = {
    "odds": ("odds.get", (), {}),
    "odds_by_event": ("odds.get", (), {"group_by": "event"}),
    "odds_best": ("odds.best", (), {"league": "nba"}),
    "odds_batch": ("odds.batch", ([EVENT_ID],), {}),
    "ev": ("ev.get", (), {}),
    "arbitrage": ("arbitrage.get", (), {}),
    "middles": ("middles.get", (), {}),
    "low_hold": ("low_hold.get", (), {}),
}


def narrowed(value: Any, keep: str) -> Any:
    """An answer as the API sends it with ``odds_format=keep``."""
    if isinstance(value, list):
        return [narrowed(item, keep) for item in value]
    if not isinstance(value, dict):
        return value
    if "american" in value and "decimal" in value:  # a price block of /odds/best
        price = value.get(keep)
        if price is None:  # a quote in ``all_books`` has no probability of its own
            price = round(1 / value["decimal"], 4)
        return {f"odds_{keep}": price}
    gone = [f"odds_{name}" for name in FORMATS if name != keep and "odds_american" in value]
    return {key: narrowed(item, keep) for key, item in value.items() if key not in gone}


def prices(value: Any) -> list[tuple[Any, ...]]:
    """(american, decimal, probability) of every price in a parsed answer, in order."""
    if isinstance(value, list):
        return [found for item in value for found in prices(item)]
    if isinstance(value, BestOddsQuote):
        assert value.decimal and value.probability == value.odds_probability
        return [(value.american, value.decimal, value.probability or 1 / value.decimal)]
    if not hasattr(value, "model_fields_set"):
        return []
    found = []
    if hasattr(value, "odds_american"):
        found.append((value.odds_american, value.odds_decimal, value.odds_probability))
    return found + [p for name in type(value).model_fields for p in prices(getattr(value, name))]


@pytest.mark.parametrize("keep", FORMATS)
@pytest.mark.parametrize("name", CALLS)
def test_one_price_gives_all_three(call, api, name, keep):
    method, args, kwargs = CALLS[name]
    full = prices(call(method, *args, **kwargs).data)
    api.answers[name] = narrowed(recorded(name), keep)
    got = prices(call(method, *args, odds_format=keep, **kwargs).data)
    assert full
    assert len(got) == len(full)
    column = FORMATS.index(keep)
    for one, all_three in zip(got, full):
        assert one[column] == pytest.approx(all_three[column], abs=1e-4)  # as sent
        # American is a whole number and probability has 4 places: an exchange's own
        # decimal price can have more in it than either.
        assert one == pytest.approx(all_three, rel=0.02)


def test_the_row_of_february_1():
    """What a request without ``odds_format`` gets from then on."""
    line = OddsLine.model_validate(narrowed(recorded("odds"), "american")["data"][0])
    assert line.odds_decimal == pytest.approx(american_to_decimal(line.odds_american), abs=1e-3)
    assert line.odds_probability == line.probability
    assert {"odds_american", "odds_decimal", "probability"} <= line.model_dump().keys()
    quote = BestOddsQuote.model_validate({"odds_american": 150})
    assert (quote.american, quote.decimal, quote.probability) == (150, 2.5, 0.4)


@pytest.mark.parametrize(
    ("sent", "want"),
    [
        ({"odds_american": -110}, (-110, 1.909, 0.5238)),
        ({"odds_american": 150}, (150, 2.5, 0.4)),
        ({"odds_decimal": 1.909}, (-110, 1.909, 0.5238)),
        ({"odds_decimal": 2.0}, (100, 2.0, 0.5)),
        ({"odds_probability": 0.5}, (100, 2.0, 0.5)),
        ({"odds_probability": 0.25}, (300, 4.0, 0.25)),
        ({"odds_probability": 0.8}, (-400, 1.25, 0.8)),
        # Ties go up: 1.3125, 1.0125 and 0.15625.
        ({"odds_american": -320}, (-320, 1.313, 0.7619)),
        ({"odds_american": -8000}, (-8000, 1.013, 0.9877)),
        ({"odds_american": 540}, (540, 6.4, 0.1563)),
        ({"odds_decimal": 6.4}, (540, 6.4, 0.1563)),
        ({"odds_probability": 0.64}, (-178, 1.563, 0.64)),
        # No price: nothing to work out, and no division by zero.
        ({"odds_american": 0}, (0, 0, 0)),
        ({"odds_decimal": 1.0}, (0, 1.0, 0)),
        ({"odds_probability": 1.0}, (0, 0, 1.0)),
    ],
)
def test_one_price_is_worked_out_as_the_api_rounds_it(sent, want):
    assert _utils.fill_prices({"id": "1", **sent}) == {
        "id": "1", **dict(zip(("odds_american", "odds_decimal", "odds_probability"), want))
    }


@pytest.mark.parametrize(
    "row",
    [
        {"id": "1"},
        {"odds_american": -105, "odds_decimal": 1.95},  # /odds/comparison
        {"odds_american": -105, "odds_decimal": 1.95, "odds_probability": 0.51},
        {"american": 100, "decimal": 2.0, "probability": 0.5, "odds_probability": 0.5},
    ],
)
def test_other_rows_stay_as_they_were_sent(row):
    assert _utils.fill_prices(row) is row


def test_stream_rows_have_all_three():
    """A stream hands over plain dicts, so the prices are filled in there as well."""
    sent = {
        "odds": [{"id": "1", "odds_american": -110}, {"id": "2", "line": 3.5}],
        "opportunities": [
            {"id": "a", "legs": [{"odds_american": 150}]},
            {"id": "m", "side1": {"odds_american": 100}, "side2": {"odds_american": -110}},
        ],
        "count": 2,
    }
    lines = ["event: odds:update", f"data: {json.dumps(sent)}", ""]
    [(name, got, _)] = list(_parse_sse(iter(lines)))
    assert name == "odds:update"
    assert got == {
        "odds": [
            {"id": "1", "odds_american": -110, "odds_decimal": 1.909, "odds_probability": 0.5238},
            {"id": "2", "line": 3.5},
        ],
        "opportunities": [
            {"id": "a", "legs": [
                {"odds_american": 150, "odds_decimal": 2.5, "odds_probability": 0.4}
            ]},
            {
                "id": "m",
                "side1": {"odds_american": 100, "odds_decimal": 2.0, "odds_probability": 0.5},
                "side2": {"odds_american": -110, "odds_decimal": 1.909, "odds_probability": 0.5238},
            },
        ],
        "count": 2,
    }


def test_the_format_is_sent(call, api):
    for method, args, kwargs in CALLS.values():
        call(method, *args, odds_format="decimal", **kwargs)
        sent = api.requests[-1]
        if method == "odds.batch":
            assert b'"odds_format":"decimal"' in sent.content.replace(b" ", b"")
        else:
            assert sent.url.params["odds_format"] == "decimal"
        call(method, *args, **kwargs)
        assert b"odds_format" not in api.requests[-1].content + api.requests[-1].url.query


def test_the_format_is_sent_on_a_stream(client):
    for stream in (
        client.stream.odds(odds_format="probability"),
        client.stream.opportunities(odds_format="probability"),
        client.stream.all(odds_format="probability"),
        client.stream.event(EVENT_ID, odds_format="probability"),
    ):
        assert parse_qs(urlsplit(stream._url).query)["odds_format"] == ["probability"]


def test_both_clients_take_the_format_on_the_same_calls():
    def takes(client: Any) -> set[str]:
        return {
            f"{resource}.{name}"
            for resource in ("odds", "ev", "arbitrage", "middles", "low_hold")
            for name, method in inspect.getmembers(getattr(client, resource), inspect.ismethod)
            if "odds_format" in inspect.signature(method).parameters
        }

    want = {method for method, _, _ in CALLS.values()}
    assert takes(SharpAPI("sk_test")) == takes(AsyncSharpAPI("sk_test")) == want
