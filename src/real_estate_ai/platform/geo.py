"""Coastal geography: localities of the Polish Baltic coast and distance to the sea.

Coordinates are approximate town centres (WGS84) and the coastline is a coarse polyline (about
30 points), good to a few hundred metres. They drive search, maps and the synthetic market; a
production deployment should replace the coastline with OpenStreetMap coastline data (ODbL)
and geocode addresses through an authorised service.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_M = 6_371_000


@dataclass(frozen=True)
class Locality:
    slug: str
    name: str
    county: str        # powiat
    voivodeship: str   # województwo
    lat: float
    lon: float
    resort: bool       # seaside resort with a strong holiday-rental market
    level: int         # synthetic price level, PLN per m2 of a typical apartment (not a statistic)


LOCALITIES: tuple[Locality, ...] = (
    Locality("swinoujscie", "Świnoujście", "Świnoujście", "zachodniopomorskie", 53.910, 14.247, True, 12500),
    Locality("miedzyzdroje", "Międzyzdroje", "kamieński", "zachodniopomorskie", 53.928, 14.450, True, 16500),
    Locality("dziwnow", "Dziwnów", "kamieński", "zachodniopomorskie", 54.028, 14.765, True, 13000),
    Locality("pobierowo", "Pobierowo", "gryficki", "zachodniopomorskie", 54.062, 14.935, True, 11500),
    Locality("rewal", "Rewal", "gryficki", "zachodniopomorskie", 54.083, 15.028, True, 12500),
    Locality("niechorze", "Niechorze", "gryficki", "zachodniopomorskie", 54.096, 15.064, True, 11000),
    Locality("mrzezyno", "Mrzeżyno", "gryficki", "zachodniopomorskie", 54.146, 15.290, True, 10000),
    Locality("kolobrzeg", "Kołobrzeg", "kołobrzeski", "zachodniopomorskie", 54.176, 15.583, True, 12000),
    Locality("ustronie-morskie", "Ustronie Morskie", "kołobrzeski", "zachodniopomorskie", 54.212, 15.758, True, 13000),
    Locality("mielno", "Mielno", "koszaliński", "zachodniopomorskie", 54.262, 16.062, True, 13000),
    Locality("koszalin", "Koszalin", "Koszalin", "zachodniopomorskie", 54.194, 16.172, False, 7500),
    Locality("darlowo", "Darłowo", "sławieński", "zachodniopomorskie", 54.421, 16.411, True, 8500),
    Locality("ustka", "Ustka", "słupski", "pomorskie", 54.580, 16.862, True, 11000),
    Locality("slupsk", "Słupsk", "Słupsk", "pomorskie", 54.464, 17.028, False, 6500),
    Locality("leba", "Łeba", "lęborski", "pomorskie", 54.760, 17.556, True, 12000),
    Locality("jastrzebia-gora", "Jastrzębia Góra", "pucki", "pomorskie", 54.832, 18.318, True, 14000),
    Locality("wladyslawowo", "Władysławowo", "pucki", "pomorskie", 54.791, 18.402, True, 12500),
    Locality("puck", "Puck", "pucki", "pomorskie", 54.718, 18.408, False, 9000),
    Locality("jastarnia", "Jastarnia", "pucki", "pomorskie", 54.696, 18.677, True, 17000),
    Locality("hel", "Hel", "pucki", "pomorskie", 54.608, 18.801, True, 16000),
    Locality("gdynia", "Gdynia", "Gdynia", "pomorskie", 54.519, 18.531, False, 13500),
    Locality("sopot", "Sopot", "Sopot", "pomorskie", 54.442, 18.560, True, 25000),
    Locality("gdansk", "Gdańsk", "Gdańsk", "pomorskie", 54.352, 18.646, False, 15000),
    Locality("stegna", "Stegna", "nowodworski", "pomorskie", 54.327, 19.110, True, 10000),
    Locality("krynica-morska", "Krynica Morska", "nowodworski", "pomorskie", 54.380, 19.445, True, 13500),
)
BY_SLUG = {item.slug: item for item in LOCALITIES}

# Coarse coastline (open sea from Świnoujście to the tip of Hel, then the Gulf of Gdańsk and the
# Vistula Spit). Approximate; see the module docstring.
COASTLINE: tuple[tuple[float, float], ...] = (
    (53.917, 14.200), (53.930, 14.400), (53.972, 14.600), (54.033, 14.770), (54.068, 14.950),
    (54.101, 15.070), (54.152, 15.290), (54.183, 15.560), (54.218, 15.760), (54.268, 16.050),
    (54.330, 16.250), (54.437, 16.380), (54.548, 16.540), (54.590, 16.850), (54.674, 17.050),
    (54.766, 17.550), (54.805, 17.900), (54.837, 18.300), (54.800, 18.420), (54.752, 18.550),
    (54.700, 18.680), (54.603, 18.810),
)
GULF: tuple[tuple[float, float], ...] = (
    (54.607, 18.790), (54.690, 18.660), (54.722, 18.420), (54.650, 18.480), (54.522, 18.552),
    (54.445, 18.575), (54.405, 18.680), (54.360, 18.950), (54.345, 19.250), (54.388, 19.500),
)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = p2 - p1, radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(sqrt(a))


def _segment_distance_m(lat: float, lon: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    # Local equirectangular projection around the point; fine for distances under ~50 km.
    kx = cos(radians(lat)) * 111_320.0
    ky = 110_540.0
    ax, ay = (a[1] - lon) * kx, (a[0] - lat) * ky
    bx, by = (b[1] - lon) * kx, (b[0] - lat) * ky
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
    px, py = ax + t * dx, ay + t * dy
    return sqrt(px * px + py * py)


def distance_to_sea_m(lat: float, lon: float) -> float:
    """Approximate distance from a point to the nearest coastline segment, in metres."""
    best = float("inf")
    for line in (COASTLINE, GULF):
        for a, b in zip(line, line[1:]):
            best = min(best, _segment_distance_m(lat, lon, a, b))
    return best


def nearest_locality(lat: float, lon: float) -> Locality:
    return min(LOCALITIES, key=lambda item: haversine_m(lat, lon, item.lat, item.lon))


def find_locality(text: str) -> Locality | None:
    """Match a locality in free text, including Polish inflected forms (Ustka → w Ustce,
    Hel → na Helu, Krynica Morska → w Krynicy Morskiej): words must share a stem with the
    name (all but its last two letters, at least three)."""
    words = [w.strip(".,;:!?()\"'") for w in _fold(text).split()]
    best: tuple[int, Locality] | None = None
    for item in LOCALITIES:
        parts = _fold(item.name).replace("-", " ").split()
        for i in range(len(words) - len(parts) + 1):
            chunk = words[i:i + len(parts)]
            if all(_same_stem(w, p) for w, p in zip(chunk, parts)):
                score = sum(len(p) for p in parts)
                if best is None or score > best[0]:
                    best = (score, item)
    return best[1] if best else None


def _same_stem(word: str, name: str) -> bool:
    need = max(3, len(name) - 2)
    common = 0
    for a, b in zip(word, name):
        if a != b:
            break
        common += 1
    return common >= min(need, len(name)) and abs(len(word) - len(name)) <= 4


_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")


def _fold(text: str) -> str:
    return text.casefold().translate(_FOLD)
