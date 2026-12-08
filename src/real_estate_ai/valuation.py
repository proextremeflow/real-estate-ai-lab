"""Transparent baseline: median price per square metre of comparable observations."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from statistics import median, quantiles
from typing import Literal

from .models import Listing, PriceKind, Property

MODEL_VERSION = "baseline-0.1"
Method = Literal["similarity", "city_median"]
MINIMUM_COMPARABLES = 5
AREA_TOLERANCE = Decimal("0.25")


@dataclass(frozen=True)
class Estimate:
    low_pln: Decimal  # lower quartile of the comparables
    mid_pln: Decimal  # median
    high_pln: Decimal  # upper quartile
    price_kind: PriceKind
    comparables: tuple[str, ...]
    data_as_of: date
    synthetic: bool  # true if any comparable is made up
    method: Method
    model_version: str = MODEL_VERSION


def _pool(subject: Property, listings: Iterable[Listing], price_kind: PriceKind, as_of: date) -> list[Listing]:
    """Same place, type and kind of price, observed before the valuation date."""
    return [item for item in listings
            if item.price_kind == price_kind and item.observed_on < as_of
            and item.subject.city.casefold() == subject.city.casefold()
            and item.subject.property_type == subject.property_type]


def _distance(subject: Property, other: Property) -> Decimal:
    distance = abs(other.area_m2 - subject.area_m2) / subject.area_m2
    distance += Decimal("0.1") * abs(other.rooms - subject.rooms)
    if subject.condition and other.condition and subject.condition != other.condition:
        distance += Decimal("0.1")
    return distance


def comparables(subject: Property, listings: Iterable[Listing], *, price_kind: PriceKind, as_of: date,
                limit: int = 10) -> list[Listing]:
    close = [item for item in _pool(subject, listings, price_kind, as_of)
             if abs(item.subject.area_m2 - subject.area_m2) <= AREA_TOLERANCE * subject.area_m2]
    close.sort(key=lambda item: (_distance(subject, item.subject), -item.observed_on.toordinal(), item.id))
    return close[:limit]


def estimate(subject: Property, listings: Iterable[Listing], *, price_kind: PriceKind, as_of: date,
             method: Method = "similarity") -> Estimate | None:
    """Returns None rather than guessing when there are too few comparables."""
    if method == "similarity":
        used = comparables(subject, listings, price_kind=price_kind, as_of=as_of)
    elif method == "city_median":
        used = _pool(subject, listings, price_kind, as_of)
    else:
        raise ValueError(f"Unknown method: {method!r}")
    if len(used) < MINIMUM_COMPARABLES:
        return None

    prices = [item.price_per_m2 for item in used]
    low, _, high = quantiles(prices, n=4, method="inclusive")

    def total(per_m2: Decimal) -> Decimal:
        return (per_m2 * subject.area_m2).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)

    return Estimate(total(low), total(median(prices)), total(high), price_kind,
                    tuple(item.id for item in used), max(item.observed_on for item in used),
                    any(item.source == "synthetic" for item in used), method)
