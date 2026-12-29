# SharpAPI Python SDK

[![PyPI](https://img.shields.io/pypi/v/sharpapi?color=06b6d4)](https://pypi.org/project/sharpapi/)
[![python](https://img.shields.io/pypi/pyversions/sharpapi?color=06b6d4)](https://pypi.org/project/sharpapi/)
[![license](https://img.shields.io/badge/license-MIT-06b6d4)](LICENSE)
[![docs](https://img.shields.io/badge/docs-docs.sharpapi.io-06b6d4)](https://docs.sharpapi.io)

Official Python client for the [SharpAPI](https://sharpapi.io) real-time sports betting odds API.

Get pre-computed +EV opportunities, arbitrage detection, middles, and live odds from the major US sportsbooks, plus sharp books, exchanges and prediction markets, with Pinnacle as the sharp reference.

## Try in Browser (Google Colab)

Want to see live odds without installing Python locally? Open the interactive starter notebook in Google Colab, paste a free API key, and compare DraftKings and FanDuel prices side by side:

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Sharp-API/SharpAPI-Python/blob/main/examples/best_price.ipynb)

Source: [`examples/best_price.ipynb`](examples/best_price.ipynb).

## Install

```bash
pip install sharpapi
```

## Quick Start

```python
from sharpapi import SharpAPI

client = SharpAPI("sk_live_xxx")

# --- Best odds across books (Free+) ---
# At least one of sport, league or event is required.
odds = client.odds.best(league="nba", market="moneyline")
for line in odds.data:
    print(f"{line.event_name}: {line.selection} {line.best_odds.american} @ {line.best_book}")

# --- Arbitrage opportunities (Hobby+) ---
arbs = client.arbitrage.get(min_profit=1.0)
for arb in arbs.data:
    print(f"{arb.profit_percent:.2f}% profit: {arb.event_name}")
    for leg in arb.legs:
        print(f"  {leg.sportsbook}: {leg.selection} @ {leg.odds_american} ({leg.stake_percent:.1f}%)")

# --- +EV opportunities (Pro+) ---
evs = client.ev.get(min_ev=3.0, sport="basketball")
for opp in evs.data:
    print(f"+{opp.ev_percentage:.1f}% EV on {opp.selection} @ {opp.sportsbook}")
    if opp.kelly_percent:
        print(f"  Kelly: {opp.kelly_percent:.1f}% of bankroll")
```

## Pagination

`odds.get()`, `events.list()` and the opportunity calls return 50 rows by default and at most 200. `pagination` says how to read the next ones:

```python
cursor = None
while True:
    page = client.odds.get(league="nba", market="moneyline", limit=200, cursor=cursor)
    for line in page.data:
        print(line.sportsbook, line.selection, line.odds_american)
    cursor = page.pagination.next_cursor
    if cursor is None:
        break
```

`odds.get()`, `events.list()` and `ev.get()` (in its default order) take a `cursor`. Page the other lists by `offset`:

```python
offset = 0
while offset is not None:
    page = client.arbitrage.get(limit=200, offset=offset)
    for arb in page.data:
        print(arb.event_name, arb.profit_percent)
    offset = page.pagination.next_offset
```

## Odds by Event

```python
# Every sportsbook's price for each selection, best price first
for row in client.odds.comparison(event_id="abc123", market="moneyline").data:
    for price in row.books:
        print(f"{row.selection}: {price.odds_american} @ {price.sportsbook}")

# The odds of several events in one request
batch = client.odds.batch(event_ids=["abc123", "def456"], market="moneyline")
for event in batch.data.events:
    print(event.event_name, len(event.odds))

# The closing line of each sportsbook
closing = client.odds.closing(event_id="abc123")
for sportsbook, line in closing.books.items():
    print(sportsbook, line.captured_at, len(line.odds))
```

## Price Formats

`odds_format` picks the format of the price: `american`, `decimal` or `probability` (0 to 1). The API then sends that one price on each row. From February 1, 2027 it also sends one price when you name no format: the American one. The SDK works out the other two, so a row always has all three:

```python
row = client.odds.get(league="nba", market="moneyline", odds_format="decimal").data[0]
row.odds_decimal      # 1.909, as the API sent it
row.odds_american     # -110
row.odds_probability  # 0.5238
```

The rows of a stream have all three as well.

## Streaming

Real-time SSE streaming for odds updates and opportunity alerts (requires WebSocket add-on):

```python
stream = client.stream.opportunities(league="nba")

@stream.on("ev:detected")
def on_ev(data):
    for opp in data["opportunities"]:
        print(f"+EV: {opp['selection']} {opp['ev_percentage']}% @ {opp['sportsbook']}")

@stream.on("arb:detected")
def on_arb(data):
    for arb in data["opportunities"]:
        print(f"Arb: {arb['profit_percent']}%: {arb['event_name']}")

stream.connect()  # Blocks, processing events
```

Or iterate over events:

```python
for event_type, data in stream.iter_events():
    if event_type == "ev:detected":
        print(data["opportunities"])
```

One API key holds as many streams as your plan allows. When a newer connection takes the place of this one, the stream sends a last event, `displaced`, and ends without reconnecting.

## All Resources

```python
# Odds
client.odds.get(sport="basketball", league="nba", limit=200)
client.odds.best(league="nfl", market="moneyline")
client.odds.comparison(event_id="abc123")
client.odds.batch(event_ids=["abc123", "def456"])
client.odds.closing(event_id="abc123")

# Opportunities
client.ev.get(min_ev=2.0, sportsbook="draftkings")
client.arbitrage.get(min_profit=0.5, sport="football")
client.middles.get(sport="football", min_size=3.0)
client.low_hold.get(max_hold=2.0)

# Reference data
client.sports.list()
client.leagues.list(sport="basketball")
client.sportsbooks.list()
client.events.list(league="nba", live=True)
client.events.get("abc123")

# Account
client.account.me()       # Tier, limits, features
client.account.usage()    # Request counts

# Streaming (start with one league and one market)
client.stream.odds(league="nba", market="moneyline")
client.stream.opportunities(min_ev=3.0)
client.stream.all(league="nba", market="moneyline")
client.stream.event("event_id_here")
```

## Data Quality

Every opportunity response includes staleness metadata to avoid acting on stale odds:

```python
arbs = client.arbitrage.get()
for arb in arbs.data:
    if arb.line_unchanged:
        print(f"  Skipping: a price has not changed for {arb.oldest_odds_age_seconds}s")
        continue
    if "LIVE_HIGH_PROFIT_SUSPICIOUS" in arb.warnings:
        print(f"  Skipping: suspicious live arbitrage opportunity")
        continue
    print(f"Actionable: {arb.profit_percent}%")
```

While the sharp price of a live game is suspended, its +EV rows stay, with `is_suspended=True` and `ev_percentage=None`. `ev.get(min_ev=...)` leaves these rows out.

## Rate Limits

Rate limit info is available after every request:

```python
response = client.odds.get()
print(f"Remaining: {client.rate_limit.remaining}/{client.rate_limit.limit}")
print(f"Tier: {client.rate_limit.tier}")
```

## Error Handling

```python
from sharpapi import (
    SharpAPI,
    AuthenticationError,
    TierRestrictedError,
    RateLimitedError,
)

client = SharpAPI("sk_live_xxx")

try:
    evs = client.ev.get()
except AuthenticationError:
    print("Invalid API key")
except TierRestrictedError as e:
    print(f"Upgrade to {e.required_tier} tier for this feature")
except RateLimitedError as e:
    print(f"Rate limited: retry after {e.retry_after}s")
```

## Odds Conversion Utilities

```python
from sharpapi import american_to_decimal, american_to_probability, decimal_to_american

american_to_decimal(-110)       # 1.909
american_to_decimal(150)        # 2.5
american_to_probability(-110)   # 0.524
decimal_to_american(2.5)        # 150
```

## Requirements

- Python 3.10+
- httpx
- pydantic v2

## Links

- [API Docs](https://docs.sharpapi.io)
- [Dashboard](https://sharpapi.io/dashboard)
- [Discord](https://discord.gg/sharpapi)
