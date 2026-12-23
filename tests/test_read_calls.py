"""Each read call against a recorded answer: what a caller gets, on both clients."""

import json

import pytest
from conftest import EVENT_ID, FINAL_ID, recorded
from typing_extensions import assert_type

import sharpapi
from sharpapi import SharpAPI, SharpAPIError


def _paths(api) -> list[str]:
    return [request.url.path.removeprefix("/api/v1") for request in api.requests]


# --------------------------------------------------------------------------- #
# get(id): the API has the lists only
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("method", "item_id", "name"),
    [
        ("sports.get", "football", "Football"),
        ("leagues.get", "nfl", "NFL"),
        ("sportsbooks.get", "pinnacle", "Pinnacle"),
    ],
)
def test_get_reads_the_item_from_the_list(call, api, method, item_id, name):
    item = call(method, item_id)
    assert (item.id, item.name) == (item_id, name)
    assert _paths(api) == ["/" + method.removesuffix(".get")]


@pytest.mark.parametrize("kind", ["sport", "league", "sportsbook"])
def test_get_with_an_unknown_id_says_so(call, kind):
    with pytest.raises(SharpAPIError, match=rf"No {kind} with the id 'nope'") as raised:
        call(f"{kind}s.get", "nope")
    assert (raised.value.code, raised.value.status) == ("not_found", 404)
    assert type(raised.value) is SharpAPIError


# --------------------------------------------------------------------------- #
# odds.comparison(), odds.batch(), odds.get(group_by="event"), odds.closing()
# --------------------------------------------------------------------------- #


def test_comparison_has_a_row_per_selection_with_each_price(call, api):
    moneyline, total, prop, alone = call("odds.comparison", EVENT_ID).data
    assert api.requests[0].url.params["event_id"] == EVENT_ID

    assert (moneyline.market_type, moneyline.selection) == ("moneyline", "Memphis Grizzlies")
    assert moneyline.line is None and moneyline.book_holds is None
    best = moneyline.books[0]
    assert (best.sportsbook, best.odds_american, best.odds_decimal) == ("betfair_lay", -221, 1.452)
    assert best.price_updated_at == "2026-12-23T14:48:00.765767Z"

    assert total.line == 201.5
    assert [(hold.sportsbook, hold.hold) for hold in total.book_holds] == [
        ("gemini", -0.03), ("polymarket", 2.44), ("draftkings", 5.31),
    ]
    assert prop.player_name == alone.player_name == "Allen Graves"


def test_batch_has_an_entry_per_event_with_its_odds(call, api):
    batch = call("odds.batch", [EVENT_ID, "nba_pelicans_thunder_2026-12-23_b3", "no_such_event"])
    assert json.loads(api.requests[0].content) == {
        "event_ids": [EVENT_ID, "nba_pelicans_thunder_2026-12-23_b3", "no_such_event"]
    }
    events = {event.event_id: event for event in batch.data.events}
    assert set(events) == {EVENT_ID, "nba_pelicans_thunder_2026-12-23_b3"}
    event = events[EVENT_ID]
    assert event.event_name == "Toronto Raptors @ Memphis Grizzlies"
    assert (event.sport, event.league, event.is_live) == ("basketball", "nba", False)
    assert event.start_time == "2026-12-24T01:00:00Z"
    assert {row.event_id for row in event.odds} == {EVENT_ID}
    assert all(row.odds_american and 0 < row.probability < 1 for row in event.odds)


def test_batch_sends_the_filters_that_are_set(call, api):
    call(
        "odds.batch",
        [EVENT_ID],
        sportsbook="pinnacle",
        market="moneyline",
        market_segment=["full_game", "1st_half"],
        competition_ids=["nba_cup"],
        include_futures=False,
    )
    assert json.loads(api.requests[0].content) == {
        "event_ids": [EVENT_ID],
        "sportsbook": "pinnacle",
        "market": "moneyline",
        "market_segment": "full_game,1st_half",
        "competition_ids": ["nba_cup"],
        "include_futures": False,
    }


def test_batch_without_any_odds_is_empty_and_keeps_the_warning(call, api):
    warning = "include_futures requires the Enterprise plan"
    api.answers["odds_batch"] = {"data": {"events": []}, "warning": warning}
    batch = call("odds.batch", ["no_such_event"])
    assert batch.data.events == []
    assert batch.warning == warning


def test_group_by_event_returns_events_with_their_rows(call, api):
    page = call("odds.get", league="nhl", group_by="event", limit=2)
    assert api.requests[0].url.params["group_by"] == "event"
    first, second = page.data
    assert first.event_name == "Tampa Bay Lightning @ Florida Panthers"
    assert first.start_time == "2026-12-26T23:00:00Z"
    assert [len(event.odds) for event in (first, second)] == [1, 1]
    assert {row.event_id for row in first.odds} == {first.event_id}


@pytest.mark.parametrize("group_by", [None, "sportsbook"])
def test_odds_without_event_groups_stay_odds_lines(call, group_by):
    """The API groups by event only: any other value returns the plain rows."""
    rows = call("odds.get", group_by=group_by).data
    assert rows and all(type(row) is sharpapi.OddsLine for row in rows)


def test_group_by_event_has_its_own_type(client: SharpAPI):
    # The type checker reads these two lines as well.
    assert_type(client.odds.get(group_by="event").data, list[sharpapi.EventOdds])
    assert_type(client.odds.get(league="nba").data, list[sharpapi.OddsLine])


def test_closing_has_the_prices_and_the_capture_of_each_book(call):
    snapshot = call("odds.closing", recorded("odds_closing")["data"]["event_id"])
    assert list(snapshot.books) == ["pinnacle", "draftkings"]
    pinnacle = snapshot.books["pinnacle"]
    assert (pinnacle.capture_trigger, pinnacle.is_final) == ("transition", True)
    assert pinnacle.seconds_before_kickoff == -58
    (price,) = pinnacle.odds
    assert (price.selection, price.line, price.odds_american) == (
        "Liaoning Flying Leopards", -5.5, -121,
    )
    assert snapshot.continuity is None


def test_closing_prices_carry_the_close_probability(call):
    snapshot = call("odds.closing", recorded("odds_closing")["data"]["event_id"])
    (price,) = snapshot.books["pinnacle"].odds
    assert price.closing_probability == pytest.approx(0.5134463797663212)


def test_closing_follows_a_rescheduled_tennis_match(call, api):
    # No recorded answer has a continuity block: this is the documented form of one.
    own = {**recorded("odds_closing")["data"], "event_id": "old_id"}
    api.answers["odds_closing"] = {"data": {
        **own,
        "event_id": "new_id",
        "continuity": {
            "requested_event_id": "old_id",
            "target_event_id": "new_id",
            "path": ["old_id", "new_id"],
            "swapped": False,
            "served_from": "target",
            "original_close": own,
        },
    }}
    continuity = call("odds.closing", "old_id").continuity
    assert (continuity.served_from, continuity.path) == ("target", ["old_id", "new_id"])
    assert continuity.original_close.event_id == "old_id"
    assert continuity.original_close.books["pinnacle"].odds[0].odds_american == -121


# --------------------------------------------------------------------------- #
# +EV and arbitrage
# --------------------------------------------------------------------------- #


def test_a_suspended_row_does_not_break_the_page(call, api):
    # A captured row in the documented form of a suspended one: the edge is null.
    answer = recorded("ev")
    edge = ("ev_percentage", "fair_probability", "no_vig_odds", "kelly_percent", "market_width")
    suspended = {
        **answer["data"][0],
        **dict.fromkeys(edge),
        "is_suspended": True,
        "suspended_since": 1798040000,
    }
    api.answers["ev"] = {**answer, "data": [suspended, *answer["data"][1:]]}
    first, *others = call("ev.get").data
    assert first.is_suspended and [getattr(first, name) for name in edge] == [None] * 5
    assert first.suspended_since == 1798040000
    assert len(others) == 2 and all(row.ev_percentage > 0 for row in others)


def test_arbitrage_legs_carry_the_probability_under_both_names(call):
    for arb, row in zip(call("arbitrage.get").data, recorded("arbitrage")["data"]):
        for leg, sent in zip(arb.legs, row["legs"]):
            assert leg.odds_probability == leg.implied_probability == sent["odds_probability"]
            assert leg.odds_id == sent["odds_id"]


def test_arbitrage_has_no_csv_call(client):
    # The API has no CSV answer: get().to_dataframe().to_csv() writes one.
    assert not hasattr(client.arbitrage, "csv")


def test_middles_list_the_other_books_of_each_side(call):
    first, _ = call("middles.get").data
    assert first.league_label == "NFL"
    assert (first.alt_side1[0].book, first.alt_side1[0].odds) == ("prophetx", 466)
    assert (first.side1.selection_type, first.worst_case_pnl) == ("over", 0.27)


# --------------------------------------------------------------------------- #
# Events and account
# --------------------------------------------------------------------------- #


def test_event_detail_counts_its_books_and_markets(call):
    event = call("events.get", EVENT_ID)
    # Still an Event for code that checks the type.
    assert sharpapi.Event in type(event).__mro__
    book = event.books[0]
    assert (book.id, book.name, book.market_count) == ("draftkings", "DraftKings", 128)
    assert (event.markets[0].type, event.markets[0].selection_count) == ("correct_score", 300)
    assert event.venue_name == "FedExForum"
    assert event.result is None


def test_a_finished_event_has_its_result(call):
    event = call("events.get", FINAL_ID)
    assert (event.status, event.result_access) == ("final", "granted")
    assert (event.result.final_home_score, event.result.final_away_score) == (54, 56)
    assert event.result.winner == "away"


def test_an_unconfirmed_event_has_the_last_score_seen(call, api):
    # The documented form; no recorded event is unconfirmed.
    event = {**recorded("event_final")["data"], "status": "unconfirmed", "result_access": "granted"}
    del event["result"], event["completed_at"]
    event["last_seen"] = {
        "home_score": 97, "away_score": 81, "score_type": "points",
        "game_period": "Q4", "game_clock": "4:59", "seen_at": "2026-12-23T03:10:00Z",
    }
    api.answers["event_final"] = {"data": event}
    seen = call("events.get", FINAL_ID)
    assert (seen.status, seen.result, seen.completed_at) == ("unconfirmed", None, None)
    assert (seen.last_seen.home_score, seen.last_seen.game_clock) == (97, "4:59")


def test_an_event_can_be_postponed(call, api):
    answer = recorded("events")
    api.answers["events"] = {**answer, "data": [{**answer["data"][0], "status": "postponed"}]}
    assert call("events.list").data[0].status == "postponed"


def test_account_limits_are_filled(call):
    account = call("account.me")
    assert account.rate_limit.requests_per_minute == 300
    assert account.limits == account.rate_limit
