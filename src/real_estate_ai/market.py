"""CLI for a trusted partner CSV feed, using the existing dataset schema."""
import argparse
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from .dataset import load_csv
from .models import Property

MAX_BYTES = 5_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def load_partner(url: str):
    """Operator-configured HTTPS only. Never pass an end-user URL from a web request."""
    target = urlsplit(url)
    if target.scheme != "https" or not target.hostname or target.username is not None:
        raise ValueError("Expected a configured HTTPS feed")
    with build_opener(NoRedirect).open(url, timeout=15) as response:
        if response.status != 200:
            raise ValueError("Incomplete feed")
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("Feed exceeds size limit")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "partner.csv"
        path.write_bytes(payload)
        return load_csv(path)


def compare(records, home: Property, today: date, budget: Decimal):
    if not budget.is_finite() or budget <= 0:
        raise ValueError("Positive budget required")
    offers, sales = [], []
    for item in records:
        subject = item.subject
        if subject.city.strip().casefold() != home.city.strip().casefold():
            continue
        if subject.property_type != home.property_type or subject.rooms != home.rooms:
            continue
        if abs(subject.area_m2 - home.area_m2) > home.area_m2 * Decimal("0.15"):
            continue
        age = today - item.observed_on
        if age.days < 0:
            continue
        if item.price_kind == "transaction" and age <= timedelta(days=180):
            sales.append(item)
        elif item.price_kind == "asking" and age <= timedelta(days=30) and item.price_pln <= budget:
            offers.append(item)
    estimate = None
    if len(sales) >= 5:
        estimate = round(median(item.price_per_m2 for item in sales) * home.area_m2)
    return sorted(offers, key=lambda item: item.price_pln), sales, estimate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv")
    source.add_argument("--partner-https")
    parser.add_argument("--city", required=True)
    parser.add_argument("--rooms", type=int, required=True)
    parser.add_argument("--area", type=Decimal, required=True)
    parser.add_argument("--budget", type=Decimal, required=True)
    args = parser.parse_args()
    records = load_csv(args.csv) if args.csv else load_partner(args.partner_https)
    home = Property(args.city, args.area, args.rooms)
    offers, sales, estimate = compare(records, home, date.today(), args.budget)
    print("City-level transaction median x area (PLN), indicative only:", estimate)
    print("Comparable sales:", len(sales), "Asking observations (availability unknown):", len(offers))
    for item in offers + sales:
        print(item.price_kind, item.id, item.observed_on, item.price_pln, item.source)


if __name__ == "__main__":
    main()
