from datetime import date
from decimal import Decimal
import pytest
from real_estate_ai.models import Listing, Property
from real_estate_ai.search import SearchFilters, search


def row(id, city, price, kind="asking"):
    return Listing(id, Property(city, Decimal("50"), 2), Decimal(price),
                   kind, date(2026, 1, 1), "synthetic")


def test_search_separates_prices_and_paginates():
    rows = [row("b", "Szczecin", "200000"), row("a", "Szczecin", "200000"),
            row("c", "Szczecin", "100000", "transaction"), row("d", "Gdańsk", "90000")]
    result, total = search(rows, SearchFilters(city=" szczecin ", sort="price"), limit=1)
    assert total == 2
    assert [x.id for x in result] == ["a"]
    assert search(rows, SearchFilters(price_kind="transaction"))[1] == 1
    assert search(rows, SearchFilters(max_price=Decimal("100000")))[1] == 1


def test_bad_bounds_and_pagination():
    with pytest.raises(ValueError):
        SearchFilters(min_price=Decimal("2"), max_price=Decimal("1"))
    with pytest.raises(ValueError):
        SearchFilters(max_area=Decimal("NaN"))
    with pytest.raises(ValueError):
        search([], SearchFilters(), limit=0)
