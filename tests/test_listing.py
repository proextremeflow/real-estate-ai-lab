from datetime import date
from decimal import Decimal

import pytest

from real_estate_ai.models import Listing, Property


def test_price_per_square_metre():
    item = Listing("a", Property("Sampletown", Decimal("40"), 2), Decimal("400000"), "asking", date(2026, 1, 1), "synthetic")
    assert item.price_per_m2 == Decimal("10000")


@pytest.mark.parametrize("change", [
    {"price_pln": Decimal("0")}, {"price_pln": Decimal("NaN")}, {"price_kind": "guess"},
    {"source": " "}, {"id": ""},
])
def test_rejects_invalid_listing(change):
    values = dict(id="a", subject=Property("Sampletown", Decimal("40"), 2), price_pln=Decimal("1"),
                  price_kind="asking", observed_on=date(2026, 1, 1), source="synthetic")
    with pytest.raises(ValueError):
        Listing(**values | change)


@pytest.mark.parametrize("area,property_type", [("NaN", "apartment"), ("Infinity", "apartment"), ("40", "castle")])
def test_rejects_invalid_property_values(area, property_type):
    with pytest.raises(ValueError):
        Property("Sampletown", Decimal(area), 2, property_type=property_type)
