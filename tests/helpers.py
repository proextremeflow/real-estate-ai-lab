from datetime import date
from decimal import Decimal

from real_estate_ai.models import Listing, Property


def listing(id_, price_per_m2, *, area="50", city="Sampletown", kind="asking", on=date(2026, 1, 1),
            rooms=2, condition="good", property_type="apartment", source="synthetic"):
    subject = Property(city, Decimal(area), rooms, condition, property_type)
    return Listing(id_, subject, Decimal(price_per_m2) * Decimal(area), kind, on, source)
