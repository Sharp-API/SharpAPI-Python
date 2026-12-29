"""Internal utilities."""

from __future__ import annotations

from typing import Any


def american_to_decimal(american: int | float) -> float:
    """Convert American odds to decimal odds."""
    if american > 0:
        return american / 100 + 1
    return 100 / abs(american) + 1


def decimal_to_american(decimal: float) -> int:
    """Convert decimal odds to American odds."""
    if decimal >= 2.0:
        return round((decimal - 1) * 100)
    return round(-100 / (decimal - 1))


def american_to_probability(american: int | float) -> float:
    """Convert American odds to implied probability (0-1)."""
    if american > 0:
        return 100 / (american + 100)
    return abs(american) / (abs(american) + 100)


def probability_to_american(probability: float) -> int:
    """Convert implied probability (0-1) to American odds."""
    if probability <= 0.5:
        return round(100 * (1 - probability) / probability)
    return round(-100 * probability / (1 - probability))


def fill_prices(row: dict[str, Any]) -> dict[str, Any]:
    """``row`` with all three prices if it carries one of them, else ``row`` as it is.

    The API sends the price in one format: the one ``odds_format`` names, American by
    default from February 1, 2027. The two others are worked out from it and rounded
    as the API rounds them, decimal to 3 places and probability to 4. A price outside
    its range (American 0, decimal 1, probability 0 or 1) is no price, and the others
    are 0 then.
    """
    american = row.get("odds_american")
    decimal = row.get("odds_decimal")
    probability = row.get("odds_probability")
    # ``american``: a block of /odds/best under its own three names is complete.
    if "american" in row or [american, decimal, probability].count(None) != 2:
        return row
    if american is not None:
        decimal = round(american_to_decimal(american), 3) if american else 0
        probability = round(american_to_probability(american), 4) if american else 0
    elif decimal is not None:
        american = decimal_to_american(decimal) if decimal > 1 else 0
        probability = round(1 / decimal, 4) if decimal > 1 else 0
    elif probability is not None:
        american = probability_to_american(probability) if 0 < probability < 1 else 0
        decimal = round(1 / probability, 3) if 0 < probability < 1 else 0
    return {
        **row,
        "odds_american": american,
        "odds_decimal": decimal,
        "odds_probability": probability,
    }


def fill_all_prices(value: Any) -> Any:
    """``fill_prices`` on every row of a stream event, however deep it is."""
    if isinstance(value, list):
        return [fill_all_prices(item) for item in value]
    if not isinstance(value, dict):
        return value
    nested = {k: fill_all_prices(v) for k, v in value.items() if isinstance(v, (dict, list))}
    return fill_prices({**value, **nested})


def _clean_params(params: dict) -> dict:
    """Remove None values and join lists with commas."""
    cleaned = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            cleaned[key] = str(value).lower()
        elif isinstance(value, list):
            cleaned[key] = ",".join(str(v) for v in value)
        else:
            cleaned[key] = value
    return cleaned
