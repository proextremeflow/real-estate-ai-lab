"""Deterministic listing search; never creates or estimates missing records."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from .models import Listing, PriceKind, PropertyType

Sort = Literal["price", "price_per_m2", "newest"]


@dataclass(frozen=True)
class SearchFilters:
    # Asking observations are not proof that an offer is still active.
    price_kind: PriceKind = "asking"
    city: str | None = None
    property_type: PropertyType | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_area: Decimal | None = None
    max_area: Decimal | None = None
    min_rooms: int | None = None
    observed_since: date | None = None
    as_of: date | None = None
    sort: Sort = "newest"

    def __post_init__(self):
        if self.price_kind not in ("asking", "transaction"):
            raise ValueError("Invalid price kind")
        if self.property_type not in (None, "apartment", "house"):
            raise ValueError("Invalid property type")
        if self.sort not in ("price", "price_per_m2", "newest"):
            raise ValueError("Invalid sort")
        for low, high in ((self.min_price, self.max_price), (self.min_area, self.max_area)):
            for value in (low, high):
                if value is not None and (not value.is_finite() or value < 0):
                    raise ValueError("Bounds must be finite and nonnegative")
            if low is not None and high is not None and low > high:
                raise ValueError("Minimum exceeds maximum")
        if self.min_rooms is not None and self.min_rooms < 1:
            raise ValueError("Minimum rooms must be positive")
        if self.observed_since and self.as_of and self.observed_since > self.as_of:
            raise ValueError("Invalid observation interval")


def search(listings: Iterable[Listing], filters: SearchFilters, *, offset: int = 0,
           limit: int = 50) -> tuple[list[Listing], int]:
    """Return a stable page and total count; source/date retained on every row."""
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("Invalid pagination")
    rows = []
    for item in listings:
        p = item.subject
        if item.price_kind != filters.price_kind:
            continue
        if filters.city and p.city.strip().casefold() != filters.city.strip().casefold():
            continue
        if filters.property_type and p.property_type != filters.property_type:
            continue
        if filters.min_rooms is not None and p.rooms < filters.min_rooms:
            continue
        if filters.observed_since and item.observed_on < filters.observed_since:
            continue
        if filters.as_of and item.observed_on > filters.as_of:
            continue
        if any(low is not None and value < low or high is not None and value > high
               for value, low, high in (
                   (item.price_pln, filters.min_price, filters.max_price),
                   (p.area_m2, filters.min_area, filters.max_area))):
            continue
        rows.append(item)
    if filters.sort == "price":
        rows.sort(key=lambda i: (i.price_pln, i.id))
    elif filters.sort == "price_per_m2":
        rows.sort(key=lambda i: (i.price_per_m2, i.id))
    else:
        rows.sort(key=lambda i: (-i.observed_on.toordinal(), i.id))
    return rows[offset:offset + limit], len(rows)
