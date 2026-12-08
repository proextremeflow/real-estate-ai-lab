"""Strict CSV import and export of listings."""
import csv
from collections.abc import Iterable
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import Listing, Property

COLUMNS = ("id", "city", "property_type", "area_m2", "rooms", "condition",
           "price_pln", "price_kind", "observed_on", "source")


class DatasetError(ValueError):
    pass


def _parse(row: dict[str, str]) -> Listing:
    subject = Property(row["city"], Decimal(row["area_m2"]), int(row["rooms"]),
                       row["condition"] or None, row["property_type"])
    return Listing(row["id"], subject, Decimal(row["price_pln"]), row["price_kind"],
                   date.fromisoformat(row["observed_on"]), row["source"])


def load_csv(path: str | Path) -> list[Listing]:
    """Reads a whole file or nothing: the first bad row raises, naming its line."""
    listings: list[Listing] = []
    seen: set[str] = set()
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if sorted(reader.fieldnames or []) != sorted(COLUMNS):
            # Extra columns are refused so that personal data cannot ride along unnoticed.
            raise DatasetError(f"Expected exactly these columns: {', '.join(COLUMNS)}")
        for row in reader:
            where = f"row {reader.line_num}"
            if None in row or None in row.values():
                raise DatasetError(f"{where}: wrong number of fields")
            try:
                item = _parse(row)
            except (ValueError, InvalidOperation) as error:
                raise DatasetError(f"{where}: {error}") from error
            if item.id in seen:
                raise DatasetError(f"{where}: duplicate id {item.id!r}")
            seen.add(item.id)
            listings.append(item)
    return listings


def save_csv(path: str | Path, listings: Iterable[Listing]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for item in listings:
            subject = item.subject
            writer.writerow((item.id, subject.city, subject.property_type, subject.area_m2, subject.rooms,
                             subject.condition or "", item.price_pln, item.price_kind,
                             item.observed_on.isoformat(), item.source))
