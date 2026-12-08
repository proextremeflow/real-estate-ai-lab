"""Validated data types. No fictitious predictive model lives here."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, get_args

PropertyType = Literal["apartment", "house"]
# An asking price is not a transaction price; the two are never mixed.
PriceKind = Literal["asking", "transaction"]


def _positive(value: Decimal) -> bool:
    return value.is_finite() and value > 0


@dataclass(frozen=True)
class Property:
    city: str
    area_m2: Decimal
    rooms: int
    condition: str | None = None
    property_type: PropertyType = "apartment"

    def __post_init__(self) -> None:
        if not self.city.strip():
            raise ValueError("City is required")
        if not _positive(self.area_m2):
            raise ValueError("Area must be a positive number")
        if self.rooms < 1:
            raise ValueError("Rooms must be at least one")
        if self.property_type not in get_args(PropertyType):
            raise ValueError(f"Unknown property type: {self.property_type!r}")


@dataclass(frozen=True)
class Listing:
    """One observed price for a property, with where and when it was seen."""

    id: str
    subject: Property
    price_pln: Decimal
    price_kind: PriceKind
    observed_on: date
    source: str

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("Listing id is required")
        if not _positive(self.price_pln):
            raise ValueError("Price must be a positive number")
        if self.price_kind not in get_args(PriceKind):
            raise ValueError(f"Unknown price kind: {self.price_kind!r}")
        if not self.source.strip():
            raise ValueError("Source is required")

    @property
    def price_per_m2(self) -> Decimal:
        return self.price_pln / self.subject.area_m2
