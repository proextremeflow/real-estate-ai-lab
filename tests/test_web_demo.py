from datetime import date
from decimal import Decimal
import pytest
from real_estate_ai.models import Listing, Property
from real_estate_ai.web_demo import parse_filters, render_page


def test_filter_and_escape():
    rows = [Listing("a", Property("<test>", Decimal("50"), 2), Decimal("200000"), "asking", date(2026,1,1), "synthetic"),
            Listing("b", Property("Other", Decimal("50"), 2), Decimal("100000"), "transaction", date(2026,1,1), "synthetic")]
    page = render_page(rows, "city=%3Ctest%3E")
    assert "&lt;test&gt;" in page and "<test>" not in page
    assert "Liczba wyników: 1" in page and "Other" not in page
    assert "Dane syntetyczne" in page
    assert "Other" in render_page(rows, "price_kind=transaction")


@pytest.mark.parametrize("query", ["max_price=NaN", "max_price=1e99", "page=0", "sort=bad", "city=a&city=b", "unexpected=x"])
def test_invalid_query(query):
    with pytest.raises(ValueError):
        parse_filters(query)
