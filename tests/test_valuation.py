from datetime import date
from decimal import Decimal

from helpers import listing
from real_estate_ai.models import Property
from real_estate_ai.valuation import comparables, estimate

SUBJECT = Property("Sampletown", Decimal("50"), 2, "good")
AS_OF = date(2026, 6, 1)
MARKET = [listing(f"m{i}", price) for i, price in enumerate((8000, 9000, 10000, 11000, 12000))]


def test_median_price_per_metre_with_a_range_and_provenance():
    result = estimate(SUBJECT, MARKET, price_kind="asking", as_of=AS_OF)
    assert (result.low_pln, result.mid_pln, result.high_pln) == (450000, 500000, 550000)
    assert sorted(result.comparables) == ["m0", "m1", "m2", "m3", "m4"]
    assert result.data_as_of == date(2026, 1, 1)
    assert result.synthetic is True


def test_refuses_to_guess_from_too_few_comparables():
    assert estimate(SUBJECT, MARKET[:4], price_kind="asking", as_of=AS_OF) is None


def test_never_mixes_price_kinds_places_types_or_the_future():
    others = [
        listing("sold", 1, kind="transaction"), listing("city", 1, city="Demoport"),
        listing("house", 1, property_type="house"), listing("future", 1, on=AS_OF),
        listing("huge", 1, area="90"),
    ]
    assert {item.id for item in comparables(SUBJECT, MARKET + others, price_kind="asking", as_of=AS_OF)} == {
        "m0", "m1", "m2", "m3", "m4"}


def test_most_similar_come_first():
    items = [listing("far", 1, area="60", rooms=3, condition="poor"), listing("near", 1), listing("mid", 1, area="55")]
    assert [item.id for item in comparables(SUBJECT, items, price_kind="asking", as_of=AS_OF, limit=2)] == ["near", "mid"]


def test_city_median_ignores_size_filtering():
    market = MARKET[:4] + [listing("big", 10000, area="90")]
    assert estimate(SUBJECT, market, price_kind="asking", as_of=AS_OF) is None
    assert estimate(SUBJECT, market, price_kind="asking", as_of=AS_OF, method="city_median").mid_pln == 500000
