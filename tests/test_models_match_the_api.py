"""The models name every field that the API documents and sends.

``fixtures/documented_fields.json`` lists, per model, the fields that the published
API definition or the reference page of the endpoint names. A field that is documented
for a row but that no answer carries is left out of it.
"""

import json
from pathlib import Path

import pytest
from conftest import EVENT_ID, FINAL_ID, RecordedAPI, recorded
from pydantic import AliasChoices, BaseModel

import sharpapi
from sharpapi import SharpAPI, models

FIELDS = Path(__file__).parent / "fixtures" / "documented_fields.json"
DOCUMENTED: dict[str, list[str]] = json.loads(FIELDS.read_text(encoding="utf-8"))

# Every read call with a recorded answer. ``odds.get(group_by="event")`` is the last one.
READ_CALLS = {
    "odds": lambda c: c.odds.get(),
    "odds_best": lambda c: c.odds.best(),
    "odds_comparison": lambda c: c.odds.comparison(EVENT_ID),
    "odds_batch": lambda c: c.odds.batch([EVENT_ID]),
    "odds_closing": lambda c: c.odds.closing(EVENT_ID),
    "ev": lambda c: c.ev.get(),
    "arbitrage": lambda c: c.arbitrage.get(),
    "middles": lambda c: c.middles.get(),
    "low_hold": lambda c: c.low_hold.get(),
    "gamestate": lambda c: c.gamestate.get(),
    "sports": lambda c: c.sports.list(),
    "leagues": lambda c: c.leagues.list(),
    "sportsbooks": lambda c: c.sportsbooks.list(),
    "events": lambda c: c.events.list(),
    "event": lambda c: c.events.get(EVENT_ID),
    "event_final": lambda c: c.events.get(FINAL_ID),
    "event_markets": lambda c: c.events.markets(EVENT_ID),
    "account": lambda c: c.account.me(),
    "odds_by_event": lambda c: c.odds.get(group_by="event"),
}


def _readable(model: type[BaseModel]) -> set[str]:
    """Every name under which the model takes or gives a value."""
    names = {name for name in dir(model) if isinstance(getattr(model, name, None), property)}
    for name, field in model.model_fields.items():
        alias = field.validation_alias
        choices = alias.choices if isinstance(alias, AliasChoices) else [alias]
        names |= {name, *(choice for choice in choices if isinstance(choice, str))}
    return names


@pytest.mark.parametrize("name", DOCUMENTED)
def test_every_documented_field_is_declared(name):
    missing = set(DOCUMENTED[name]) - _readable(getattr(models, name))
    assert not missing, f"{name} does not declare {sorted(missing)}"


def _models_in(value: object):
    if isinstance(value, BaseModel):
        yield value
        value = [getattr(value, name) for name in type(value).model_fields]
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _models_in(item)


@pytest.mark.parametrize("name", READ_CALLS)
def test_every_recorded_key_has_a_declared_field(name):
    """The call parses, and nothing in the answer is left to the undeclared extras."""
    result = READ_CALLS[name](RecordedAPI().connect(SharpAPI("sk_test")))
    found = list(_models_in(result))
    assert found
    extras = {(type(model).__name__, key) for model in found for key in model.model_extra or {}}
    assert not extras


# --------------------------------------------------------------------------- #
# A field that the API adds before the SDK knows it
# --------------------------------------------------------------------------- #

ROWS = {
    "OddsLine": ("odds", lambda data: data[0]),
    "EventOdds": ("odds_by_event", lambda data: data[0]),
    "OddsComparisonRow": ("odds_comparison", lambda data: data[0]),
    "BestOddsSelection": ("odds_best", lambda data: data[0]),
    "EVOpportunity": ("ev", lambda data: data[0]),
    "ArbitrageOpportunity": ("arbitrage", lambda data: data[0]),
    "ArbitrageLeg": ("arbitrage", lambda data: data[0]["legs"][0]),
    "MiddleOpportunity": ("middles", lambda data: data[0]),
    "MiddleSide": ("middles", lambda data: data[0]["side1"]),
    "LowHoldOpportunity": ("low_hold", lambda data: data[0]),
    "LowHoldSide": ("low_hold", lambda data: data[0]["side1"]),
    "Event": ("events", lambda data: data[0]),
    "EventDetail": ("event", lambda data: data),
    "Market": ("event_markets", lambda data: data[0]),
    "ClosingSnapshot": ("odds_closing", lambda data: data),
    "ClosingOddsLine": ("odds_closing", lambda data: data["books"]["pinnacle"]["odds"][0]),
}


@pytest.mark.parametrize("name", ROWS)
def test_a_field_added_later_is_kept(name):
    answer, pick = ROWS[name]
    row = {**pick(recorded(answer)["data"]), "added_later": {"a": 1}}
    parsed = getattr(sharpapi, name).model_validate(row)
    assert parsed.added_later == {"a": 1}
    assert parsed.model_dump()["added_later"] == {"a": 1}


def test_a_new_season_type_does_not_break_the_page(call, api):
    for name, method in (("odds", "odds.get"), ("events", "events.list")):
        answer = recorded(name)
        rows = [{**row, "season_type": "Postseason"} for row in answer["data"]]
        api.answers[name] = {**answer, "data": rows}
        assert {row.season_type for row in call(method).data} == {"Postseason"}
