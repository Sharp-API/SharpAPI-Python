"""Pydantic models for SharpAPI responses."""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import AliasChoices, BaseModel, Field, model_validator

from ._utils import fill_prices

T = TypeVar("T")

# The price formats that ``odds_format`` takes.
OddsFormat = Literal["american", "decimal", "probability"]

# How the margin is taken out of the sharp book's prices (``devig_method``).
DevigMethod = Literal["power", "multiplicative", "additive", "worst_case", "best_case"]

# Season phase as reported by the API. Omitted by the API when unknown (a
# league without a calendar, a date outside it, or no start time); absent never
# means regular season.
SeasonType = Literal["Preseason", "Regular Season"]


# =============================================================================
# Common
# =============================================================================


class OddsValue(BaseModel):
    """Odds in multiple formats."""

    american: int | float
    decimal: float
    probability: float


class _PriceRow(BaseModel):
    """A row with a price. The API sends it in one format, and the model has all three."""

    @model_validator(mode="before")
    @classmethod
    def _fill_prices(cls, data: Any) -> Any:
        return fill_prices(data) if isinstance(data, dict) else data


# =============================================================================
# Nested reference objects
# =============================================================================
#
# These structured ref objects ship alongside the legacy flat fields on every
# odds row, opportunity row, and reference-list row. All fields are optional
# and additive — clients on older API versions simply receive ``None``.
#
# Wire format uses snake_case (``sport_ref``, ``league_ref``, ``market_ref``,
# ``sportsbook_ref``) which Python attribute names match directly.


class TeamRef(BaseModel):
    """Structured team reference attached to ``home`` / ``away``.

    ``abbreviation`` is only present for ~1500 team-sport entities; absent
    for individual-sport competitors (tennis players, MMA fighters, etc).

    Optional metadata fields (``logo``, ``city``, ``mascot``, ``conference``,
    ``division``) are populated for the majority of major-league teams
    (~93% coverage on ``logo``, similar on the rest). Unmapped rows simply
    leave the field absent rather than emitting null.
    """

    id: str | None = None
    numerical_id: int | None = None
    name: str | None = None
    abbreviation: str | None = None
    logo: str | None = None
    city: str | None = None
    mascot: str | None = None
    conference: str | None = None
    division: str | None = None

    model_config = {"extra": "allow"}


class SportRef(BaseModel):
    """Structured sport reference attached to ``sport_ref``."""

    id: str | None = None
    name: str | None = None
    numerical_id: int | None = None

    model_config = {"extra": "allow"}


class EntityRef(BaseModel):
    """Structured reference for league / market / sportsbook objects.

    Used by ``league_ref``, ``market_ref``, and ``sportsbook_ref`` on
    every odds, opportunity, and reference row.
    """

    id: str | None = None
    label: str | None = None
    numerical_id: int | None = None

    model_config = {"extra": "allow"}


class Pagination(BaseModel):
    """Where a page sits in the full result. Attached at ``APIResponse.pagination``.

    ``has_more`` is the only sign that there is another page. To read it, send
    ``next_cursor`` back as ``cursor=`` when the answer has one, otherwise
    ``next_offset`` as ``offset=``.
    """

    limit: int | None = None
    offset: int | None = None
    has_more: bool = False
    # Number of rows on this page.
    count: int | None = None
    # Size of the full result. Not every endpoint sends it.
    total: int | None = None
    next_offset: int | None = None
    # Opaque. Not every endpoint sends one, so its absence does not mean that
    # this is the last page.
    next_cursor: str | None = None
    # Set when the server adjusted the request, for example a ``limit`` above
    # the maximum or a cursor it does not recognize.
    warning: str | None = None

    model_config = {"extra": "allow"}


class StoreReadiness(BaseModel):
    """Why a page came back empty. Attached at ``meta.store``.

    The server sends this block only when zero rows are returned, because
    ``200`` plus an empty ``data`` list is otherwise indistinguishable between
    "the backing store is mid-swap, retry" and "your filter matched nothing".

    ``reason`` is the field to branch on. It is deliberately typed ``str``
    rather than a closed set, so a value the server adds later does not turn
    every empty page into a ``ValidationError``. Values today:

    - ``warming`` — no refresh cycle has completed yet. Retry.
    - ``store_empty`` — ready, but the instance holds no rows. Retry.
    - ``no_match`` — ready and populated; the query genuinely matched
      nothing. Authoritative, retrying will not help.

    ``event_status`` and ``completed_at`` appear only when the request
    filtered on exactly one ``event_id`` and that event has ended
    (``final``, with the time completion was detected) or has been evicted
    (``gone``). They are the signal to stop polling.

    Mirrors ``StoreReadiness`` in the API server. Every field is optional:
    a diagnostic block must never be the thing that fails to parse.
    """

    generation: int | None = None
    ready: bool | None = None
    books: int | None = None
    rows: int | None = None
    reason: str | None = None
    event_status: str | None = None
    completed_at: str | None = None

    model_config = {"extra": "allow"}


class ResponseMeta(BaseModel):
    """Metadata returned with API responses."""

    # The server extends ``meta`` additively. Pydantic defaults to
    # ``extra="ignore"``, which silently discarded every block this class did
    # not name — ``meta.store`` was dropped for its entire life.
    # Allowing extras means the next additive field reaches callers via
    # ``model_extra`` on the day it ships, before it is typed here.
    model_config = {"extra": "allow"}

    count: int | None = None
    total: int | None = None
    # The API sends paging beside ``data``: read ``APIResponse.pagination``.
    pagination: Pagination | None = None
    #: Empty-result attribution; sent only when ``data`` came back empty.
    store: StoreReadiness | None = None
    # ``odds.get()`` only: the sportsbooks that the request covers (``in_scope``)
    # and the number of rows each one has on this page (``in_page``).
    books: dict[str, Any] | None = None
    updated: str | None = None
    source: str | None = None
    last_update: str | None = None
    data_age_seconds: float | None = None
    filters: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    books_analyzed: int | None = None


class APIResponse(BaseModel, Generic[T]):
    """Standard API response wrapper."""

    success: bool | None = None
    data: T
    # Sent by the list endpoints. ``None`` on an answer that has no pages.
    pagination: Pagination | None = None
    meta: ResponseMeta | None = None
    timestamp: str | None = None
    # Top-level freshness stamp sent by the list endpoints.
    updated_at: str | None = None
    tier: str | None = None
    # Set when the server ignored part of the request, for example
    # ``include_futures`` on a plan that does not include it.
    warning: str | None = None

    def to_dataframe(self, flatten: bool = True):
        """Convert response data to a pandas DataFrame.

        Requires ``pip install sharpapi[pandas]``.

        Args:
            flatten: If True (default), flatten nested objects into
                underscore-joined columns. Nested lists (like ``legs``)
                remain as-is.

        Returns:
            pandas.DataFrame with one row per item in ``data``.
        """
        try:
            import pandas as pd
        except ImportError:
            raise ImportError(
                "pandas is required for to_dataframe(). "
                "Install it with: pip install sharpapi[pandas]"
            ) from None

        data = self.data
        if not data:
            return pd.DataFrame()

        if not isinstance(data, list):
            data = [data]

        rows = []
        for item in data:
            if isinstance(item, BaseModel):
                row = item.model_dump()
            else:
                row = dict(item) if isinstance(item, dict) else {"value": item}

            if flatten:
                row = _flatten_dict(row)
            rows.append(row)

        return pd.DataFrame(rows)


def _flatten_dict(d: dict, parent_key: str = "", sep: str = "_") -> dict:
    """Flatten nested dicts, skip lists."""
    items: list[tuple[str, Any]] = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(_flatten_dict(v, new_key, sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


class GameState(BaseModel):
    """Live game state for a single event, merged across sportsbooks.

    Returned by ``/api/v1/gamestate`` and the ``gamestate`` stream channel.
    Scores are consensus-merged with period-guarded outlier rejection;
    period/clock are picked from the most-advanced book. Not present on
    EV / arb / low-hold opportunity rows — correlate by ``event_id``.

    Which fields are sent depends on the sport; the rest are ``None``. A
    finished game stays for a while with ``status="final"``, and a game that left
    the live feed before its end was seen with ``status="unconfirmed"``: check
    ``status`` before reading the score as a live one.

    ``extra="allow"`` lets fields this model does not name pass through unchanged.
    """

    home_score: int | None = None
    away_score: int | None = None
    game_period: str | None = None
    game_clock: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    sport: str | None = None
    league: str | None = None
    # True on a live game, False on a finished or unconfirmed one.
    is_live: bool | None = None
    primary_book: str | None = None
    book_count: int | None = None
    # Other event ids of this same game. Odds rows can carry any of them.
    aliases: list[str] | None = None
    # ``game_period`` as a number: "Q3" is 3, "T8" and "B8" are both 8.
    period_number: int | None = None
    last_play: str | None = None
    # "home" or "away".
    possession: str | None = None
    server: str | None = None
    is_timeout: bool | None = None
    regulation_periods: int | None = None
    period_length_seconds: int | None = None
    fouls_home: int | None = None
    fouls_away: int | None = None
    # Soccer.
    corners_home: int | None = None
    corners_away: int | None = None
    yellow_cards_home: int | None = None
    yellow_cards_away: int | None = None
    red_cards_home: int | None = None
    red_cards_away: int | None = None
    cards_home: int | None = None
    cards_away: int | None = None
    # Hockey: "home" or "away".
    power_play: str | None = None
    # Tennis and other sports played in sets.
    sets_home: int | None = None
    sets_away: int | None = None
    best_of_sets: int | None = None
    # Points in the current tennis game: {"home": "40", "away": "AD"}.
    game_score: dict[str, Any] | None = None
    win_prob_home: float | None = None
    win_prob_away: float | None = None
    win_prob_book: str | None = None
    win_prob_at: str | None = None
    momentum: float | None = None
    momentum_window_s: int | None = None
    prematch_winprob_home: float | None = None
    prematch_winprob_away: float | None = None
    winprob_dip: float | None = None
    # Baseball.
    hits_home: int | None = None
    hits_away: int | None = None
    errors_home: int | None = None
    errors_away: int | None = None
    home_pitcher: str | None = None
    away_pitcher: str | None = None
    in_play: dict[str, Any] | None = None
    # Cricket.
    wickets_home: int | None = None
    wickets_away: int | None = None
    overs: float | None = None
    batting_team: str | None = None
    # "final" or "unconfirmed"; None on a live game.
    status: str | None = None
    completed_at: str | None = None
    last_seen_at: str | None = None
    # Where the result is: "points" (``home_score`` / ``away_score``) or "sets"
    # (``sets_home`` / ``sets_away``).
    score_type: str | None = None
    # "home", "away" or "draw".
    winner: str | None = None
    stale: bool = False
    aggregator_stale: bool = False

    model_config = {"extra": "allow"}


# =============================================================================
# Odds
# =============================================================================


class OddsLine(_PriceRow):
    """A single odds line from a sportsbook.

    A field the API adds later is kept, and read like any other
    (``line.new_field``), before this model names it.
    """

    # An added field must never be the reason a page stops parsing or a value
    # gets lost, so undeclared keys are kept instead of dropped.
    model_config = {"extra": "allow"}

    id: str
    sportsbook: str
    sportsbook_name: str | None = None
    event_id: str
    # The event's stable UUID, the same on every endpoint.
    event_uuid: str | None = None
    # The sportsbook's own event ID.
    external_event_id: str | None = None
    sport: str
    league: str
    home_team: str
    away_team: str
    market_type: str
    # The market's display name. Sent on ``odds.batch()`` rows only.
    market_label: str | None = None
    # The sportsbook's own description of the market. Only on the catch-all
    # market types ("game_prop", "binary", "player_prop").
    market_name: str | None = None
    # The sportsbook's own market and selection IDs.
    market_id: str | None = None
    selection_id: str | None = None
    # A market ID that is the same in every US state. FanDuel rows only.
    external_market_id: str | None = None
    selection: str
    selection_type: str | None = None
    # Structured side/segment axes. team_side is the raw
    # "home"|"away"|"draw" decomposed out of the compound selection_type vocab;
    # market_segment is the contest slice ("full_game", "1st_half", ...). Both
    # optional + additive — absent on rows that do not have one.
    team_side: str | None = None
    market_segment: str | None = None
    # The team this price is on, e.g. "philadelphia_76ers". Only on rows on a
    # single team (moneyline, spread, team total) whose team is known.
    team_id: str | None = None
    odds_american: int | float
    odds_decimal: float
    # The wire names this third sibling ``odds_probability`` — the ``odds_``
    # prefix it kept on the other two. ``probability`` stays the public
    # attribute; the alias is what makes /odds parseable at all.
    probability: float = Field(
        validation_alias=AliasChoices("odds_probability", "probability")
    )
    line: float | None = None
    # Whether ``line`` is this sportsbook's own main line, or differs from it.
    # Both are False while the main line is not known yet.
    is_main_line: bool | None = None
    is_alternate_line: bool | None = None
    # Shared by the rows that are the sides of one price, within one event,
    # sportsbook, market_type and market_segment.
    grouping_key: str | None = None
    is_player_prop: bool | None = None
    # True when a pre-game price was not updated in time before the start.
    is_stale_pregame_price: bool | None = None
    # The largest bet the row takes: at a sportsbook its maximum bet in USD, on
    # an exchange the money waiting at the best price, in ``size_currency``.
    # None means that no size is published, not zero.
    max_bet: float | None = None
    # Currency of ``max_bet``, ``best_bid_liquidity`` and ``total_liquidity`` on
    # an exchange (ISO 4217).
    size_currency: str | None = None
    # Exchanges only: money waiting at the published price, and in the whole
    # order book for this selection.
    best_bid_liquidity: float | None = None
    total_liquidity: float | None = None
    # Exchanges only: matched volume, in total and in the last 24 hours, and
    # open interest.
    volume: float | None = None
    volume_24h: float | None = None
    open_interest: float | None = None
    # The exchange's own token ID, and, on a book that shows another venue's
    # markets, the exchange the contract is on.
    exchange_token_id: str | None = None
    exchange: str | None = None
    # Polymarket only, once the market has ended.
    polymarket_resolution: str | None = None
    # Exchange last trade print: the price this selection last traded at on
    # the exchange, in the row's three price formats, and when (ISO 8601 UTC).
    # The API sends all four or none; None means no known trade. Exchanges
    # only (Smarkets). last_trade_probability is the exchange's own figure,
    # strictly between 0 and 1; the other two prices are converted from it.
    last_trade_american: int | None = None
    last_trade_decimal: float | None = None
    last_trade_probability: float | None = None
    last_trade_at: str | None = None
    # Deprecated: the API stops sending it on January 20, 2027. Read
    # ``Event.start_time`` instead.
    event_start_time: str | None = None
    # ISO 8601 — when SharpAPI last refreshed this odd through its pipeline
    # (advances every ingest cycle). A feed-freshness / delivery signal,
    # rather than a price-last-changed time.
    timestamp: str | None = None
    # ISO 8601 — when this row's price last changed: a new price, line, live
    # status or suspension, or an order-book / size change. It does not move
    # when an unchanged row is re-read, so it tells a frozen price from a fresh
    # one. None when the API sends no change time.
    price_updated_at: str | None = None
    is_live: bool = False
    # "Preseason" or "Regular Season" today. Typed to accept a later value too,
    # so that a new one does not stop the page from parsing.
    season_type: SeasonType | str | None = None
    # True (default) = market open and bettable; False = market suspended/closed
    # with the price frozen. Absent on the wire
    # is treated as True.
    is_active: bool = True
    deep_link: str | None = None
    player_name: str | None = None
    stat_category: str | None = None
    # MLB only, when the book publishes them.
    home_pitcher: str | None = None
    away_pitcher: str | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None
    market_ref: EntityRef | None = None
    sportsbook_ref: EntityRef | None = None

    @property
    def odds_probability(self) -> float:
        """The API's own name for ``probability``."""
        return self.probability


class EventOdds(BaseModel):
    """One event with its odds rows.

    An entry of ``odds.batch()``, and of ``odds.get(group_by="event")``.
    """

    event_id: str
    event_name: str | None = None
    sport: str | None = None
    league: str | None = None
    start_time: str | None = None
    # Whether any price in ``odds`` is live. For the game's own status, read
    # ``Event.status``.
    is_live: bool = False
    odds: list[OddsLine] = Field(default_factory=list)

    model_config = {"extra": "allow"}


class OddsBatch(BaseModel):
    """The answer of ``odds.batch()``: one entry per requested event that has odds.

    An event without odds (it has ended, it does not exist, or nothing matches
    the filters) is left out of ``events``. The API does not list it anywhere
    else, so compare the ids if you need to know.
    """

    events: list[EventOdds] = Field(default_factory=list)

    model_config = {"extra": "allow"}


# =============================================================================
# Odds Comparison  (GET /odds/comparison)
# =============================================================================


class OddsComparisonBook(BaseModel):
    """One sportsbook's price within ``OddsComparisonRow.books``."""

    sportsbook: str
    odds_american: int | float
    odds_decimal: float
    # When SharpAPI last refreshed the price, and when the price last changed.
    timestamp: str | None = None
    price_updated_at: str | None = None

    model_config = {"extra": "allow"}


class OddsComparisonHold(BaseModel):
    """One sportsbook's hold (%) on the market, in ``OddsComparisonRow.book_holds``."""

    sportsbook: str
    hold: float

    model_config = {"extra": "allow"}


class OddsComparisonRow(BaseModel):
    """One selection of an event, with each sportsbook's price, best price first."""

    market_type: str
    selection: str
    line: float | None = None
    # Player-prop selections only.
    player_name: str | None = None
    books: list[OddsComparisonBook] = Field(default_factory=list)
    # None when no sportsbook also prices the other side.
    book_holds: list[OddsComparisonHold] | None = None

    model_config = {"extra": "allow"}


# =============================================================================
# Best Odds  (GET /odds/best)
# =============================================================================
#
# /odds/best does NOT return OddsLine rows. It returns one row per selection
# with the best price, the consensus price, and every book's quote — a
# different shape entirely. It was typed as ``list[OddsLine]``, so the call
# raised ValidationError on every response.


class BestOddsQuote(_PriceRow):
    """A price block as it appears inside a /odds/best row."""

    american: int | float | None = Field(
        None, validation_alias=AliasChoices("american", "odds_american")
    )
    decimal: float | None = Field(None, validation_alias=AliasChoices("decimal", "odds_decimal"))
    # Not sent on the quotes in ``BestOddsSelection.all_books``.
    probability: float | None = Field(
        None, validation_alias=AliasChoices("probability", "odds_probability")
    )
    # The same value under the API's other name for it.
    odds_probability: float | None = Field(
        None, validation_alias=AliasChoices("odds_probability", "probability")
    )

    model_config = {"populate_by_name": True, "extra": "allow"}


class BestOddsBook(BaseModel):
    """One book's quote within ``BestOddsSelection.all_books``."""

    book: str | None = None
    sportsbook: str | None = None
    odds: BestOddsQuote | None = None
    edge: float | None = None

    model_config = {"extra": "allow"}


class BestOddsSelection(BaseModel):
    """One selection's best price across all books."""

    event_id: str
    event_name: str | None = None
    sport: str | None = None
    league: str | None = None
    market_type: str | None = None
    # Contest slice, such as "full_game" or "1st_half". None when the row has none.
    market_segment: str | None = None
    selection: str | None = None
    selection_type: str | None = None
    # Player prop markets only.
    player_name: str | None = None
    stat_category: str | None = None
    line: float | None = None
    is_main_line: bool | None = None
    best_odds: BestOddsQuote | None = None
    consensus_odds: BestOddsQuote | None = None
    market_hold: float | None = None
    best_book: str | None = None
    all_books: list[BestOddsBook] = Field(default_factory=list)
    timestamp: str | None = None
    # ISO 8601 — when the best book's own price last changed (the book in
    # ``best_book``), not the newest change across books. See
    # ``OddsLine.price_updated_at``.
    price_updated_at: str | None = None

    model_config = {"extra": "allow"}


# =============================================================================
# EV Opportunities
# =============================================================================


class EVOpportunity(_PriceRow):
    """A positive expected value (+EV) opportunity."""

    id: str
    event_id: str | None = Field(
        None, validation_alias=AliasChoices("event_id", "game_id")
    )
    # The API's older name for ``event_id``: always the same value.
    game_id: str | None = None
    event_name: str | None = Field(None, alias="game")
    sport: str
    league: str
    market_type: str | None = Field(None, alias="market")
    selection: str
    # ``selection`` with its line, e.g. "Over 27.5".
    display_selection: str | None = None
    sportsbook: str
    # Every sportsbook that offers this +EV selection.
    sportsbooks: list[str] | None = None
    odds_american: int | float
    odds_decimal: float
    # Implied probability of ``odds_american``, vig included.
    odds_probability: float | None = None
    no_vig_odds: float | None = None
    fair_probability: float | None = Field(
        None, validation_alias=AliasChoices("fair_probability", "true_probability")
    )
    # Fair probability of the other side, from the same calculation. None on
    # markets with more than two sides.
    partner_fair_probability: float | None = None
    # Expected value in percent: 4.2 means 4.2% EV. None on a suspended row
    # (``is_suspended``), where the edge is not known.
    ev_percentage: float | None = Field(
        None, validation_alias=AliasChoices("ev_percentage", "ev_percent")
    )
    # Full-Kelly bet size as a percentage of bankroll: 2.1 means 2.1%.
    kelly_percent: float | None = Field(
        None, validation_alias=AliasChoices("kelly_percent", "kelly_fraction")
    )
    # The wire field is `confidence` (int 0-100). Aliased rather than renamed so
    # the public attribute name is unchanged — before this, `confidence_score`
    # silently read None on every row (#18).
    confidence_score: float | None = Field(
        None, validation_alias=AliasChoices("confidence", "confidence_score")
    )
    quality_tier: str | None = None
    book_count: int | None = None
    market_width: float | None = None
    devig_method: str | None = None
    sharp_book: str | None = Field(
        None, validation_alias=AliasChoices("sharp_book", "devig_book")
    )
    # Number of sharp reference books that priced this market, and how far their
    # fair probabilities are apart, in percentage points.
    cross_ref_count: int | None = None
    cross_ref_dispersion: float | None = None
    # True when only one sharp book priced the line and the market is a part of
    # the game (a half, a quarter, an inning, a set).
    single_sharp_period: bool | None = None
    sharp_odds_american: int | float | None = None
    sharp_odds_decimal: float | None = None
    line: float | None = None
    is_alternate_line: bool | None = None
    home_team: str | None = None
    away_team: str | None = None
    start_time: str | None = None
    is_live: bool = False
    arb_available: bool | None = None
    arb_profit: float | None = None
    is_player_prop: bool = False
    player_name: str | None = None
    # The player's ID, the same at every sportsbook. None when not known.
    player_id: str | None = None
    stat_category: str | None = None
    # Whether the sportsbook has not changed this price for more than 60 minutes
    # (30 seconds when live).
    line_unchanged: bool | None = None
    # Deprecated: read ``line_unchanged``.
    possibly_stale: bool = False
    oldest_odds_age_seconds: float | None = None
    # Estimated seconds until this sportsbook follows the sharp price. None when
    # there is no estimate.
    est_correction_s: float | None = None
    warnings: list[str] = Field(default_factory=list)
    # When this row was last updated, and when the bet was first seen as +EV.
    detected_at: str | None = None
    first_seen_at: str | None = None
    # The sportsbook's own event and selection IDs.
    external_event_id: str | None = None
    selection_id: str | None = None
    # Joins the selections of the same market.
    market_id: str | None = None
    # A market ID that is the same in every US state. FanDuel rows only.
    external_market_id: str | None = None
    # Link to the bet at the sportsbook. None when it gives no link.
    deep_link: str | None = None
    # Structured side/segment axes, additive + optional.
    team_side: str | None = None
    market_segment: str | None = None
    # While the sharp reference is suspended during a live game, the row stays with
    # is_suspended=True and without an edge: ev_percentage, fair_probability,
    # no_vig_odds, kelly_percent and market_width are None, never a stale value.
    # suspended_since is the Unix time in seconds at which the suspension began.
    is_suspended: bool = False
    suspended_since: float | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None
    market_ref: EntityRef | None = None
    sportsbook_ref: EntityRef | None = None

    model_config = {"populate_by_name": True, "extra": "allow"}

    @property
    def confidence(self) -> float | None:
        """The API's own name for ``confidence_score`` (0 to 100)."""
        return self.confidence_score


# =============================================================================
# Arbitrage Opportunities
# =============================================================================


class ArbitrageLeg(_PriceRow):
    """One leg of an arbitrage opportunity."""

    model_config = {"extra": "allow"}

    sportsbook: str
    selection: str
    line: float | None = None
    odds_american: int | float
    odds_decimal: float
    # Implied probability of ``odds_american``, vig included.
    odds_probability: float | None = None
    # The same value under this SDK's older name for it.
    implied_probability: float | None = Field(
        None, validation_alias=AliasChoices("implied_probability", "odds_probability")
    )
    stake_percent: float
    # The largest bet the leg takes: at a sportsbook its maximum bet in USD, on
    # an exchange the money waiting at the best price, in ``size_currency``.
    # None means that no size is published, not zero.
    max_bet: float | None = None
    # Currency of ``max_bet`` on an exchange leg (ISO 4217).
    size_currency: str | None = None
    # ISO 8601 last-refreshed (feed-freshness) timestamp for this leg's odd —
    # see OddsLine.timestamp.
    timestamp: str | None = None
    # ``OddsLine.price_updated_at`` of this leg's price. None when that row is gone.
    price_updated_at: str | None = None
    # ``OddsLine.id`` of this leg's price.
    odds_id: str | None = None
    # Link to the bet at the sportsbook. None when it gives no link.
    deep_link: str | None = None
    # The sportsbook's own IDs.
    external_event_id: str | None = None
    selection_id: str | None = None
    market_id: str | None = None
    # A market ID that is the same in every US state. FanDuel legs only: an
    # empty string on every other sportsbook.
    external_market_id: str | None = None
    # Optional structured book ref on each leg.
    sportsbook_ref: EntityRef | None = None


class ArbitrageOpportunity(BaseModel):
    """A guaranteed-profit arbitrage opportunity."""

    model_config = {"extra": "allow"}

    id: str
    event_id: str | None = None
    event_name: str
    sport: str
    league: str | None = None
    # Display names of the league and the market.
    league_label: str | None = None
    market_type: str
    market_label: str | None = None
    line: float | None = None
    profit_percent: float
    implied_total: float | None = None
    # Always ``profit_percent`` minus 0.2, a flat allowance for costs. Exchange fees
    # are separate: where known, they are already taken out of the odds.
    estimated_net_profit_percent: float | None = None
    start_time: str | None = None
    is_live: bool = False
    is_alternate_line: bool = False
    # Whether a leg's price has not changed for more than 30 seconds (live only).
    line_unchanged: bool | None = None
    # Deprecated: read ``line_unchanged``.
    possibly_stale: bool = False
    oldest_odds_age_seconds: float | None = None
    warnings: list[str] = Field(default_factory=list)
    ev_available: bool | None = None
    ev_percentage: float | None = None
    is_player_prop: bool = False
    player_name: str | None = None
    stat_category: str | None = None
    # Team totals: ``team_name`` is the team whose total this is, None on every
    # other row. ``team_side`` ("home" | "away") is only sent when that team
    # matched one of the event's teams.
    is_team_total: bool = False
    team_name: str | None = None
    team_side: str | None = None
    legs: list[ArbitrageLeg]
    detected_at: str | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None
    market_ref: EntityRef | None = None


# =============================================================================
# Middle Opportunities
# =============================================================================


class MiddleSide(_PriceRow):
    """One side of a middle opportunity.

    Odds are **flat** on the wire — ``odds_american`` / ``odds_decimal`` /
    ``odds_probability`` — the same shape ``EVOpportunity`` uses, not a nested
    ``OddsValue``. This previously declared a required ``odds: OddsValue``, which
    is absent from every real payload, so ``client.middles()`` raised
    ``ValidationError`` on any response carrying a side (#18).
    """

    model_config = {"extra": "allow"}

    book: str
    selection: str
    # "over" or "under" on an over/under middle. None on a spread middle, where
    # ``selection`` names the team.
    selection_type: str | None = None
    line: float
    odds_american: int | float
    odds_decimal: float
    odds_probability: float | None = None
    fair_probability: float | None = None
    stake_percent: float | None = None
    odds_age_seconds: float | None = None
    external_event_id: str | None = None
    market_id: str | None = None
    selection_id: str | None = None
    deep_link: str | None = None


class MiddleAlternate(BaseModel):
    """Another sportsbook with the same line, in ``MiddleOpportunity.alt_side1`` / ``alt_side2``."""

    book: str | None = None
    # American odds.
    odds: int | float | None = None
    # The sportsbook's own IDs.
    selection_id: str | None = None
    market_id: str | None = None
    external_event_id: str | None = None

    model_config = {"extra": "allow"}


class MiddleOpportunity(BaseModel):
    """A middle opportunity where both sides can win."""

    id: str
    event_id: str | None = None
    event_name: str
    sport: str
    league: str | None = None
    # Display names of the league and the market.
    league_label: str | None = None
    market_type: str
    market_label: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    start_time: str | None = None
    side1: MiddleSide | None = None
    side2: MiddleSide | None = None
    # Other sportsbooks with the same line on each side, best price first.
    alt_side1: list[MiddleAlternate] | None = None
    alt_side2: list[MiddleAlternate] | None = None
    middle_size: float | None = None
    middle_numbers: list[int] | None = None
    middle_probability: float | None = None
    expected_value: float | None = None
    roi_percentage: float | None = None
    # Profit or loss per $100 staked when the middle misses. ``worst_case_loss``
    # is the same value, but never above 0.
    worst_case_pnl: float | None = None
    worst_case_loss: float | None = None
    best_case_profit: float | None = None
    break_even_percent: float | None = None
    is_guaranteed_profit: bool = False
    guaranteed_roi: float | None = None
    key_numbers: list[int] | None = None
    key_number_probability: float | None = None
    quality_score: float | None = None
    market_overround: float | None = None
    is_live: bool = False
    is_player_prop: bool = False
    player_name: str | None = None
    stat_category: str | None = None
    # Team totals: ``team_name`` is None on every other row.
    is_team_total: bool | None = None
    team_name: str | None = None
    odds_age_seconds: float | None = None
    warnings: list[str] = Field(default_factory=list)
    detected_at: str | None = None
    # Flat fields (alternative to side1/side2 nesting)
    gap_size: float | None = Field(None, alias="gapSize")
    potential_profit: float | None = Field(None, alias="potentialProfit")
    legs: list[ArbitrageLeg] | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None
    market_ref: EntityRef | None = None

    model_config = {"populate_by_name": True, "extra": "allow"}


# =============================================================================
# Low Hold
# =============================================================================


class LowHoldSide(_PriceRow):
    """One side of a low-hold opportunity."""

    model_config = {"extra": "allow"}

    selection: str
    books: list[str] | None = None
    line: float | None = None
    # Flat on the wire, like ``MiddleSide``.
    odds_american: int | float | None = None
    odds_decimal: float | None = None
    odds_probability: float | None = None
    fair_probability: float | None = None
    # Link to the bet at the first sportsbook in ``books``. None when it gives
    # no link.
    deep_link: str | None = None
    # The same link for each sportsbook in ``books`` that gives one.
    deep_links: dict[str, str] | None = None
    external_event_id: str | None = None
    market_id: str | None = None
    selection_id: str | None = None
    # Deprecated: the API does not send it. Read ``odds_american``.
    odds: OddsValue | None = None


class LowHoldOpportunity(BaseModel):
    """A low-hold (low vig) market."""

    model_config = {"extra": "allow"}

    id: str
    event_id: str | None = None
    event_name: str
    sport: str
    league: str | None = None
    # Display names of the league and the market.
    league_label: str | None = None
    market_type: str
    market_label: str | None = None
    line: float | None = None
    home_team: str | None = None
    away_team: str | None = None
    start_time: str | None = None
    hold_percentage: float
    side1: LowHoldSide | None = None
    side2: LowHoldSide | None = None
    side3: LowHoldSide | None = None
    is_live: bool = False
    is_alternate_line: bool = False
    all_books: list[str] | None = None
    confidence: float | None = None
    odds_age_seconds: float | None = None
    possibly_stale: bool = False
    is_player_prop: bool = False
    player_name: str | None = None
    stat_category: str | None = None
    # Team totals: every market type containing "team_total". The API sends
    # is_team_total and team_name on every row (team_name is None when the row
    # is not a team total). Both sides of a team-total row are team_name's
    # total; a team-total pair whose team cannot be named is not listed.
    # team_side ("home" | "away") says which of home_team / away_team is
    # team_name, and is only sent when the team matched one of the event's teams.
    is_team_total: bool = False
    team_name: str | None = None
    team_side: str | None = None
    detected_at: str | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None
    market_ref: EntityRef | None = None


# =============================================================================
# Reference Data
# =============================================================================


class SportMainMarket(BaseModel):
    """One of a sport's main markets, in ``Sport.main_markets``."""

    id: str
    name: str | None = None
    numerical_id: int | None = None

    model_config = {"extra": "allow"}


class Sport(BaseModel):
    id: str
    name: str
    # Never sent by /sports. It was declared required and made every
    # ``sports.list()`` call raise ValidationError. Optional, so existing
    # readers still type-check — they read ``None`` instead of crashing.
    slug: str | None = None
    # Whether the sport has games with odds right now.
    active: bool | None = None
    event_count: int | None = None
    live_count: int | None = None
    # League ids belonging to this sport — the wire sends bare id strings.
    leagues: list[str] | None = None
    # One to three, moneyline first.
    main_markets: list[SportMainMarket] | None = None
    # Optional integer numerical ID, additive.
    numerical_id: int | None = None

    model_config = {"extra": "allow"}


class League(BaseModel):
    id: str
    # The wire calls this ``display_name``. Aliased rather than renamed so
    # ``league.name`` keeps working for anyone already reading it.
    name: str = Field(validation_alias=AliasChoices("display_name", "name"))
    # Never sent by /leagues — see the note on ``Sport``.
    slug: str | None = None
    # Whether the league has games with odds right now.
    active: bool | None = None
    # The wire sends the sport as ``sport``; ``sport_id`` is the legacy name.
    sport: str | None = None
    sport_id: str | None = None
    country: str | None = None
    # "men", "women" or "mixed", and the region with its short code. None when
    # not known.
    gender: str | None = None
    region: str | None = None
    region_code: str | None = None
    # True for a simulated league (esoccer, ebasketball and similar).
    is_virtual: bool | None = None
    event_count: int | None = None
    live_count: int | None = None
    # Optional integer numerical ID, additive.
    numerical_id: int | None = None

    model_config = {"populate_by_name": True, "extra": "allow"}

    @property
    def display_name(self) -> str:
        """The API's own name for ``name``."""
        return self.name


class SportsbookOutage(BaseModel):
    """How long a sportsbook has had no data. Attached at ``Sportsbook.outage``.

    Sent only on a row whose ``idle_reason`` is ``"feed_gap"``, and only when
    SharpAPI has evidence of when the data stopped; every other row has
    ``outage: null``.

    - ``extended`` — ``True`` once the book has been unobserved for at least
      ``threshold_hours``; ``False`` for a fresh gap.
    - ``unobserved_since`` — UTC time (RFC 3339) from which SharpAPI has seen
      no data for the book. For a book that has never had data, the time
      SharpAPI started watching it.
    - ``threshold_hours`` — hours without data after which ``extended``
      becomes ``True``.

    Every field is optional, as on ``StoreReadiness``: a diagnostic block must
    never be the thing that fails to parse.
    """

    extended: bool | None = None
    unobserved_since: str | None = None
    threshold_hours: int | float | None = None

    model_config = {"extra": "allow"}


class Sportsbook(BaseModel):
    id: str
    # As on ``League``: the wire calls this ``display_name``.
    name: str = Field(validation_alias=AliasChoices("display_name", "name"))
    short_name: str | None = None
    # Never sent by /sportsbooks — see the note on ``Sport``.
    slug: str | None = None
    # The wire carries availability as the STRING ``status`` ("active",
    # "inactive", or "coming_soon" for a book announced but not launched yet),
    # not a boolean. ``active`` is derived from it below so that existing
    # ``book.active`` readers keep working.
    status: str | None = None
    active: bool | None = None
    coming_soon: bool | None = None
    category: str | None = None
    is_sharp: bool | None = None
    has_live_odds: bool | None = None
    has_player_props: bool | None = None
    # Which side of the market the prices are for: "back" on an ordinary book
    # (the price to bet on the selection), "lay" on an exchange's lay side (the
    # price to bet against it, which cannot be compared with back prices). Read
    # any value other than "back" as "not back prices".
    pricing_model: str | None = None
    # True for a daily fantasy pick'em product: its entries are not bets placed
    # at the quoted price, so keep these books apart when comparing prices.
    is_pickem: bool | None = None
    # Whether the book publishes per-selection bet limits (``max_bet`` on odds
    # rows). None when no rows have been observed: that is not False.
    has_limits: bool | None = None
    requires_tier: str | None = None
    # Number of matches (games) the book has odds for right now. Futures
    # markets are not counted.
    event_count: int | None = None
    last_update: str | None = None
    # True when the book is backed by odds data the API is serving right now.
    currently_serving: bool | None = None
    # Why a book with no data has none, when known: "no_demand", "feed_gap" or
    # "paused". None in every other case; do not read it as a fault. More values
    # may be added: treat one you do not recognise as None.
    idle_reason: str | None = None
    # How long a "feed_gap" book has had no data; None on every other row.
    outage: SportsbookOutage | None = None
    # Link to the book's logo, a square PNG; None when the book has no logo
    # yet. The API sends it on every row.
    logo: str | None = None
    regions: list[str] | None = None
    features: list[str] | None = None
    # Optional integer numerical ID, additive.
    numerical_id: int | None = None

    model_config = {"populate_by_name": True, "extra": "allow"}

    @property
    def display_name(self) -> str:
        """The API's own name for ``name``."""
        return self.name

    @model_validator(mode="before")
    @classmethod
    def _derive_active_from_status(cls, data: Any) -> Any:
        """Populate ``active`` from the wire's ``status`` string.

        Only fills the gap — an explicit ``active`` in the payload wins, so
        this cannot mask a future wire change that starts sending both.
        """
        if isinstance(data, dict) and data.get("active") is None:
            status = data.get("status")
            if isinstance(status, str):
                data = {**data, "active": status.lower() == "active"}
        return data


class Team(BaseModel):
    """A team / competitor returned by the ``/teams`` reference endpoint.

    ``abbreviation`` is only present for ~1500 team-sport entities and is
    absent for individual-sport competitors.
    """

    id: str
    name: str | None = None
    sport: str | None = None
    league: str | None = None
    abbreviation: str | None = None
    numerical_id: int | None = None

    model_config = {"extra": "allow"}


class Event(BaseModel):
    """One event, as listed by ``events.list()``.

    A field the API adds later is kept, and read like any other
    (``event.new_field``), before this model names it.
    """

    # See ``OddsLine``: an added field is kept, never dropped.
    model_config = {"extra": "allow"}

    id: str
    # The event's stable UUID, the same on every endpoint.
    uuid: str | None = None
    # Earlier IDs of this event, for example from before its start time changed.
    previous_ids: list[str] | None = None
    # The sportsbooks' own event IDs, keyed by sportsbook.
    external_ids: dict[str, str] | None = None
    sport: str
    league: str
    home_team: str
    away_team: str
    # The sides in the same form as on odds rows. A team that is not known has
    # only a ``name``.
    home_competitors: list[TeamRef] | None = None
    away_competitors: list[TeamRef] | None = None
    # None when it is not known, as on most finished events.
    start_time: str | None = None
    # When the end of the game was seen. Finished events only.
    completed_at: str | None = None
    # When the start time, status, teams or league last changed.
    updated_at: str | None = None
    is_live: bool = False
    # "Preseason" or "Regular Season" today. Typed to accept a later value too,
    # so that a new one does not stop the page from parsing.
    season_type: SeasonType | str | None = None
    # "upcoming", "live", "postponed" or "final"; from ``events.get()`` also
    # "unconfirmed": the game left the live feed before its end was seen.
    status: str | None = None
    # Number of sportsbooks with odds on this event, and with a live price.
    book_count: int | None = None
    live_book_count: int | None = None
    market_count: int | None = None
    # Ids of the sportsbooks, and market types, with odds on this event.
    books: list[str] | None = None
    markets: list[str] | None = None
    game_state: GameState | None = None
    # Each of the following is None when it is not known.
    season_year: str | None = None
    season_week: str | None = None
    venue_name: str | None = None
    venue_location: str | None = None
    venue_neutral: bool | None = None
    home_record: str | None = None
    away_record: str | None = None
    home_seed: int | None = None
    away_seed: int | None = None
    home_rotation_number: int | None = None
    away_rotation_number: int | None = None
    broadcast: str | None = None
    weather: str | None = None
    weather_temp: float | None = None
    # The event this one was moved from, and to.
    rescheduled_from: str | None = None
    rescheduled_to: str | None = None
    # MLB, on an Enterprise key: the probable starting pitchers, and the changes
    # seen so far, oldest first.
    home_starter: str | None = None
    home_starter_id: str | None = None
    away_starter: str | None = None
    away_starter_id: str | None = None
    starter_changes: list[dict[str, Any]] | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None


class EventDetailBook(BaseModel):
    """One sportsbook with odds on the event, in ``EventDetail.books``."""

    id: str
    name: str | None = None
    market_count: int | None = None
    last_update: str | None = None

    model_config = {"extra": "allow"}


class EventDetailMarket(BaseModel):
    """One market of the event, in ``EventDetail.markets``."""

    type: str
    selection_count: int | None = None
    book_count: int | None = None

    model_config = {"extra": "allow"}


class EventResult(BaseModel):
    """Final result of an event, in ``EventDetail.result``."""

    event_id: str | None = None
    sport: str | None = None
    league: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    final_home_score: int | None = None
    final_away_score: int | None = None
    # "home", "away" or "draw".
    winner: str | None = None
    # What the scores count: "points" or "sets".
    score_type: str | None = None
    # Score per period, keyed by period: {"home": 24, "away": 21}.
    period_scores: dict[str, Any] | None = None
    event_completed_at: str | None = None

    model_config = {"extra": "allow"}


class EventLastSeen(BaseModel):
    """The last score seen of an ``unconfirmed`` event. It is not a final score."""

    home_score: int | None = None
    away_score: int | None = None
    score_type: str | None = None
    game_period: str | None = None
    game_clock: str | None = None
    seen_at: str | None = None

    model_config = {"extra": "allow"}


class EventDetail(Event):
    """One event, as returned by ``events.get()``.

    It has everything ``Event`` has, except that ``books`` and ``markets`` hold
    objects with counts here, where the list has plain ids.
    """

    books: list[EventDetailBook] | None = None  # type: ignore[assignment]
    markets: list[EventDetailMarket] | None = None  # type: ignore[assignment]
    # The card or tournament the event belongs to, as text and in URL form.
    event_group: str | None = None
    event_group_slug: str | None = None
    # "fixture", "outright" or "unknown".
    event_type: str | None = None
    # Finished events, on a key with the Game State add-on or the Enterprise
    # plan. ``result_access`` says whether your key gets the score: "granted" or
    # "requires_game_state_addon".
    result: EventResult | None = None
    result_access: str | None = None
    # "confirmed" when the result was confirmed after the game had left the live
    # feed.
    source: str | None = None
    # Sent when ``status`` is "unconfirmed", with the same access as ``result``.
    last_seen: EventLastSeen | None = None


class Market(BaseModel):
    """A market available on an event."""

    model_config = {"extra": "allow"}

    market_type: str
    market_label: str | None = None
    selection_count: int | None = None
    book_count: int | None = None
    books: list[str] | None = None
    # Optional integer numerical ID, additive.
    numerical_id: int | None = None


# =============================================================================
# Closing Snapshot
# =============================================================================


class ClosingOddsLine(BaseModel):
    """A single closing-line odds entry within a closing snapshot."""

    model_config = {"extra": "allow"}

    sportsbook: str
    market_type: str
    # The sportsbook's own market and selection IDs.
    market_id: str | None = None
    selection_id: str | None = None
    # Joins the same selection across sportsbooks.
    canonical_key: str | None = None
    selection: str
    selection_type: str | None = None
    # Structured side/segment axes, additive + optional.
    team_side: str | None = None
    market_segment: str | None = None
    odds_american: int | float
    odds_decimal: float
    line: float | None = None
    # Implied probability with the vig, and without it. No-vig values are None
    # when the other side has no price.
    implied_probability: float | None = None
    no_vig_probability: float | None = None
    # No-vig decimal price at the close.
    fair_close_decimal: float | None = None
    # Fair probability at the close, for closing-line value.
    closing_probability: float | None = None
    # When the captured price was last updated.
    source_updated_at: str | None = None
    player_name: str | None = None
    stat_category: str | None = None
    # Optional structured refs (additive, non-breaking).
    market_ref: EntityRef | None = None
    sportsbook_ref: EntityRef | None = None


class ClosingBook(BaseModel):
    """One sportsbook's closing line, in ``ClosingSnapshot.books``."""

    odds: list[ClosingOddsLine] = Field(default_factory=list)
    captured_at: str | None = None
    # Negative when the line was captured after the scheduled start.
    seconds_before_kickoff: int | None = None
    # What led to the capture: "transition", "kickoff", "disappearance",
    # "evict" or "backfill".
    capture_trigger: str | None = None
    is_final: bool | None = None

    model_config = {"extra": "allow"}


class ClosingContinuity(BaseModel):
    """How a rescheduled tennis match's old ID leads to its new one."""

    requested_event_id: str | None = None
    target_event_id: str | None = None
    path: list[str] | None = None
    # True when home and away are reversed on the new ID.
    swapped: bool | None = None
    # Whose closing line ``ClosingSnapshot.books`` holds: "target" or "requested".
    served_from: str | None = None
    # The requested ID's own closing line, when ``books`` holds the new ID's.
    original_close: ClosingSnapshot | None = None

    model_config = {"extra": "allow"}


class ClosingSnapshot(BaseModel):
    """Closing-line snapshot for an event, keyed by sportsbook.

    ``books`` is empty when no closing line has been captured. The prices of one
    sportsbook are in ``snapshot.books["pinnacle"].odds``.
    """

    model_config = {"extra": "allow"}

    event_id: str
    sport: str | None = None
    league: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    event_start_time: str | None = None
    captured_at: str | None = None
    books: dict[str, ClosingBook] = Field(default_factory=dict)
    # Only when a tennis match's old ID was linked to a later one.
    continuity: ClosingContinuity | None = None
    # Optional structured refs (additive, non-breaking).
    home: TeamRef | None = None
    away: TeamRef | None = None
    sport_ref: SportRef | None = None
    league_ref: EntityRef | None = None


ClosingContinuity.model_rebuild()


# =============================================================================
# Account / Keys
# =============================================================================


class APIKey(BaseModel):
    """An API key managed via the /account/keys endpoints."""

    id: str
    id_masked: str | None = None
    # Present only on create/rotate responses (one-time secret).
    key: str | None = None
    name: str | None = None
    tier: str | None = None
    is_active: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None


# =============================================================================
# Account
# =============================================================================


class AccountLimits(BaseModel):
    requests_per_minute: int | None = None
    max_streams: int | None = None
    odds_delay_seconds: int | None = None
    max_books: int | None = None


class AccountFeatures(BaseModel):
    """Legacy shape of ``AccountInfo.features``.

    The wire moved to a flat list of feature names; this class is retained so
    imports of it keep resolving, but ``AccountInfo.features`` is now a
    ``list[str]``. See ``AccountInfo.has_feature``.
    """

    ev: bool = False
    arbitrage: bool = False
    middles: bool = False
    streaming: bool = False


class AccountStreaming(BaseModel):
    enabled: bool | None = None
    max_connections: int | None = None

    model_config = {"extra": "allow"}


class AccountInfo(BaseModel):
    key: dict[str, Any] | None = None
    key_id: str | None = None
    tier: str | None = None
    rate_limit: AccountLimits | None = None
    # The same block under this SDK's older name for it.
    limits: AccountLimits | None = Field(
        None, validation_alias=AliasChoices("limits", "rate_limit")
    )
    # The wire sends a flat list of enabled feature names, e.g.
    # ``["odds", "ev", "arbitrage"]``. It was declared as an object of
    # booleans, which made every ``account.me()`` call raise.
    features: list[str] = Field(default_factory=list)
    streaming: AccountStreaming | None = None
    add_ons: list[str] | None = None

    model_config = {"extra": "allow"}

    def has_feature(self, name: str) -> bool:
        """Whether ``name`` is enabled, replacing the old ``features.<name>``."""
        return name in self.features


class RateLimitInfo(BaseModel):
    """Rate limit state from response headers."""

    limit: int | None = None
    remaining: int | None = None
    reset: float | None = None
    tier: str | None = None
