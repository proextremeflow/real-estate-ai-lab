"""What can be bought or sold on the platform, and the vocabulary shared by API, search and UI."""
from __future__ import annotations

PROPERTY_TYPES: dict[str, dict] = {
    # area: what area_m2 means for the type; building: a building or part of one (energy rules apply)
    "apartment": {"label": "Mieszkanie", "area": "usable", "building": True},
    "house": {"label": "Dom", "area": "usable", "building": True},
    "holiday_home": {"label": "Dom letniskowy", "area": "usable", "building": True},
    "commercial": {"label": "Lokal użytkowy", "area": "usable", "building": True},
    "garage": {"label": "Garaż", "area": "usable", "building": True},
    "parking": {"label": "Miejsce parkingowe", "area": "usable", "building": False},
    "plot_building": {"label": "Działka budowlana", "area": "land", "building": False},
    "plot_recreational": {"label": "Działka rekreacyjna", "area": "land", "building": False},
    "plot_agricultural": {"label": "Działka rolna", "area": "land", "building": False},
    "plot_commercial": {"label": "Działka inwestycyjna", "area": "land", "building": False},
}
PLOT_TYPES = {k for k, v in PROPERTY_TYPES.items() if v["area"] == "land"}
BUILDING_TYPES = {k for k, v in PROPERTY_TYPES.items() if v["building"]}
CONDITIONS = {"new": "Nowy / deweloperski", "good": "Dobry", "to_renovate": "Do remontu"}
ZONING = {"mpzp": "Jest MPZP", "wz": "Decyzja o warunkach zabudowy", "none": "Brak planu i WZ"}
UTILITIES = {"power": "Prąd", "water": "Woda", "sewer": "Kanalizacja", "gas": "Gaz"}
PRICE_KINDS = {"asking": "Cena ofertowa", "transaction": "Cena transakcyjna"}
