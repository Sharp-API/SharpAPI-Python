"""Model <-> wire contract, pinned against captured live payloads.

Issue #18 covered two model/wire mismatches:

- ``MiddleSide`` required nested ``odds: OddsValue``, but the wire sends flat
  odds fields. Every ``client.middles()`` call raised ``ValidationError``.
- ``EVOpportunity.confidence_score`` lacked an alias for ``confidence`` and
  returned ``None`` on every row, affecting consumers filtering on that field.

Captured API responses test required-field validation and silent alias failures
against the actual wire format. Refresh fixtures in ``tests/fixtures`` when the
API intentionally changes, then check whether model updates are required.

The suite does not assert that every declared field appears in these fixtures:
small samples cannot distinguish unsupported fields from conditional fields.
An earlier check flagged ``sharp_odds_american``, ``is_suspended``, and ``*_ref``
objects, which are legitimately conditional. The ``confidence_score`` alias is
therefore covered explicitly; broader coverage requires more complete fixtures.
"""

import json
import re
from pathlib import Path

import httpx
import pytest

from sharpapi import AsyncSharpAPI, SharpAPI
from sharpapi._base import parse_response
from sharpapi.models import (
    AccountInfo,
    BestOddsSelection,
    Event,
    EVOpportunity,
    League,
    LowHoldOpportunity,
    MiddleOpportunity,
    MiddleSide,
    OddsLine,
    ResponseMeta,
    Sport,
    Sportsbook,
    SportsbookOutage,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _rows(name: str) -> list[dict]:
    payload = json.loads((FIXTURES / name).read_text())
    rows = payload.get("data") or []
    assert rows, f"{name} has no rows — recapture it, an empty fixture asserts nothing"
    return rows


def _sides(rows: list[dict]) -> list[dict]:
    return [s for r in rows for k in ("side1", "side2") if (s := r.get(k))]


# --------------------------------------------------------------------------- #
# Regression guards for the two shipped defects
# --------------------------------------------------------------------------- #


def test_middles_response_parses():
    """The #18 headline: this raised ValidationError on every real payload."""
    for row in _rows("middles_live.json"):
        MiddleOpportunity.model_validate(row)


def test_middle_side_reads_flat_odds():
    for side in _sides(_rows("middles_live.json")):
        parsed = MiddleSide.model_validate(side)
        assert parsed.odds_american == side["odds_american"]
        assert parsed.odds_decimal == side["odds_decimal"]


def test_low_hold_team_total_fields_populate():
    """is_team_total / team_name / team_side reach the model through the parse path."""
    payload = json.loads((FIXTURES / "low_hold_live.json").read_text())
    rows = _rows("low_hold_live.json")
    parsed = parse_response(payload, LowHoldOpportunity).data
    assert len(parsed) == len(rows) == 2
    for opp, raw in zip(parsed, rows):
        assert opp.is_team_total is raw["is_team_total"]
        assert opp.team_name == raw["team_name"]
        assert opp.team_side == raw.get("team_side")
    team, other = parsed
    assert team.is_team_total is True, "recapture: row 0 must be a team-total row"
    assert team.team_side in ("home", "away")
    assert team.team_name == (team.home_team if team.team_side == "home" else team.away_team)
    assert other.is_team_total is False, "recapture: row 1 must not be a team total"
    assert other.team_name is None
    assert other.team_side is None


def test_ev_confidence_score_populates_from_wire_confidence():
    """Wire sends ``confidence``; the public attribute stayed ``confidence_score``."""
    for row in _rows("ev_live.json"):
        if (wire := row.get("confidence")) is None:
            continue
        assert EVOpportunity.model_validate(row).confidence_score == pytest.approx(wire)
        break
    else:
        pytest.skip("no row carried `confidence`")


def test_ev_quality_tier_populates():
    for row in _rows("ev_live.json"):
        if (wire := row.get("quality_tier")) is None:
            continue
        assert EVOpportunity.model_validate(row).quality_tier == wire
        break
    else:
        pytest.skip("no row carried `quality_tier`")


# --------------------------------------------------------------------------- #
# The general guard — catches the next one of these, not just these two
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("model", "fixture", "extract"),
    [
        (MiddleSide, "middles_live.json", _sides),
        (EVOpportunity, "ev_live.json", lambda rows: rows),
        # Issue #23 extended fixture validation to these five models. Each
        # previously required fields absent from API responses, causing the
        # corresponding calls to raise ValidationError.
        (Sport, "sports_live.json", lambda rows: rows),
        (League, "leagues_live.json", lambda rows: rows),
        (Sportsbook, "sportsbooks_live.json", lambda rows: rows),
        (OddsLine, "odds_live.json", lambda rows: rows),
        (BestOddsSelection, "odds_best_live.json", lambda rows: rows),
        (LowHoldOpportunity, "low_hold_live.json", lambda rows: rows),
    ],
    ids=[
        "MiddleSide",
        "EVOpportunity",
        "Sport",
        "League",
        "Sportsbook",
        "OddsLine",
        "BestOddsSelection",
        "LowHoldOpportunity",
    ],
)
def test_no_required_field_is_absent_from_the_wire(model, fixture, extract):
    """A required field the wire never sends makes the endpoint unparseable.

    This is the shape of the ``MiddleSide.odds`` bug, stated generally.
    """
    payloads = extract(_rows(fixture))
    required = {n for n, f in model.model_fields.items() if f.is_required()}
    for payload in payloads:
        missing = {
            r
            for r in required
            if r not in payload and not _satisfied_by_alias(model, r, payload)
        }
        assert not missing, (
            f"{model.__name__} requires {sorted(missing)}, absent from a live payload "
            f"— this endpoint cannot be parsed. Wire keys: {sorted(payload)}"
        )


def _satisfied_by_alias(model, field_name: str, payload: dict) -> bool:
    alias = model.model_fields[field_name].validation_alias
    if alias is None:
        return False
    choices = getattr(alias, "choices", None)
    if choices is None:
        return isinstance(alias, str) and alias in payload
    return any(isinstance(c, str) and c in payload for c in choices)


# --------------------------------------------------------------------------- #
# Version declarations are also a wire contract — with the packaging metadata
# --------------------------------------------------------------------------- #


def test_dunder_version_matches_pyproject():
    """``__version__`` and ``pyproject.toml`` are two declarations of one fact.

    Issue #13 updated ``pyproject.toml`` from 0.4.0 to 0.4.1 while leaving
    ``__init__.py`` at 0.4.0. The immutable 0.4.1 sdist therefore reports
    ``sharpapi.__version__ == "0.4.0"``. This test prevents future mismatches.

    Compare the source declarations because ``importlib.metadata`` reflects
    the last installed distribution. Stale editable-install metadata can
    differ from the current source version.
    """
    import sharpapi

    pyproject = (Path(__file__).parents[1] / "pyproject.toml").read_text()
    declared = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert declared, "no version in pyproject.toml"
    assert sharpapi.__version__ == declared.group(1)


async def test_user_agent_names_the_version():
    """It was a second literal, and still said 0.2.5 in 0.4.3."""
    import sharpapi

    expected = f"sharpapi-python/{sharpapi.__version__}"
    with SharpAPI("sk_test") as client:
        assert client._http.headers["User-Agent"] == expected
        assert client.stream.odds()._headers["User-Agent"] == expected
    async with AsyncSharpAPI("sk_test") as async_client:
        assert async_client._http.headers["User-Agent"] == expected


# --------------------------------------------------------------------------- #
# Issue #23 — the reference/odds/account drift a customer hit on 0.4.1
#
# Six calls raised ValidationError against the deployed API. Each test below
# pins one cause; each fails on the pre-fix models.
# --------------------------------------------------------------------------- #


def _payload(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_reference_lists_parse():
    """sports/leagues/sportsbooks .list() — all three raised on every call."""
    for fixture, model in (
        ("sports_live.json", Sport),
        ("leagues_live.json", League),
        ("sportsbooks_live.json", Sportsbook),
    ):
        for row in _rows(fixture):
            model.model_validate(row)


def test_league_name_reads_wire_display_name():
    for row in _rows("leagues_live.json"):
        assert "name" not in row, "wire started sending `name` — revisit the alias"
        assert League.model_validate(row).name == row["display_name"]


def test_sportsbook_name_reads_wire_display_name():
    for row in _rows("sportsbooks_live.json"):
        assert "name" not in row, "wire started sending `name` — revisit the alias"
        assert Sportsbook.model_validate(row).name == row["display_name"]


def test_sportsbook_active_derives_from_status_string():
    """The wire carries availability as ``status: "active"``, not a boolean."""
    for row in _rows("sportsbooks_live.json"):
        assert isinstance(row["status"], str)
        assert Sportsbook.model_validate(row).active is (row["status"] == "active")
    # The branch no live fixture covers: a book that is not active.
    dark = Sportsbook.model_validate({"id": "x", "display_name": "X", "status": "outage"})
    assert dark.active is False
    # An explicit boolean in the payload still wins over the derivation.
    both = Sportsbook.model_validate(
        {"id": "x", "display_name": "X", "status": "outage", "active": True}
    )
    assert both.active is True


def test_odds_probability_populates_from_wire_odds_probability():
    """The wire kept the ``odds_`` prefix on this field and the model did not."""
    for row in _rows("odds_live.json"):
        assert "probability" not in row
        assert OddsLine.model_validate(row).probability == pytest.approx(
            row["odds_probability"]
        )


def test_account_features_is_a_list_of_names():
    """Declared as an object of booleans; the wire sends a flat list."""
    data = _payload("account_live.json")["data"]
    assert isinstance(data["features"], list)
    acct = AccountInfo.model_validate(data)
    assert acct.features == data["features"]
    assert acct.has_feature(data["features"][0])
    assert not acct.has_feature("definitely-not-a-feature")


def test_best_odds_is_not_an_odds_line():
    """/odds/best returns a different row shape; it was typed list[OddsLine]."""
    rows = _rows("odds_best_live.json")
    for row in rows:
        assert "odds_american" not in row, "shape changed — /odds/best now flat?"
        BestOddsSelection.model_validate(row)
    parsed = BestOddsSelection.model_validate(rows[0])
    assert parsed.best_book and parsed.all_books
    assert parsed.best_odds is not None


def test_null_data_parses_as_empty_list():
    """List endpoints send ``"data": null`` — not ``[]`` — when nothing matches.

    ``raw.get("data", [])`` does not defend against this: the default only
    fires when the key is absent, and here it is present and null. This test
    covers filters with no matching events.
    """
    payload = _payload("events_empty_live.json")
    assert payload["data"] is None, "recapture: this fixture must carry a null data"
    assert parse_response(payload, Event).data == []


# --------------------------------------------------------------------------- #
# ``meta.store`` was dropped on the floor
#
# ``ResponseMeta`` declared no ``store`` field and no ``extra`` policy, so
# pydantic's default ``extra="ignore"`` discarded the whole block. Three
# shipped server features were therefore invisible to this SDK:
# ``reason`` (warming / store_empty / no_match), ``event_status`` /
# ``completed_at``, and ``books_without_rows``.
#
# The first two tests pin the block itself. The last two pin the *policy* —
# the class-level bug is that any additive ``meta`` field is silently lost,
# and a server release is the next one already queued up.
#
# ``StoreReadiness`` is imported inside the two tests that need it rather than
# at module scope. Against a pre-fix build that name does not exist, and a
# top-level import would collapse the whole module into one collection error
# instead of the four plain test failures that demonstrate the coverage.
# --------------------------------------------------------------------------- #


def test_meta_store_survives_parsing():
    """The headline: the whole block was discarded by ``model_validate``."""
    payload = _payload("odds_empty_store_live.json")
    wire = payload["meta"]["store"]
    assert payload["data"] == [], "recapture: meta.store is only sent on an empty page"

    meta = parse_response(payload, OddsLine).meta
    assert meta is not None, "recapture: the fixture carries a meta block"
    store = meta.store

    assert store is not None, "meta.store was dropped — the defect this test pins"
    assert store.reason == wire["reason"] == "no_match"
    assert store.generation == wire["generation"] == 1284
    assert store.ready == wire["ready"] is True
    assert store.books == wire["books"] == 42
    assert store.rows == wire["rows"] == 1209324


def test_meta_store_reads_ended_event_signal():
    """a server release: ``event_status`` tells a poller to stop. Synthetic payload.

    The live capture above is a ``no_match`` page, which by contract omits
    these two fields — they appear only when the request filtered on exactly
    one ``event_id`` and that event has ended. Shape taken from
    ``StoreReadiness`` on the API server.
    """
    from sharpapi.models import StoreReadiness  # noqa: PLC0415

    store = StoreReadiness.model_validate(
        {
            "generation": 1284,
            "ready": True,
            "books": 42,
            "rows": 1209324,
            "reason": "no_match",
            "event_status": "final",
            "completed_at": "2026-09-09T22:14:03Z",
        }
    )
    assert store.event_status == "final"
    assert store.completed_at == "2026-09-09T22:14:03Z"


def test_response_meta_keeps_fields_it_does_not_declare():
    """The class-level bug, stated generally: additive ``meta`` keys survive."""
    meta = ResponseMeta.model_validate({"count": 0, "some_future_block": {"a": 1}})

    assert meta.count == 0
    assert meta.model_extra == {"some_future_block": {"a": 1}}


def test_store_readiness_keeps_fields_it_does_not_declare():
    """the server's ``books_without_rows`` reaches callers before it is typed.

    That field is still an open PR on the server, so its name and shape can
    change in review and this SDK does not declare it. It must not be lost in
    the meantime — which is the whole point of the ``extra`` policy.
    """
    from sharpapi.models import StoreReadiness  # noqa: PLC0415

    store = StoreReadiness.model_validate(
        {"reason": "store_empty", "books_without_rows": ["pinnacle", "fanduel"]}
    )

    assert store.reason == "store_empty"
    assert store.model_extra == {"books_without_rows": ["pinnacle", "fanduel"]}


def test_low_hold_side_reads_flat_fields():
    side = {
        "books": ["bookA"],
        "deep_link": "https://example.com/bet",
        "external_event_id": "e1",
        "fair_probability": 0.5,
        "line": 2.5,
        "market_id": "m1",
        "odds_american": -110,
        "odds_decimal": 1.91,
        "odds_probability": 0.52,
        "selection": "over",
        "selection_id": "s1",
    }
    from sharpapi.models import LowHoldSide

    parsed = LowHoldSide.model_validate(side)
    assert parsed.odds_american == -110
    assert parsed.odds_decimal == 1.91
    assert parsed.fair_probability == 0.5
    assert parsed.deep_link == "https://example.com/bet"


# The four last_trade_* keys exactly as the API serializes them for a Smarkets
# trade at 12.2% (the server's own serialization test uses these values). Live
# fixtures carry none of them yet, so the row is a captured row plus the print.
_LAST_TRADE_PRINT = {
    "last_trade_american": 720,
    "last_trade_decimal": 8.2,
    "last_trade_probability": 0.122,
    "last_trade_at": "2026-11-15T18:42:07Z",
}


def test_odds_line_reads_the_exchange_last_trade_print():
    row = {**_rows("odds_live.json")[0], "sportsbook": "smarkets", **_LAST_TRADE_PRINT}
    parsed = parse_response({"data": [row]}, OddsLine).data[0]

    assert parsed.last_trade_american == 720
    assert type(parsed.last_trade_american) is int
    assert parsed.last_trade_decimal == 8.2
    assert parsed.last_trade_probability == 0.122
    assert parsed.last_trade_at == "2026-11-15T18:42:07Z"


def test_odds_line_without_a_trade_print_reads_none_for_all_four():
    row = _rows("odds_live.json")[0]
    assert not [k for k in row if k.startswith("last_trade")]

    parsed = OddsLine.model_validate(row)

    assert [getattr(parsed, k) for k in _LAST_TRADE_PRINT] == [None] * 4


# --------------------------------------------------------------------------- #
# Sportsbook rows, read through client.sportsbooks.list() as a customer does
# --------------------------------------------------------------------------- #


def _answering(payload: dict) -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: httpx.Response(200, json=payload))


def _books(payload: dict) -> dict[str, Sportsbook]:
    """``client.sportsbooks.list()`` against ``payload``, keyed by book id."""
    client = SharpAPI("sk_test")
    client._http = httpx.Client(base_url=client._http.base_url, transport=_answering(payload))
    return {book.id: book for book in client.sportsbooks.list().data}


def test_sportsbooks_list_declares_every_live_key():
    """Every key on every captured row lands on a declared field, none in extras."""
    payload = _payload("sportsbooks_live.json")
    books = _books(payload)
    assert set(books) == {row["id"] for row in payload["data"]}
    for book in books.values():
        assert book.model_extra == {}, f"{book.id}: undeclared wire keys {book.model_extra}"


def test_sportsbooks_list_types_the_new_fields():
    payload = _payload("sportsbooks_live.json")
    books = _books(payload)
    for row in payload["data"]:
        book = books[row["id"]]
        assert type(book.is_pickem) is bool
        assert type(book.currently_serving) is bool
        assert isinstance(book.pricing_model, str)
        assert book.has_limits is None or type(book.has_limits) is bool
        assert book.idle_reason is None or isinstance(book.idle_reason, str)
        for key in ("pricing_model", "is_pickem", "has_limits", "currently_serving", "idle_reason"):
            assert getattr(book, key) == row[key], f"{book.id}.{key}"


# No book had a feed gap when the fixture was captured, so the feed-gap row is
# the captured draftkings_predictions row with the gap it reported in an earlier
# capture (2026-11-21): these keys, with these values.
_FEED_GAP = {
    "event_count": 0,
    "last_update": None,
    "has_limits": None,
    "currently_serving": False,
    "idle_reason": "feed_gap",
    "outage": {"extended": True, "unobserved_since": "2026-11-16T20:05:06Z", "threshold_hours": 24},
}


def _with_feed_gap(payload: dict) -> dict:
    """``payload`` with the draftkings_predictions row given ``_FEED_GAP``."""
    ids = [row["id"] for row in payload["data"]]
    assert "draftkings_predictions" in ids, "recapture: keep the draftkings_predictions row"
    rows = [
        {**row, **_FEED_GAP} if row["id"] == "draftkings_predictions" else row
        for row in payload["data"]
    ]
    return {**payload, "data": rows}


def test_sportsbooks_list_lay_paused_and_feed_gap_rows():
    payload = _with_feed_gap(_payload("sportsbooks_live.json"))
    books = _books(payload)
    wire = {row["id"]: row for row in payload["data"]}

    assert books["betonline"].pricing_model == "back"
    assert books["betonline"].has_limits is False
    assert books["smarkets_lay"].pricing_model == "lay"
    assert books["draftkings_pick2"].is_pickem is True

    paused = books["betfair_lay"]
    assert paused.pricing_model == "lay"
    assert paused.idle_reason == "paused"
    assert paused.currently_serving is False
    assert paused.has_limits is None, "recapture: this row must carry has_limits: null"
    assert paused.outage is None

    gap = books["draftkings_predictions"]
    assert gap.idle_reason == "feed_gap"
    assert isinstance(gap.outage, SportsbookOutage), "recapture: need a row with an outage"
    raw = wire["draftkings_predictions"]["outage"]
    assert gap.outage.extended is raw["extended"]
    assert gap.outage.unobserved_since == raw["unobserved_since"]
    assert gap.outage.threshold_hours == raw["threshold_hours"]
    assert type(gap.outage.threshold_hours) is int
    assert gap.outage.model_extra == {}


async def test_async_sportsbooks_list_reads_the_outage_block():
    client = AsyncSharpAPI("sk_test")
    client._http = httpx.AsyncClient(
        base_url=client._http.base_url,
        transport=_answering(_with_feed_gap(_payload("sportsbooks_live.json"))),
    )
    books = (await client.sportsbooks.list()).data
    gaps = [book for book in books if book.idle_reason == "feed_gap"]
    assert gaps and all(isinstance(book.outage, SportsbookOutage) for book in gaps)
    assert {book.pricing_model for book in books} == {"back", "lay"}


@pytest.mark.parametrize(
    ("status", "active"), [("active", True), ("inactive", False), ("coming_soon", False)]
)
def test_sportsbook_active_for_each_live_status(status, active):
    book = Sportsbook.model_validate({"id": "x", "display_name": "X", "status": status})
    assert book.active is active


# ``logo`` is on every row: a link to the book's logo, or null when the book has
# none yet.


def test_sportsbooks_list_reads_the_captured_logo_links():
    payload = _payload("sportsbooks_live.json")
    assert not [row["id"] for row in payload["data"] if "logo" not in row]
    books = _books(payload)
    for row in payload["data"]:
        book = books[row["id"]]
        assert isinstance(book.logo, str), book.id
        assert book.logo == row["logo"]


def test_sportsbooks_list_reads_a_null_logo_as_none():
    # No captured row has a null logo, so this row is a captured row with the
    # key set to null.
    row = {**_rows("sportsbooks_live.json")[0], "logo": None}
    (book,) = _books({"data": [row]}).values()
    assert book.logo is None
    assert book.model_extra == {}
