"""Synthetic coastal market for development, demos and tests. Every record is marked synthetic.

The generating rules are deliberately simple and documented here, so that tests can check that
the valuation model recovers them: price per m2 = locality level × type factor × sea-distance
factor × condition × size effect × noise. A small share of offers is planted below or above the
market, some offers have price cuts, and transactions sit below asking prices.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from math import cos, exp, log, radians, sin

from .geo import LOCALITIES, distance_to_sea_m
from .store import Store

TYPE_FACTOR = {"apartment": 1.0, "house": 0.78, "holiday_home": 0.85, "commercial": 0.9, "garage": 0.42,
               "parking": 0.33, "plot_building": 0.055, "plot_recreational": 0.04, "plot_agricultural": 0.006,
               "plot_commercial": 0.07}
TYPE_SHARE = {"apartment": 34, "house": 12, "holiday_home": 8, "commercial": 4, "garage": 6, "parking": 5,
              "plot_building": 14, "plot_recreational": 7, "plot_agricultural": 5, "plot_commercial": 5}
AREA = {"apartment": (25, 120), "house": (80, 260), "holiday_home": (35, 120), "commercial": (30, 300), "garage": (14, 24),
        "parking": (12, 15), "plot_building": (500, 2000), "plot_recreational": (300, 1500), "plot_agricultural": (3000, 30000),
        "plot_commercial": (1500, 10000)}
CONDITION = {"new": 1.12, "good": 1.0, "to_renovate": 0.82}
TRANSACTION_DISCOUNT = 0.93   # deeds typically settle below asking in the synthetic market
AS_OF = date(2026, 12, 18)


def sea_factor(distance_m: float) -> float:
    """1.35 on the beach front, falling to 1.0 at ~3 km and 0.85 far inland."""
    return 0.85 + 0.5 * exp(-distance_m / 1200)


def generate_market(store: Store, *, seed: int = 2027, offers: int = 2400, transactions: int = 1200,
                    as_of: date = AS_OF) -> dict:
    rng = random.Random(seed)
    types = [t for t, w in TYPE_SHARE.items() for _ in range(w)]
    planted = {"deal": [], "overpriced": []}
    for i in range(offers + transactions):
        is_offer = i < offers
        loc = rng.choice(LOCALITIES)
        kind = rng.choice(types)
        # Position within ~3.5 km of the town centre, kept on land (seaward points pulled inland).
        for _ in range(20):
            r, a = 3500 * rng.random() ** 0.7, rng.uniform(0, 6.283)
            lat = loc.lat + r * cos(a) / 111_000
            lon = loc.lon + r * sin(a) / (111_000 * cos(radians(loc.lat)))
            if lat < loc.lat + 0.004 or distance_to_sea_m(lat, lon) > 150:
                break
        dist = distance_to_sea_m(lat, lon)
        lo, hi = AREA[kind]
        area = round(exp(rng.uniform(log(lo), log(hi))), 1)
        condition = rng.choices(list(CONDITION), weights=(3, 5, 2))[0] if kind not in {"plot_building", "plot_recreational", "plot_agricultural", "plot_commercial", "parking"} else None
        features: dict = {}
        per_m2 = loc.level * TYPE_FACTOR[kind] * sea_factor(dist) * (CONDITION[condition] if condition else 1.0)
        if kind in ("apartment", "house", "holiday_home"):
            features["sea_view"] = dist < 400 and rng.random() < 0.6
            features["balcony"] = rng.random() < 0.7
            features["parking"] = rng.random() < 0.5
            per_m2 *= 1.08 if features["sea_view"] else 1.0
            per_m2 *= (60 / area) ** 0.08 if kind == "apartment" else 1.0
        if kind.startswith("plot"):
            utils = [u for u in ("power", "water", "sewer", "gas") if rng.random() < (0.75 if kind != "plot_agricultural" else 0.25)]
            features["utilities"] = utils
            features["zoning"] = rng.choices(["mpzp", "wz", "none"], weights=(5, 3, 2))[0]
            per_m2 *= (1 + 0.05 * len(utils)) * {"mpzp": 1.1, "wz": 1.0, "none": 0.85}[features["zoning"]]
            per_m2 *= (1000 / area) ** 0.12
        per_m2 *= exp(rng.gauss(0, 0.08))
        tag = None
        if is_offer:
            roll = rng.random()
            if roll < 0.05:
                per_m2 *= rng.uniform(0.68, 0.8); tag = "deal"
            elif roll < 0.10:
                per_m2 *= rng.uniform(1.2, 1.35); tag = "overpriced"
        else:
            per_m2 *= TRANSACTION_DISCOUNT
        price = round(per_m2 * area, -2)
        listed = as_of - timedelta(days=rng.randint(0, 200) if is_offer else rng.randint(0, 720))
        history = [(listed.isoformat(), price)]
        if is_offer and rng.random() < 0.25:            # one or two price cuts
            first = round(price * rng.uniform(1.04, 1.15), -2)
            history = [(listed.isoformat(), first)]
            cut = listed + timedelta(days=rng.randint(10, max(11, (as_of - listed).days)))
            if cut <= as_of:
                history.append((cut.isoformat(), price))
            else:
                price = first
        listing_id = f"syn-{'o' if is_offer else 't'}-{i:05d}"
        if tag:
            planted[tag].append(listing_id)
        year = rng.randint(1960, 2026) if kind in ("apartment", "house", "holiday_home", "commercial") else None
        energy = {}
        if kind in ("apartment", "house", "holiday_home", "commercial") and rng.random() < 0.8:
            ep = round(rng.uniform(45, 260)); energy = {"ep": ep, "eu": round(ep * 0.6), "ek": round(ep * 0.8), "certificate": True}
        store.put_listing({
            "id": listing_id, "source": "synthetic", "price_kind": "asking" if is_offer else "transaction",
            "status": "active" if is_offer else "sold", "property_type": kind,
            "title": _title(kind, loc.name, area, features), "description": "Rekord syntetyczny do testów i pokazu.",
            "locality": loc.slug, "lat": round(lat, 6), "lon": round(lon, 6), "distance_to_sea_m": round(dist),
            "area_m2": area, "plot_area_m2": round(area * rng.uniform(3, 8)) if kind in ("house", "holiday_home") else None,
            "rooms": max(1, round(area / 22)) if kind in ("apartment", "house", "holiday_home") else None,
            "floor": rng.randint(0, 6) if kind == "apartment" else None, "year_built": year, "condition": condition,
            "price_pln": price, "observed_on": history[-1][0] if is_offer else listed.isoformat(), "first_seen": history[0][0],
            "features": features, "energy": energy, "seller": {"type": "private"}, "synthetic": True,
        }, history if is_offer else ())
    return planted


def _title(kind: str, town: str, area: float, features: dict) -> str:
    names = {"apartment": "Mieszkanie", "house": "Dom", "holiday_home": "Dom letniskowy", "commercial": "Lokal użytkowy",
             "garage": "Garaż", "parking": "Miejsce parkingowe", "plot_building": "Działka budowlana",
             "plot_recreational": "Działka rekreacyjna", "plot_agricultural": "Działka rolna", "plot_commercial": "Działka inwestycyjna"}
    extra = " z widokiem na morze" if features.get("sea_view") else ""
    return f"{names[kind]} {area:g} m², {town}{extra}"
