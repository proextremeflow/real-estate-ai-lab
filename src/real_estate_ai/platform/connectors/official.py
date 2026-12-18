"""Connectors to official services: ULDK (parcels), RCN (transaction prices, WFS), dane.gov.pl
(developer price lists) and OpenStreetMap (amenities around a point).

All of them are free public services. Response formats documented by the providers are parsed;
where the exact field names were not verifiable from this environment (no network access to the
services during development), the mapping is configurable and marked "verify" in
docs/DATA_SOURCES.md. Tests use recorded-style fixtures and a mocked HTTP transport.
"""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from math import atan, cos, pi, radians, sin, sqrt, tan

from . import Fetcher

# ---------- PUWG 1992 (EPSG:2180) <-> WGS84, transverse Mercator on GRS80 ----------
A, F = 6378137.0, 1 / 298.257222101
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)
K0, LON0, FE, FN = 0.9993, radians(19.0), 500000.0, -5300000.0


def _arc(phi: float) -> float:
    return A * ((1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256) * phi - (3 * E2 / 8 + 3 * E2 ** 2 / 32 + 45 * E2 ** 3 / 1024) * sin(2 * phi)
                + (15 * E2 ** 2 / 256 + 45 * E2 ** 3 / 1024) * sin(4 * phi) - (35 * E2 ** 3 / 3072) * sin(6 * phi))


def wgs84_to_puwg92(lat: float, lon: float) -> tuple[float, float]:
    """Returns (x northing, y easting) in metres, EPSG:2180 axis order."""
    phi, lam = radians(lat), radians(lon)
    n = A / sqrt(1 - E2 * sin(phi) ** 2)
    t, c, a = tan(phi) ** 2, EP2 * cos(phi) ** 2, (lam - LON0) * cos(phi)
    x = K0 * (_arc(phi) + n * tan(phi) * (a ** 2 / 2 + (5 - t + 9 * c + 4 * c ** 2) * a ** 4 / 24 + (61 - 58 * t + t ** 2 + 600 * c - 330 * EP2) * a ** 6 / 720))
    y = K0 * n * (a + (1 - t + c) * a ** 3 / 6 + (5 - 18 * t + t ** 2 + 72 * c - 58 * EP2) * a ** 5 / 120)
    return x + FN, y + FE


def puwg92_to_wgs84(x: float, y: float) -> tuple[float, float]:
    m = (x - FN) / K0
    mu = m / (A * (1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256))
    e1 = (1 - sqrt(1 - E2)) / (1 + sqrt(1 - E2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * sin(4 * mu)
          + (151 * e1 ** 3 / 96) * sin(6 * mu) + (1097 * e1 ** 4 / 512) * sin(8 * mu))
    c1, t1 = EP2 * cos(p1) ** 2, tan(p1) ** 2
    n1 = A / sqrt(1 - E2 * sin(p1) ** 2)
    r1 = A * (1 - E2) / (1 - E2 * sin(p1) ** 2) ** 1.5
    d = (y - FE) / (n1 * K0)
    lat = p1 - (n1 * tan(p1) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * EP2) * d ** 4 / 24
                                       + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * EP2 - 3 * c1 ** 2) * d ** 6 / 720)
    lon = LON0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * EP2 + 24 * t1 ** 2) * d ** 5 / 120) / cos(p1)
    return lat * 180 / pi, lon * 180 / pi


def _wkt_rings(wkt: str) -> list[list[tuple[float, float]]]:
    body = wkt.split(";", 1)[-1]
    rings = re.findall(r"\(([^()]+)\)", body)
    return [[tuple(map(float, pt.split()[:2])) for pt in ring.split(",")] for ring in rings]


def polygon_area_centroid(rings: list[list[tuple[float, float]]]) -> tuple[float, tuple[float, float]]:
    """Shoelace area (outer ring minus holes) and centroid of the outer ring, planar metres."""
    def ring_stats(r):
        s = cx = cy = 0.0
        for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
            cross = x0 * y1 - x1 * y0
            s += cross; cx += (x0 + x1) * cross; cy += (y0 + y1) * cross
        return s / 2, (cx / (3 * s), cy / (3 * s)) if s else r[0]
    outer, centroid = ring_stats(rings[0])
    area = abs(outer) - sum(abs(ring_stats(h)[0]) for h in rings[1:])
    return area, centroid


# ---------- ULDK ----------
@dataclass
class Parcel:
    id: str
    voivodeship: str
    county: str
    commune: str
    region: str
    number: str
    area_m2: float
    lat: float
    lon: float


ULDK_URL = "https://uldk.gugik.gov.pl/"


def parse_uldk(text: str) -> Parcel:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines or lines[0].strip() != "0":
        raise LookupError("ULDK: nie znaleziono działki (" + (lines[0] if lines else "pusta odpowiedź") + ")")
    wkt, teryt, voiv, county, commune, region, number = lines[1].split("|")[:7]
    area, (cx, cy) = polygon_area_centroid(_wkt_rings(wkt))
    # EPSG:2180 WKT from ULDK uses easting first (x = easting, y = northing in the WKT text).
    lat, lon = puwg92_to_wgs84(cy, cx)
    return Parcel(teryt, voiv, county, commune, region, number, round(area, 1), round(lat, 6), round(lon, 6))


def lookup_parcel(fetcher: Fetcher, parcel: str) -> Parcel:
    """By full TERYT id (e.g. 221201_1.0001.123/4) or by "obręb numer" (e.g. "Ustka 123/4")."""
    request = "GetParcelById" if re.match(r"^\d{6}_\d\.\d{4}\.", parcel) else "GetParcelByIdOrNr"
    r = fetcher.api(ULDK_URL, params={"request": request, "id": parcel, "srid": "2180",
                                      "result": "geom_wkt,teryt,voivodeship,county,commune,region,parcel"})
    r.raise_for_status()
    return parse_uldk(r.text)


# ---------- RCN (WFS) ----------
RCN_URL = "https://mapy.geoportal.gov.pl/wss/service/rcn"
# Field mapping from RCN WFS attributes to our names. VERIFY against GetCapabilities/DescribeFeatureType.
RCN_FIELDS = {"price": ("tran_cena_brutto", "cena_transakcji", "cena"), "date": ("dok_data", "data_transakcji", "data"),
              "area": ("nier_pow_gruntu", "lok_pow_uzyt", "pow_uzytkowa", "powierzchnia"), "kind": ("nier_rodzaj", "rodzaj_nieruchomosci", "rodzaj"),
              "type": ("lok_funkcja", "funkcja", "przeznaczenie")}


def parse_rcn_gml(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    out = []
    for member in root.iter():
        if not member.tag.endswith(("member", "featureMember")):
            continue
        for feature in member:
            values = {child.tag.split("}")[-1]: (child.text or "").strip() for child in feature.iter() if child is not feature and (child.text or "").strip()}
            row = {}
            for ours, names in RCN_FIELDS.items():
                for name in names:
                    if name in values:
                        row[ours] = values[name]; break
            pos = next((v for k, v in values.items() if k in ("pos", "coordinates")), None)
            if pos:
                a, b = map(float, re.split(r"[ ,]+", pos)[:2])
                row["lat"], row["lon"] = puwg92_to_wgs84(a, b) if a > 1000 else (a, b)
            if "price" in row:
                try:
                    row["price"] = float(row["price"].replace(" ", "").replace(",", "."))
                    row["area"] = float(row["area"].replace(",", ".")) if row.get("area") else None
                except ValueError:
                    continue
                out.append(row)
    return out


def rcn_transactions(fetcher: Fetcher, lat: float, lon: float, radius_m: float = 1500, type_names: str = "ms:dzialki,ms:lokale") -> list[dict]:
    x, y = wgs84_to_puwg92(lat, lon)
    bbox = f"{x - radius_m},{y - radius_m},{x + radius_m},{y + radius_m},urn:ogc:def:crs:EPSG::2180"
    r = fetcher.api(RCN_URL, params={"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": type_names, "BBOX": bbox, "COUNT": "500"})
    r.raise_for_status()
    return parse_rcn_gml(r.text)


# ---------- dane.gov.pl: developer price lists ----------
def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", h.casefold().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))).strip()


def parse_developer_csv(text: str) -> list[dict]:
    """Developer price list files (standard template agreed with the ministry). Columns are found
    by name fragments, so small differences between files do not break the import."""
    sample = text[:4096]
    dialect = csv.Sniffer().sniff(sample, delimiters=";,\t") if sample else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return []
    head = [_norm(h) for h in rows[0]]

    def col(*parts, avoid=()):
        for i, h in enumerate(head):
            if all(p in h for p in parts) and not any(a in h for a in avoid):
                return i
        return None
    i_m2 = col("cena", "m 2") if col("cena", "m 2") is not None else col("cena", "m2")
    i_total = col("cena", "lokalu", avoid=("m 2", "m2")) or col("cena", "domu", avoid=("m 2", "m2"))
    i_area = col("powierzchnia", "uzytkow")
    i_town = col("miejscowosc") or col("lokalizacja")
    i_id = col("nr lokalu") or col("numer lokalu") or col("nr domu")
    i_date = col("data", "od kiedy") or col("data")
    out = []
    for r in rows[1:]:
        def num(i):
            if i is None or i >= len(r) or not r[i].strip():
                return None
            try:
                return float(r[i].replace(" ", "").replace("\u00a0", "").replace(",", "."))
            except ValueError:
                return None
        item = {"unit": r[i_id] if i_id is not None and i_id < len(r) else None, "town": r[i_town] if i_town is not None and i_town < len(r) else None,
                "price_per_m2": num(i_m2), "price_pln": num(i_total), "area_m2": num(i_area), "valid_from": r[i_date] if i_date is not None and i_date < len(r) else None}
        if item["price_pln"] is None and item["price_per_m2"] and item["area_m2"]:
            item["price_pln"] = round(item["price_per_m2"] * item["area_m2"], 2)
        if item["price_pln"]:
            out.append(item)
    return out


# ---------- OpenStreetMap amenities ----------
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
AMENITIES = {"beach": '"natural"="beach"', "school": '"amenity"="school"', "shop": '"shop"="supermarket"',
             "pharmacy": '"amenity"="pharmacy"', "bus": '"highway"="bus_stop"', "train": '"railway"="station"'}


def amenities_query(lat: float, lon: float, radius_m: int = 2000) -> str:
    parts = "".join(f"nwr[{tag}](around:{radius_m},{lat},{lon});" for tag in AMENITIES.values())
    return f"[out:json][timeout:25];({parts});out center 200;"


def nearest_amenities(osm_json: dict, lat: float, lon: float) -> dict:
    from ..geo import haversine_m
    best: dict[str, float] = {}
    for el in osm_json.get("elements", []):
        tags = el.get("tags", {})
        la, lo = el.get("lat") or el.get("center", {}).get("lat"), el.get("lon") or el.get("center", {}).get("lon")
        if la is None:
            continue
        for key, tag in AMENITIES.items():
            k, v = tag.replace('"', "").split("=")
            if tags.get(k) == v:
                d = haversine_m(lat, lon, la, lo)
                best[key] = min(best.get(key, d), d)
    return {k: round(v) for k, v in best.items()}
