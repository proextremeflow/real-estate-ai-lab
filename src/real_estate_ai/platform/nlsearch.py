"""Natural-language search in Polish, without a language model.

"dom do 900 tys. 2 km od morza w Ustce", "tania działka budowlana z MPZP koło Łeby",
"kawalerka w Sopocie z widokiem na morze", "okazje garaż Kołobrzeg" → structured filters, plus a
list of what was understood so the user can see and correct it. An LLM can be layered on top
(advisor.py), but the parser keeps search fast, free and predictable.
"""
from __future__ import annotations

import re

from .catalog import PROPERTY_TYPES
from .geo import find_locality

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

TYPE_WORDS = [  # longest phrases first
    ("dzialka budowlana", "plot_building"), ("dzialke budowlana", "plot_building"), ("dzialki budowlane", "plot_building"),
    ("dzialka rekreacyjna", "plot_recreational"), ("dzialke rekreacyjna", "plot_recreational"), ("rekreacyjn", "plot_recreational"),
    ("dzialka rolna", "plot_agricultural"), ("dzialke rolna", "plot_agricultural"), ("grunt roln", "plot_agricultural"),
    ("inwestycyjn", "plot_commercial"), ("dzialka pod hotel", "plot_commercial"),
    ("dom letniskow", "holiday_home"), ("domek", "holiday_home"), ("letniskow", "holiday_home"),
    ("miejsce parkingowe", "parking"), ("miejsce postojowe", "parking"), ("parking", "parking"),
    ("lokal uzytkow", "commercial"), ("lokal handlow", "commercial"), ("lokal", "commercial"),
    ("kawalerk", "apartment"), ("mieszkan", "apartment"), ("apartament", "apartment"),
    ("garaz", "garage"), ("dom", "house"), ("dzialk", "plot_building"), ("grunt", "plot_building"),
]
NUM = r"(\d+(?:[.,]\d+)?)\s*(mln|miliona?|milionow|tys\.?|tysiecy|k)?"


def _amount(value: str, unit: str | None) -> float:
    v = float(value.replace(",", "."))
    unit = (unit or "").rstrip(".")
    if unit.startswith("mln") or unit.startswith("milion"):
        return v * 1_000_000
    if unit in ("tys", "tysiecy", "k"):
        return v * 1_000
    return v


def parse(query: str) -> dict:
    q = " " + query.casefold().translate(_FOLD) + " "
    f: dict = {}
    understood: list[str] = []
    for phrase, kind in TYPE_WORDS:
        if re.search(r"(?<![a-z])" + phrase, q):
            f["property_type"] = kind
            understood.append(f"typ: {PROPERTY_TYPES[kind]['label'].lower()}")
            if phrase == "kawalerk":
                f["max_rooms"] = 1
            break
    loc = find_locality(query)
    if loc:
        f["locality"] = loc.slug
        understood.append(f"miejscowość: {loc.name}")
    m = re.search(r"(?:do|ponizej|max\.?|maksymalnie|nie drozej niz|za)\s+" + NUM + r"\s*(?:zl|pln)?", q)
    if m and not re.match(r"\s*(m2|m²|m\b|km|metr)", q[m.end():]):
        f["max_price"] = _amount(m.group(1), m.group(2))
        understood.append(f"cena do {f['max_price']:,.0f} zł".replace(",", " "))
    m = re.search(r"(?:od|powyzej|min\.?|minimum)\s+" + NUM + r"\s*(?:zl|pln)", q)
    if m:
        f["min_price"] = _amount(m.group(1), m.group(2))
        understood.append(f"cena od {f['min_price']:,.0f} zł".replace(",", " "))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mkw|metr)", q)
    if m:
        f["min_area"], f["max_area"] = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
        understood.append(f"powierzchnia {f['min_area']:g}–{f['max_area']:g} m²")
    else:
        m = re.search(r"(?:od|min\.?|minimum|ponad|powyzej)\s+(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mkw|metr)", q)
        if m:
            f["min_area"] = float(m.group(1).replace(",", "."))
            understood.append(f"powierzchnia od {f['min_area']:g} m²")
        m = re.search(r"(?:do|max\.?|maksymalnie)\s+(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mkw|metr)", q)
        if m:
            f["max_area"] = float(m.group(1).replace(",", "."))
            understood.append(f"powierzchnia do {f['max_area']:g} m²")
    m = re.search(r"(\d)\s*[- ]?\s*(?:pokoj|pok\b|pokoi)", q)
    if m:
        f["min_rooms"] = int(m.group(1))
        understood.append(f"pokoje: od {f['min_rooms']}")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|m)\s*(?:od|do)\s*(?:morza|plazy|brzegu)", q)
    if m:
        d = float(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "km" else 1)
        f["max_sea_m"] = d
        understood.append(f"do morza ≤ {d:,.0f} m".replace(",", " "))
    elif re.search(r"(blisko|przy|nad)\s+(morza|morzem|plazy|plaza|plaz)|pierwsza linia", q):
        f["max_sea_m"] = 600 if "pierwsza linia" in q or "przy plazy" in q else 1000
        understood.append(f"blisko morza (≤ {f['max_sea_m']} m)")
    if re.search(r"widok\w*\s+na\s+morze", q):
        f["sea_view"] = True
        understood.append("widok na morze")
    if re.search(r"okazj|ponizej rynku|tanio|tania|tani\b|tanie|promocj", q):
        f["deals_only"] = True
        understood.append("tylko okazje")
    if re.search(r"do remontu|do odswiezenia", q):
        f["condition"] = "to_renovate"; understood.append("stan: do remontu")
    elif re.search(r"\bnow[ey]\b|deweloper|stan deweloperski", q):
        f["condition"] = "new"; understood.append("stan: nowy")
    if "mpzp" in q or "plan miejscow" in q:
        f["zoning"] = "mpzp"; understood.append("z MPZP")
    if re.search(r"uzbrojon|z mediami|media w drodze", q):
        f["min_utilities"] = 2; understood.append("uzbrojona (≥ 2 media)")
    if re.search(r"najtansz|od najnizszej", q):
        f["sort"] = "price"
    elif re.search(r"najnowsz|swieze", q):
        f["sort"] = "newest"
    return {"filters": f, "understood": understood}
