from datetime import date
from decimal import Decimal

import pytest

from helpers import listing
from real_estate_ai.cli import main
from real_estate_ai.evaluation import evaluate

TRAIN = [listing(f"t{i}", 10000) for i in range(5)]
CUTOFF = date(2026, 6, 1)


def test_errors_are_measured_on_later_data_only():
    later = [listing("a", 8000, on=CUTOFF), listing("b", 12500, on=date(2026, 7, 1)),
             listing("c", 10000, city="Demoport", on=CUTOFF)]
    result = evaluate(TRAIN + later, cutoff=CUTOFF, price_kind="asking", method="similarity")
    assert (result.tested, result.estimated) == (3, 2)
    # Both estimates are 500 000 against true prices of 400 000 and 625 000.
    assert result.mae_pln == Decimal("112500")
    assert result.mape_percent == Decimal("22.5")
    assert result.within_range_percent == Decimal("0.0")


def test_needs_data_on_both_sides_of_the_cutoff():
    with pytest.raises(ValueError):
        evaluate(TRAIN, cutoff=CUTOFF, price_kind="asking", method="similarity")


def test_command_line_generates_and_evaluates(tmp_path, capsys):
    path = str(tmp_path / "data.csv")
    assert main(["generate", "--seed", "1", "--count", "400", "--out", path]) == 0
    assert main(["evaluate", "--data", path, "--cutoff", "2026-06-01", "--price-kind", "asking"]) == 0
    output = capsys.readouterr().out
    assert "synthetic" in output and "city_median" in output and "similarity" in output and "MAPE" in output


def test_command_line_reports_bad_input_without_a_traceback(tmp_path, capsys):
    assert main(["evaluate", "--data", str(tmp_path / "missing.csv"), "--cutoff", "2026-06-01", "--price-kind", "asking"]) == 2
    assert "error:" in capsys.readouterr().err
