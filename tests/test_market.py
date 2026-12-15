from datetime import date
from decimal import Decimal

from real_estate_ai.market import compare
from real_estate_ai.models import Listing, Property


def test_asking_prices_do_not_affect_estimate():
    day = date(2026, 12, 1)
    home = Property("Gdynia", Decimal(50), 2)
    rows = [Listing(str(i), home, Decimal(500000), "transaction", day, "test") for i in range(5)]
    rows.append(Listing("a", home, Decimal(100000), "asking", day, "test"))
    offers, sales, estimate = compare(rows, home, day, Decimal(200000))
    assert len(offers) == 1 and len(sales) == 5 and estimate == 500000
    assert compare(rows[1:], home, day, Decimal(200000))[2] is None
