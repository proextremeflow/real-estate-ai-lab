from datetime import date
from pathlib import Path

import pytest

from helpers import listing
from real_estate_ai.dataset import DatasetError, load_csv, save_csv

HEADER = "id,city,property_type,area_m2,rooms,condition,price_pln,price_kind,observed_on,source\n"
ROW = "a,Sampletown,apartment,47.5,2,,455000.50,asking,2026-01-01,synthetic\n"


def write(tmp_path, text):
    path = tmp_path / "data.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_round_trip_keeps_every_value(tmp_path):
    items = [listing("a", "10000.5", area="47.5", condition=None, on=date(2026, 3, 9)),
             listing("b", "9000", city="Łąkowo", kind="transaction")]
    save_csv(tmp_path / "data.csv", items)
    assert load_csv(tmp_path / "data.csv") == items


@pytest.mark.parametrize("text,message", [
    (HEADER.replace(",source", "") + ROW, "columns"),
    (HEADER.replace("source", "source,phone") + ROW, "columns"),
    (HEADER + ROW.replace("47.5", "big"), "row 2"),
    (HEADER + ROW.replace("asking", "guess"), "row 2"),
    (HEADER + ROW.replace("2026-01-01", "01.01.2026"), "row 2"),
    (HEADER + ROW + ROW, "row 3: duplicate id"),
    (HEADER + "a,Sampletown\n", "row 2"),
])
def test_rejects_bad_files(tmp_path, text, message):
    with pytest.raises(DatasetError, match=message):
        load_csv(write(tmp_path, text))


def test_committed_sample_is_valid_and_entirely_synthetic():
    items = load_csv(Path(__file__).parents[1] / "data" / "samples" / "synthetic_listings.csv")
    assert len(items) == 200
    assert {item.source for item in items} == {"synthetic"}
