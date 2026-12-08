from datetime import date

from real_estate_ai.synthetic import CITIES, generate


def test_same_seed_gives_same_data():
    assert generate(seed=7, count=50) == generate(seed=7, count=50)
    assert generate(seed=7, count=50) != generate(seed=8, count=50)


def test_data_is_marked_synthetic_and_stays_in_range():
    items = generate(seed=1, count=300, start=date(2025, 1, 1), end=date(2025, 12, 31))
    assert len({item.id for item in items}) == 300
    assert {item.source for item in items} == {"synthetic"}
    assert {item.price_kind for item in items} == {"asking", "transaction"}
    assert {item.subject.city for item in items} <= set(CITIES)
    assert all(date(2025, 1, 1) <= item.observed_on <= date(2025, 12, 31) for item in items)
