"""Temporal hold-out: learn only from before the cutoff, score on what came after."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import Listing, PriceKind
from .valuation import Method, estimate


@dataclass(frozen=True)
class Metrics:
    method: Method
    tested: int
    estimated: int  # the rest had too few comparables
    mae_pln: Decimal | None
    mape_percent: Decimal | None
    within_range_percent: Decimal | None


def evaluate(listings: Iterable[Listing], *, cutoff: date, price_kind: PriceKind, method: Method) -> Metrics:
    same_kind = [item for item in listings if item.price_kind == price_kind]
    train = [item for item in same_kind if item.observed_on < cutoff]
    test = [item for item in same_kind if item.observed_on >= cutoff]
    if not train or not test:
        raise ValueError("Need observations both before and on or after the cutoff")

    errors, relative, inside = [], [], 0
    for item in test:
        result = estimate(item.subject, train, price_kind=price_kind, as_of=cutoff, method=method)
        if result is None:
            continue
        error = abs(result.mid_pln - item.price_pln)
        errors.append(error)
        relative.append(error / item.price_pln)
        inside += result.low_pln <= item.price_pln <= result.high_pln

    count = len(errors)
    if not count:
        return Metrics(method, len(test), 0, None, None, None)
    tenth = Decimal("0.1")
    return Metrics(method, len(test), count,
                   (sum(errors) / count).quantize(Decimal("1")),
                   (sum(relative) / count * 100).quantize(tenth),
                   (Decimal(inside) / count * 100).quantize(tenth))
