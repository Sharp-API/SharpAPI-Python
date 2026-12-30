# Changelog

All notable changes to the `sharpapi` Python SDK are documented here.

## Unreleased

### Added

- `devig_method` (`"power"`, `"multiplicative"`, `"additive"`, `"worst_case"` or `"best_case"`) on `ev.get()`, on both clients, and on the streams `opportunities()` and `all()`: how the bookmaker's margin is taken out of the sharp book's prices. The API uses `power` when it is not named.

## 0.6.1 — 2026-12-29

### Fixed

- The prices that the SDK works out are rounded as the API rounds them: a tie goes up. American -320 gave 1.312 in decimal, and the API says 1.313. Of all American prices from -100000 to 100000, six had a last digit that was one too low.

## 0.6.0 — 2026-12-29

### Added

- The arbitrage models declare six fields the API sends. `ArbitrageLeg`: `max_bet` and `size_currency` (the largest bet the leg takes) and `price_updated_at`. `ArbitrageOpportunity`: `is_team_total`, `team_name` and `team_side`. They could already be read, as undeclared extras; now an editor and a type checker know them, and a field that is not in the answer reads `None` (`False` for `is_team_total`) instead of raising.
- `odds_format` (`"american"`, `"decimal"` or `"probability"`) on `odds.get()`, `odds.best()`, `odds.batch()`, `ev.get()`, `arbitrage.get()`, `middles.get()`, `low_hold.get()` and on the odds and opportunity streams: the format in which the API sends the price.

### Fixed

- A row with one price no longer raises. The API sends such rows when a request names `odds_format`, and from February 1, 2027 also when it names none: `odds_american` only. The SDK now works out the prices that were not sent, in answers and in stream events, so `odds_american`, `odds_decimal` and `odds_probability` are there as before. Update before that day: earlier versions raise on every odds, +EV, arbitrage and middles row that has no `odds_decimal`.

## 0.5.1 — 2026-12-26

### Changed

- README Quick Start now opens with a Free-tier `odds.best(league="NBA", sportsbook="draftkings", market="moneyline")` call, adds plan labels to paid sections (`+EV` on Pro, Arbitrage on Hobby, Streaming as a paid add-on), sets `limit=200` on `odds.get()` examples, and scopes SSE and WebSocket odds stream examples with `market="moneyline"`.

### Added

- Automated README contract tests checking that the Quick Start stays Free-tier runnable, Python snippets parse cleanly, pagination examples use `limit=200`, and streaming examples pass a `market` filter.

## 0.5.0 — 2026-12-23

### Fixed

- SSE streams now resume after a reconnect instead of starting over. The stream keeps the `id:` of the last event received and sends it back as the `Last-Event-ID` header when `connect()` reconnects, and when `connect()` or `iter_events()` is called again on the same stream. The server then replays the events missed while disconnected. When it cannot (the id is too old, or the filters changed), the `connected` event says `resumed: false` with a `fallback_reason` and a full snapshot follows, ending in `snapshot:complete` with `mode: "full_resync"`: replace what you hold with it. Until now the SDK ignored the `id:` field, so every reconnect received a full snapshot. Events without an id (heartbeats, snapshot rows) leave the stored id unchanged, an empty `id:` clears it, and an event the connection loses before it is complete does not change it.
- Six calls raised on every answer, or on every answer with data. They work now, on both clients:
  - `odds.comparison()` returns `OddsComparisonRow` rows, one per selection: `books` has each sportsbook's price, best price first, and `book_holds` each sportsbook's hold on the market, where the API sends it.
  - `odds.batch()` returns one `OddsBatch`. `response.data.events` has an `EventOdds` per event, with its rows in `odds`. An event without odds is left out, without an error.
  - `odds.get(group_by="event")` returns the same `EventOdds` groups. `limit` then counts events.
  - `sports.get(id)`, `leagues.get(id)` and `sportsbooks.get(id)` read the item from the list, because the API has no address for a single one. An unknown id raises `SharpAPIError` with code `not_found` and status 404.
- `odds.closing()` raised for every event that has a closing line. Each value of `ClosingSnapshot.books` is now a `ClosingBook`: the prices are in `odds`, beside `captured_at`, `seconds_before_kickoff`, `capture_trigger` and `is_final`.
- `ev.get()` raised when a row on the page was suspended, because the API sends `ev_percentage: null` for it. `EVOpportunity.ev_percentage` is now `float | None`: it is `None` when `is_suspended` is `True`.
- `connect()` returns after a `displaced` event with `reconnect: false`, which the server sends when a newer connection on the same API key takes the stream. It used to reconnect at once and take the stream back.
- `iter_events()` no longer yields the server's `retry:` hint as an event named `__retry__`, and it ends after the same `displaced` event.
- `ArbitrageLeg.implied_probability` and `AccountInfo.limits` were always `None`. They now have the values that the API sends as `odds_probability` and `rate_limit`.
- The `User-Agent` header follows `sharpapi.__version__`. It still said `0.2.5`.
- A `season_type` other than `"Preseason"` and `"Regular Season"` no longer stops an odds or events page from parsing.
- Docstrings: `limit` is 1 to 200, not 500, and `sort` has no effect on `odds.get()`. The README examples for `odds.best()`, Kelly and the stream events are corrected.

### Added

- `EventStream.last_event_id`: the id the stream will send as `Last-Event-ID` on its next connect, or `None`.
- `APIResponse.pagination`: `limit`, `offset`, `count`, `total`, `has_more`, `next_offset`, `next_cursor` and `warning`. It was dropped until now, so there was no way to tell that there is another page. `odds.get()`, `events.list()` and `ev.get()` take the cursor back as `cursor=`; the README has a loop.
- `APIResponse.warning`: set when the API ignored part of a request.
- `odds.batch()` takes `sportsbook`, `market`, `market_segment`, `competition_ids` and `include_futures`.
- The models have every field that the API documents and sends. All new fields are optional. Among them: `event_uuid`, `is_main_line`, `is_alternate_line`, `grouping_key`, `team_id`, `max_bet`, `size_currency`, `total_liquidity`, `volume`, `open_interest` and `market_name` on `OddsLine`; `uuid`, `external_ids`, `previous_ids`, `book_count`, `books`, `markets`, `home_competitors`, `away_competitors`, venue, broadcast, weather and records on `Event`; `deep_link`, `display_selection`, `sportsbooks`, `player_id` and `line_unchanged` on `EVOpportunity`; `odds_id`, `line` and `deep_link` on `ArbitrageLeg`; `alt_side1` and `alt_side2` on `MiddleOpportunity`.
- `events.get()` returns an `EventDetail`. It is an `Event` whose `books` and `markets` carry counts, with the final score in `result`.
- Each value can also be read under the API's own name where this SDK has another one: `odds_probability` on `OddsLine` and `BestOddsQuote`, `confidence` on `EVOpportunity`, `display_name` on `League` and `Sportsbook`.

### Changed

- Rows keep the fields that a model does not name, instead of dropping them. A field that the API adds later is readable at once (`line.new_field`). `model_dump()` and `to_dataframe()` therefore have more keys and columns than before, and can get new ones without a new SDK version: select the ones you need by name.
- `Sport.main_markets` is a list of `SportMainMarket` objects. It used to arrive undeclared, as a list of dicts.
- `odds.best()` needs at least one of `sport`, `league` or `event`: the API answers a request without one with a 400. The docstring and the README say so.

### Removed

- `arbitrage.csv()`. The API has no CSV answer, so the call returned the JSON rows. Use `client.arbitrage.get().to_dataframe().to_csv()`.

## 0.4.3 — 2026-11-24

### Added

- `price_updated_at` on `OddsLine` and `BestOddsSelection`: when the row's price last changed (a new price, line, live status or suspension, or an order-book / size change). Unlike `timestamp`, it does not move when an unchanged row is re-read, so it tells a price frozen for hours from one that just moved. On `BestOddsSelection` it is the `best_book`'s own change time. `None` when the API sends no change time.
- `is_team_total`, `team_name` and `team_side` on `LowHoldOpportunity`, the team-total keys the API has sent on every low-hold row since 2026-11-16. `is_team_total` is `True` for every market type containing `team_total`. `team_name` names the team whose total it is, and is `None` on rows that are not team totals. Both sides of a team-total row are that team's total: the API does not list a team-total pair whose team it cannot name. `team_side` is `"home"` or `"away"`, the row's `home_team` or `away_team`, and is `None` when the team did not match one of the event's teams.
- `season_type` (`"Preseason"` or `"Regular Season"`) on `Event` and `OddsLine`, absent when the API does not know it, and a `season_type=` filter on `events.list()`, `odds.get()` and the `stream.odds()` / `stream.all()` options (sync and async client where each exists). WebSocket subscribe does not take it.
- `last_trade_american`, `last_trade_decimal`, `last_trade_probability` and `last_trade_at` on `OddsLine`: the price an exchange selection last traded at, in the row's three price formats, and when. The API sends all four or none; `None` means no known trade. Exchanges only (Smarkets).
- `pricing_model`, `is_pickem`, `has_limits`, `currently_serving`, `idle_reason` and `outage` on `Sportsbook`, fields `sportsbooks.list()` already returned on every row, which until now arrived only as untyped extras. `pricing_model` is `"back"` on an ordinary book and `"lay"` on an exchange's lay side, whose prices cannot be compared with back prices. `is_pickem` is `True` for a daily fantasy pick'em product. `has_limits` says whether the book publishes per-selection bet limits (`max_bet` on odds rows); `None` means no rows have been observed, which is not `False`. `currently_serving` is `True` when the API is serving odds data for the book right now. `idle_reason` is `"no_demand"`, `"feed_gap"`, `"paused"` or `None`. `outage` is the new `SportsbookOutage` model (`extended`, `unobserved_since`, `threshold_hours`): set only on a `feed_gap` row when SharpAPI knows when the data stopped, `None` otherwise. Every new field is optional, so no existing code changes.
- `logo` on `Sportsbook`: a link to the book's logo, a square PNG, or `None` when the book has no logo yet. The API sends it on every row; until now it arrived only as an untyped extra.

### Fixed

- `odds.get()` and `odds.best()` (sync and async) now send the event filter under the
  API's canonical `event_id` query key. They previously sent `event`, a deprecated alias
  whose sunset date has passed, so every SDK call filtering by event came back with
  `Deprecation`, `Sunset` and `Warning: 299` headers. The keyword argument is unchanged —
  it is still `event=` — so no caller needs to change anything.
- The `live` filter is now sent under the API's canonical `is_live` query key, by every
  method that takes it (`odds.get()`, `odds.best()`, `ev.get()`, `arbitrage.get()`,
  `middles.get()`, `low_hold.get()` and `events.list()`, sync and async). It was
  previously sent as `live`, a deprecated alias. The keyword argument is unchanged — it
  is still `live=` — so no caller needs to change anything.

### Security

- SSE authentication now stays in headers, including bearer mode, keeping API keys out of request URLs, HTTP logs, and exception traces. Stream filters and event identifiers are URL-encoded.
- Package publishing requires approval through the protected release environment.

### Fixed — `meta.store` reached callers as nothing at all

- `ResponseMeta` now declares `store`, typed as the new `StoreReadiness` model.
  It was previously undeclared, and because the class did not allow extra
  fields, pydantic discarded the whole block during parsing. Two shipped
  server features were therefore invisible to this SDK: the `reason`
  (`warming` / `store_empty` / `no_match`) that distinguishes "the backing
  store is swapping, retry" from "your filter matched nothing", and the
  `event_status` / `completed_at` pair that says an event has ended and
  polling should stop. A third — the in-scope books currently holding zero
  rows — is still in flight server-side; it will surface through
  `model_extra` the day it ships, and can be typed here afterwards.
- `ResponseMeta` and `StoreReadiness` now allow undeclared fields, reachable
  via `model_extra`. `meta` is extended additively by the API, and the bug
  above was the general case of that, not a one-off omission.
- Purely additive. `store` is `None` on every non-empty page, which is every
  response that carried rows before this change.

## 0.4.1 — 2026-06-02

### Added — structured `team_side` + `market_segment`

- `OddsLine`, `EVOpportunity`, and `ClosingOddsLine` gain two optional fields:
  - `team_side` — the raw structured side (`"home"` | `"away"` | `"draw"`)
    decomposed out of the compound `selection_type` vocabulary. Prefer this over
    parsing compound prefixes like `"home_over"`.
  - `market_segment` — the canonical contest slice (`"full_game"`, `"1st_half"`,
    `"1st_5_innings"`, ...).
- Both are additive and default to `None`; existing code is unaffected. The API
  continues to emit the compound `selection_type` for back-compat.

## 0.4.0 — 2026-06-02

### Changed

- `OddsLine.timestamp` / `ArbitrageLeg.timestamp` documented as the **delivery /
  last-refreshed** feed-freshness timestamp (advances every ingest cycle),
  rather than a price-last-changed time. The API now
  populates this field (previously always `null`). The removed
  `odds_changed_at` / `last_seen_at` / `wire_received_at` were never modeled by
  this SDK, so no model change is needed.

### Added

- `OddsLine.is_active` (bool, default `True`). `False` indicates the market is
  suspended/closed with the price frozen, exposed as a queryable field.
  Absent on the wire is treated as `True`.

### Backward compatibility

- Additive optional field with a `True` default — existing code is unaffected,
  and older API servers that omit the key parse as active.

## 0.3.2 — 2026-05-07

### Changed

- Update `Repository` and `Changelog` URLs in package metadata to use the
  canonical `SharpAPI-Python` repo name (was lowercase `sharpapi-python`,
  redirected by GitHub but worth making canonical on PyPI). Metadata-only
  release; no code changes.

## 0.3.1 — 2026-05-06

### Added — TeamRef metadata

`TeamRef` now exposes five additional optional fields:

- `logo` — full CDN URL. ~93% of teams are populated.
- `city` — e.g. `"Arizona"` for the Diamondbacks.
- `mascot` — e.g. `"Diamondbacks"`.
- `conference` — e.g. `"NL"`, `"AFC"`, `"Western"`.
- `division` — e.g. `"West Division"`, `"NL East"`, `"Pacific Division"`.

All five default to `None` and are additive — existing 0.3.0 code keeps
working unchanged.

## 0.3.0 — 2026-05-06

### Added — nested refs

Every odds row, opportunity row, and reference-list row may now carry
optional structured reference objects alongside the existing flat fields.
All new fields are **optional and additive** — clients on older API
versions (or talking to older API servers) see `None` and behave
identically.

New models:

- `TeamRef` — `id`, `numerical_id`, `name`, `abbreviation` (latter only on
  team-sport competitors)
- `SportRef` — `id`, `name`, `numerical_id`
- `EntityRef` — `id`, `label`, `numerical_id` (used for league / market /
  sportsbook refs)

New optional fields:

- `OddsLine`, `EVOpportunity`, `ArbitrageOpportunity`, `MiddleOpportunity`,
  `LowHoldOpportunity` — all gain `home`, `away`, `sport_ref`, `league_ref`,
  `market_ref`, `sportsbook_ref` (legs / opps without a single book skip
  `sportsbook_ref`).
- `ArbitrageLeg` — gains `sportsbook_ref`.
- `ClosingOddsLine` — gains `market_ref`, `sportsbook_ref`.
- `ClosingSnapshot` — gains `home`, `away`, `sport_ref`, `league_ref`.
- `Sport`, `League`, `Sportsbook`, `Market` — gain `numerical_id`.
- `Event` — gains `home`, `away`, `sport_ref`, `league_ref`.

New reference model:

- `Team` — for the `/teams` reference endpoint, includes optional
  `abbreviation` and `numerical_id`.

### Backward compatibility

No existing field was renamed, retyped, or removed. Code that does not
reference the new attributes continues to work without changes.
