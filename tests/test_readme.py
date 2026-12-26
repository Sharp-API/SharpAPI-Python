"""Every Python example in the README runs, against the recorded answers."""

import ast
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


def _section(text: str, heading: str) -> str:
    pattern = rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    assert match, f"Missing README section: ## {heading}"
    return match.group(1)


def _client_method_chain(node: ast.Call) -> str | None:
    parts: list[str] = []
    cur: ast.expr = node.func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name) and cur.id == "client" and parts:
        return ".".join(reversed(parts))
    return None


def test_readme_quick_start_is_free_first_and_bounded():
    text = README.read_text(encoding="utf-8")
    quick_start = _section(text, "Quick Start")
    blocks = re.findall(r"```python\n(.*?)```", quick_start, re.DOTALL)
    assert len(blocks) == 1
    code = blocks[0]

    tree = ast.parse(code, filename="README.md")
    calls = [
        chain
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and (chain := _client_method_chain(node))
    ]
    assert calls, "Quick Start must invoke the SharpAPI client"
    assert calls[0] in {"odds.best", "odds.get"}, (
        f"Quick Start must lead with a Free-tier odds call, got client.{calls[0]}"
    )
    assert "Free+" in code
    assert "Hobby+" in code
    assert "Pro+" in code

    pagination = _section(text, "Pagination")
    assert "limit=200" in pagination


def test_readme_odds_streams_filter_by_market():
    text = README.read_text(encoding="utf-8")
    examples = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    stream_calls = 0
    for example in examples:
        tree = ast.parse(example, filename="README.md")
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            chain = _client_method_chain(node)
            if chain not in {"stream.odds", "stream.all"}:
                continue
            stream_calls += 1
            market_kw = next((kw for kw in node.keywords if kw.arg == "market"), None)
            assert market_kw is not None, f"README client.{chain}() call must pass market="
            assert isinstance(market_kw.value, ast.Constant) and bool(market_kw.value.value), (
                f"README client.{chain}() market= filter must be a non-empty literal"
            )
    assert stream_calls >= 2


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
