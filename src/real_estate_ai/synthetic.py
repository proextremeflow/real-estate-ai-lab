"""Made-up listings for development. They say nothing about any real market."""
import math
import random
from datetime import date, timedelta
from decimal import Decimal

from .models import Listing, Property

# Fictional places with invented base prices in PLN per square metre.
CITIES = {"Sampletown": 9000, "Demoport": 12000, "Testville": 7000}
CONDITIONS = {"to_renovate": 0.85, "good": 1.0, "new": 1.12}
ASKING_PREMIUM = 1.05
MONTHLY_DRIFT = 0.004


def generate(*, seed: int, count: int, start: date = date(2025, 1, 1), end: date = date(2026, 11, 30)) -> list[Listing]:
    rng = random.Random(seed)
    span = (end - start).days
    listings = []
    for number in range(1, count + 1):
        city = rng.choice(list(CITIES))
        property_type = "house" if rng.random() < 0.15 else "apartment"
        area = round(rng.uniform(70, 220) if property_type == "house" else rng.uniform(25, 100), 1)
        rooms = max(1, round(area / 24) + rng.choice((-1, 0, 0, 1)))
        condition = rng.choice(list(CONDITIONS))
        kind = "asking" if rng.random() < 0.6 else "transaction"
        observed = start + timedelta(days=rng.randint(0, span))

        per_m2 = (CITIES[city] * CONDITIONS[condition]
                  * (50 / area) ** 0.08  # smaller homes cost more per square metre
                  * (1 + MONTHLY_DRIFT * (observed - start).days / 30.44)
                  * (ASKING_PREMIUM if kind == "asking" else 1.0)
                  * math.exp(rng.gauss(0, 0.08)))
        price = Decimal(round(per_m2 * area, -3)).quantize(Decimal("1"))
        subject = Property(city, Decimal(str(area)), rooms, condition, property_type)
        listings.append(Listing(f"syn-{seed}-{number:05d}", subject, price, kind, observed, "synthetic"))
    return listings
