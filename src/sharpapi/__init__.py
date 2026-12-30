"""SharpAPI Python SDK — Real-time sports betting odds, +EV, and arbitrage detection.

Example::

    from sharpapi import SharpAPI

    client = SharpAPI("sk_live_xxx")

    # Arbitrage opportunities
    arbs = client.arbitrage.get(min_profit=1.0)
    for arb in arbs.data:
        print(f"{arb.profit_percent}% — {arb.event_name}")

    # +EV opportunities
    evs = client.ev.get(min_ev=3.0, league="nba")
    for opp in evs.data:
        print(f"+{opp.ev_percentage}% on {opp.selection} @ {opp.sportsbook}")
"""

from ._utils import american_to_decimal, american_to_probability, decimal_to_american
from ._version import __version__ as __version__
from .async_client import AsyncSharpAPI
from .client import SharpAPI
from .exceptions import (
    ERROR_CODE_DESCRIPTIONS,
    ERROR_CODE_TO_EXCEPTION,
    AuthenticationError,
    RateLimitedError,
    SharpAPIError,
    StreamError,
    TierRestrictedError,
    ValidationError,
)
from .models import (
    AccountInfo,
    AccountStreaming,
    APIKey,
    APIResponse,
    ArbitrageLeg,
    ArbitrageOpportunity,
    BestOddsBook,
    BestOddsQuote,
    BestOddsSelection,
    ClosingBook,
    ClosingContinuity,
    ClosingOddsLine,
    ClosingSnapshot,
    DevigMethod,
    EntityRef,
    Event,
    EventDetail,
    EventDetailBook,
    EventDetailMarket,
    EventLastSeen,
    EventOdds,
    EventResult,
    EVOpportunity,
    GameState,
    League,
    LowHoldOpportunity,
    LowHoldSide,
    Market,
    MiddleAlternate,
    MiddleOpportunity,
    MiddleSide,
    OddsBatch,
    OddsComparisonBook,
    OddsComparisonHold,
    OddsComparisonRow,
    OddsFormat,
    OddsLine,
    OddsValue,
    Pagination,
    RateLimitInfo,
    ResponseMeta,
    SeasonType,
    Sport,
    SportMainMarket,
    SportRef,
    Sportsbook,
    SportsbookOutage,
    StoreReadiness,
    Team,
    TeamRef,
)
from .streaming import EventStream

__all__ = [
    # Clients
    "SharpAPI",
    "AsyncSharpAPI",
    # Models
    "APIKey",
    "APIResponse",
    "AccountInfo",
    "AccountStreaming",
    "ArbitrageLeg",
    "ArbitrageOpportunity",
    "BestOddsBook",
    "BestOddsQuote",
    "BestOddsSelection",
    "ClosingBook",
    "ClosingContinuity",
    "ClosingOddsLine",
    "ClosingSnapshot",
    "DevigMethod",
    "EntityRef",
    "EVOpportunity",
    "Event",
    "EventDetail",
    "EventDetailBook",
    "EventDetailMarket",
    "EventLastSeen",
    "EventOdds",
    "EventResult",
    "SeasonType",
    "GameState",
    "League",
    "LowHoldOpportunity",
    "LowHoldSide",
    "Market",
    "MiddleAlternate",
    "MiddleOpportunity",
    "MiddleSide",
    "OddsBatch",
    "OddsComparisonBook",
    "OddsComparisonHold",
    "OddsComparisonRow",
    "OddsFormat",
    "OddsLine",
    "OddsValue",
    "Pagination",
    "RateLimitInfo",
    "ResponseMeta",
    "Sport",
    "SportMainMarket",
    "SportRef",
    "Sportsbook",
    "SportsbookOutage",
    "StoreReadiness",
    "Team",
    "TeamRef",
    # Streaming
    "EventStream",
    # Exceptions
    "AuthenticationError",
    "RateLimitedError",
    "SharpAPIError",
    "StreamError",
    "TierRestrictedError",
    "ValidationError",
    # Error-code registry
    "ERROR_CODE_DESCRIPTIONS",
    "ERROR_CODE_TO_EXCEPTION",
    # Utilities
    "american_to_decimal",
    "american_to_probability",
    "decimal_to_american",
]
