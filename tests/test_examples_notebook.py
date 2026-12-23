"""Offline regression tests for the starter notebook in examples/best_price.ipynb."""

from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import types
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

NOTEBOOK_PATH = Path(__file__).resolve().parent.parent / "examples" / "best_price.ipynb"


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {"data": []}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict[str, Any]:
        return self._payload


def _load_notebook() -> dict[str, Any]:
    return json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))


def _run_notebook(
    monkeypatch: pytest.MonkeyPatch,
    *,
    api_key: str,
    league: str,
    market: str,
    response: _FakeResponse,
) -> tuple[list[pd.DataFrame], str, dict[str, Any]]:
    nb = _load_notebook()
    code_cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    captured_req: dict[str, Any] = {}

    fake_requests = types.ModuleType("requests")

    def fake_get(
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, Any],
        timeout: int,
    ) -> _FakeResponse:
        captured_req.update({"url": url, "headers": headers, "params": params, "timeout": timeout})
        return response

    fake_requests.get = fake_get  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr("getpass.getpass", lambda *_args, **_kwargs: api_key)

    shown: list[pd.DataFrame] = []
    out = io.StringIO()
    env: dict[str, Any] = {"display": shown.append}

    with contextlib.redirect_stdout(out):
        for src in code_cells:
            src = re.sub(r"^league = .*$", f'league = "{league}"', src, flags=re.M)
            src = re.sub(r"^market = .*$", f'market = "{market}"', src, flags=re.M)
            exec(compile(src, str(NOTEBOOK_PATH), "exec"), env)

    return shown, out.getvalue(), captured_req


def test_notebook_structure_has_no_outputs_or_keys() -> None:
    raw = NOTEBOOK_PATH.read_text(encoding="utf-8")
    assert "sk_live_" not in raw
    assert "sk_test_" not in raw
    nb = json.loads(raw)
    assert nb["nbformat"] == 4
    code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) == 3
    for cell in code_cells:
        assert cell["outputs"] == []
        assert cell["execution_count"] is None


def test_notebook_moneyline_compares_dk_and_fd(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "data": [
            {
                "event_id": "evt_1",
                "home_team": "Boston Celtics",
                "away_team": "New York Knicks",
                "event_start_time": "2026-12-24T00:00:00Z",
                "sportsbook": "draftkings",
                "selection_type": "home",
                "odds_american": -105,
                "line": None,
            },
            {
                "event_id": "evt_1",
                "home_team": "Boston Celtics",
                "away_team": "New York Knicks",
                "event_start_time": "2026-12-24T00:00:00Z",
                "sportsbook": "fanduel",
                "selection_type": "home",
                "odds_american": -110,
                "line": None,
            },
            {
                "event_id": "evt_1",
                "home_team": "Boston Celtics",
                "away_team": "New York Knicks",
                "event_start_time": "2026-12-24T00:00:00Z",
                "sportsbook": "draftkings",
                "selection_type": "away",
                "odds_american": 140,
                "line": None,
            },
            {
                "event_id": "evt_1",
                "home_team": "Boston Celtics",
                "away_team": "New York Knicks",
                "event_start_time": "2026-12-24T00:00:00Z",
                "sportsbook": "fanduel",
                "selection_type": "away",
                "odds_american": 150,
                "line": None,
            },
        ]
    }
    shown, stdout, req = _run_notebook(
        monkeypatch,
        api_key="test_key_placeholder",
        league="NBA",
        market="Moneyline",
        response=_FakeResponse(200, payload),
    )

    assert req["url"] == "https://api.sharpapi.io/api/v1/odds"
    assert req["headers"] == {"X-API-Key": "test_key_placeholder"}
    assert req["params"]["is_main_line"] == "true"
    assert req["params"]["is_live"] == "false"
    assert len(shown) == 1
    df = shown[0]
    assert list(df["Better price"]) == ["DraftKings", "FanDuel"]
    assert "DraftKings line" not in df.columns
    assert "60 seconds behind" in stdout


def test_notebook_spread_flags_different_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "data": [
            {
                "event_id": "evt_2",
                "home_team": "Philadelphia Eagles",
                "away_team": "Houston Texans",
                "event_start_time": "2026-12-25T01:15:00Z",
                "sportsbook": "draftkings",
                "selection_type": "home",
                "odds_american": -110,
                "line": -6.5,
            },
            {
                "event_id": "evt_2",
                "home_team": "Philadelphia Eagles",
                "away_team": "Houston Texans",
                "event_start_time": "2026-12-25T01:15:00Z",
                "sportsbook": "fanduel",
                "selection_type": "home",
                "odds_american": -105,
                "line": -7.0,
            },
        ]
    }
    shown, _stdout, _req = _run_notebook(
        monkeypatch,
        api_key="test_key_placeholder",
        league="NFL",
        market="Spread",
        response=_FakeResponse(200, payload),
    )

    assert len(shown) == 1
    df = shown[0]
    assert list(df["Better price"]) == ["Different lines"]
    assert list(df["DraftKings line"]) == [-6.5]
    assert list(df["FanDuel line"]) == [-7.0]


def test_notebook_handles_single_book_only_without_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "data": [
            {
                "event_id": "evt_3",
                "home_team": "Boston Celtics",
                "away_team": "New York Knicks",
                "event_start_time": "2026-12-24T00:00:00Z",
                "sportsbook": "draftkings",
                "selection_type": "home",
                "odds_american": -110,
                "line": None,
            },
        ]
    }
    shown, stdout, _req = _run_notebook(
        monkeypatch,
        api_key="test_key_placeholder",
        league="NBA",
        market="Moneyline",
        response=_FakeResponse(200, payload),
    )

    assert shown == []
    assert "both DraftKings and FanDuel" in stdout


@pytest.mark.parametrize(
    ("api_key", "status_code", "expected"),
    [
        ("", 200, "Run step 1 first"),
        ("bad_key", 401, "That key did not work"),
        ("test_key_placeholder", 429, "Too many calls"),
    ],
)
def test_notebook_error_and_empty_key_messages(
    monkeypatch: pytest.MonkeyPatch,
    api_key: str,
    status_code: int,
    expected: str,
) -> None:
    shown, stdout, _req = _run_notebook(
        monkeypatch,
        api_key=api_key,
        league="NBA",
        market="Moneyline",
        response=_FakeResponse(status_code),
    )
    assert shown == []
    assert expected in stdout
