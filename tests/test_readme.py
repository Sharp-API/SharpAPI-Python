"""Every Python example in the README runs, against the recorded answers."""

import json
import re
from pathlib import Path

import httpx
import respx
from conftest import EVENT_ID, recorded

import sharpapi
from sharpapi import SharpAPI

README = Path(__file__).parents[1] / "README.md"


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def test_every_readme_example_runs(monkeypatch, capsys, caplog, api):
    # "abc123" stands for the ID of an event.
    text = README.read_text(encoding="utf-8").replace("abc123", EVENT_ID)
    examples = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    assert len(examples) >= 10
    monkeypatch.setattr(sharpapi, "SharpAPI", lambda key: api.connect(SharpAPI(key)))
    # The last event ends the stream, so connect() returns.
    stream = (
        _event("ev:detected", {"opportunities": recorded("ev")["data"]})
        + _event("arb:detected", {"opportunities": recorded("arbitrage")["data"]})
        + _event("displaced", {"code": "too_many_streams", "reconnect": False})
    )
    names: dict = {}
    with respx.mock as router:
        router.get("https://api.sharpapi.io/api/v1/stream").mock(
            side_effect=lambda request: httpx.Response(200, text=stream)
        )
        for example in examples:
            exec(compile(example, "README.md", "exec"), names)

    # An error in a stream handler is logged, not raised.
    assert not [record for record in caplog.records if record.exc_info]
    printed = capsys.readouterr().out
    ev, arb = recorded("ev")["data"][0], recorded("arbitrage")["data"][0]
    best = recorded("odds_best")["data"][0]
    batched = recorded("odds_batch")["data"]["events"][0]
    for line in (
        f"+{ev['ev_percentage']:.1f}% EV on {ev['selection']} @ {ev['sportsbook']}\n",
        f"  Kelly: {ev['kelly_percent']:.1f}% of bankroll\n",
        f"{best['event_name']}: {best['selection']} -109 @ betparx\n",
        "Memphis Grizzlies: -221 @ betfair_lay\n",
        f"{batched['event_name']} {len(batched['odds'])}\n",
        f"+EV: {ev['selection']} {ev['ev_percentage']}% @ {ev['sportsbook']}\n",
        f"Arb: {arb['profit_percent']}%: {arb['event_name']}\n",
    ):
        assert line in printed
