"""Data sources: a registry with the legal basis of each, a polite fetcher and page extraction.

Policy (see docs/DATA_SOURCES.md):
- Official open data and public APIs are used directly: RCN (Geoportal WFS), ULDK (parcels),
  dane.gov.pl (developer price lists), OpenStreetMap (amenities, ODbL with attribution).
- Commercial listing portals are NOT crawled: their terms forbid it and their databases are
  protected (database sui generis right, Directive 96/9/EC; Polish ustawa o ochronie baz danych).
  They are reachable only through a partner API under an agreement (PARTNER_APIS), switched off
  until credentials and an agreement exist.
- The web crawler visits only domains on an allow list, obeys robots.txt, identifies itself,
  waits between requests and reads only structured data (schema.org JSON-LD, Open Graph).
- A link pasted by a user is analysed once, on request, with the same robots.txt check.
"""
from __future__ import annotations

import json
import re
import time
import urllib.robotparser
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from ..geo import find_locality

USER_AGENT = "RealEstateAILab/0.2 (+https://github.com/proextremeflow/real-estate-ai-lab; bot)"


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    kind: str              # open_data | public_api | partner_api | web
    url: str
    license: str
    legal_basis: str
    enabled: bool
    attribution: str = ""


SOURCES: tuple[Source, ...] = (
    Source("rcn", "Rejestr Cen Nieruchomości (GUGiK, Geoportal)", "open_data", "https://mapy.geoportal.gov.pl/wss/service/rcn",
           "dane publiczne, bezpłatne od 13.02.2026", "Prawo geodezyjne i kartograficzne (nowelizacja znosząca opłaty za RCN)", True,
           "Źródło: Rejestr Cen Nieruchomości, GUGiK"),
    Source("uldk", "Usługa Lokalizacji Działek Katastralnych (GUGiK)", "public_api", "https://uldk.gugik.gov.pl/",
           "usługa publiczna", "dane ewidencji gruntów udostępniane przez GUGiK", True, "Źródło: ULDK, GUGiK"),
    Source("dane-gov-developers", "Ceny ofertowe deweloperów (dane.gov.pl)", "open_data", "https://api.dane.gov.pl/",
           "otwarte dane", "ustawa o ochronie praw nabywcy lokalu (jawność cen, od 11.07.2025)", True, "Źródło: dane.gov.pl"),
    Source("osm", "OpenStreetMap (Overpass API)", "public_api", "https://overpass-api.de/api/interpreter",
           "ODbL 1.0", "licencja ODbL, wymaga atrybucji", True, "© współtwórcy OpenStreetMap"),
    Source("portal", "Ogłoszenia dodane na platformie", "web", "/", "regulamin platformy", "umowa z ogłoszeniodawcą", True),
    Source("partner-otodom", "Otodom (API partnerskie)", "partner_api", "https://www.otodom.pl/", "umowa partnerska",
           "tylko na podstawie umowy z właścicielem portalu", False),
    Source("partner-olx", "OLX Nieruchomości (API partnerskie)", "partner_api", "https://www.olx.pl/", "umowa partnerska",
           "tylko na podstawie umowy z właścicielem portalu", False),
)
BY_ID = {s.id: s for s in SOURCES}

# Listing portals whose pages the crawler never fetches (terms of service, database rights).
BLOCKED_DOMAINS = ("otodom.pl", "olx.pl", "gratka.pl", "morizon.pl", "domiporta.pl", "nieruchomosci-online.pl", "adresowo.pl",
                   "sprzedajemy.pl", "gumtree.pl", "szybko.pl", "tabelaofert.pl", "rynekpierwotny.pl")


class PolicyError(Exception):
    """The fetch is not allowed by the source policy, robots.txt or the scheme."""


@dataclass
class Fetcher:
    """HTTP for connectors: HTTPS only, robots.txt, per-domain delay, size cap, clear identity."""
    client: httpx.Client = field(default_factory=lambda: httpx.Client(timeout=20, follow_redirects=False, headers={"User-Agent": USER_AGENT}))
    delay_s: float = 2.0
    max_bytes: int = 2_000_000
    allow_domains: tuple[str, ...] = ()       # crawler: only these; empty = any not blocked (single user links)
    _robots: dict = field(default_factory=dict)
    _last: dict = field(default_factory=dict)
    sleep: callable = time.sleep

    def check(self, url: str) -> None:
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname:
            raise PolicyError("Dozwolone są tylko adresy https://")
        host = u.hostname.lower()
        if any(host == d or host.endswith("." + d) for d in BLOCKED_DOMAINS):
            raise PolicyError(f"{host}: portal ogłoszeniowy — dane tylko przez API partnerskie na podstawie umowy, nie przez pobieranie stron.")
        if self.allow_domains and not any(host == d or host.endswith("." + d) for d in self.allow_domains):
            raise PolicyError(f"{host}: domeny nie ma na liście dozwolonych źródeł.")
        if not self._robots_allows(u):
            raise PolicyError(f"{host}: robots.txt nie pozwala na pobranie tej strony.")

    def _robots_allows(self, u) -> bool:
        base = f"{u.scheme}://{u.hostname}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.client.get(base + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else ([] if r.status_code in (404, 410) else ["User-agent: *", "Disallow: /"]))
            except httpx.HTTPError:
                rp.parse(["User-agent: *", "Disallow: /"])      # unreachable robots.txt: do not crawl
            self._robots[base] = rp
        return self._robots[base].can_fetch(USER_AGENT, u.geturl())

    def get(self, url: str, **kwargs) -> httpx.Response:
        self.check(url)
        host = urlparse(url).hostname
        wait = self._last.get(host, 0) + self.delay_s - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last[host] = time.monotonic()
        r = self.client.get(url, **kwargs)
        if len(r.content) > self.max_bytes:
            raise PolicyError("Strona jest zbyt duża.")
        return r

    def api(self, url: str, **kwargs) -> httpx.Response:
        """Official APIs (registry sources): HTTPS and identity, no robots.txt (they are services)."""
        if not url.startswith("https://"):
            raise PolicyError("Dozwolone są tylko adresy https://")
        return self.client.get(url, **kwargs)


class _Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.jsonld: list[str] = []
        self.og: dict[str, str] = {}
        self._in_ld = False
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld = True; self.jsonld.append("")
        elif tag == "meta" and (a.get("property") or a.get("name") or "").startswith(("og:", "product:")):
            self.og[a.get("property") or a.get("name")] = a.get("content") or ""
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_ld = False
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_ld:
            self.jsonld[-1] += data
        elif self._in_title:
            self.title += data


def extract_listing(html: str, url: str) -> dict:
    """Facts from structured data on a page: price, area, locality, title, coordinates."""
    p = _Meta()
    p.feed(html)
    facts: dict = {"source_url": url, "title": (p.og.get("og:title") or p.title).strip()[:200]}
    for block in p.jsonld:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            offer = node.get("offers") if isinstance(node.get("offers"), dict) else node if "price" in node else None
            if offer and "price" in offer and "price_pln" not in facts:
                try:
                    if (offer.get("priceCurrency") or "PLN").upper() == "PLN":
                        facts["price_pln"] = float(str(offer["price"]).replace(" ", "").replace(",", "."))
                except ValueError:
                    pass
            fs = node.get("floorSize") or node.get("size")
            if isinstance(fs, dict) and "value" in fs and "area_m2" not in facts:
                facts["area_m2"] = float(fs["value"])
            geo = node.get("geo")
            if isinstance(geo, dict) and "latitude" in geo:
                facts["lat"], facts["lon"] = float(geo["latitude"]), float(geo["longitude"])
            addr = node.get("address")
            if isinstance(addr, dict) and addr.get("addressLocality"):
                facts.setdefault("address_locality", addr["addressLocality"])
            if node.get("name") and not facts["title"]:
                facts["title"] = str(node["name"])[:200]
            if node.get("numberOfRooms") and "rooms" not in facts:
                try:
                    facts["rooms"] = int(node["numberOfRooms"])
                except (TypeError, ValueError):
                    pass
    if "price_pln" not in facts and p.og.get("product:price:amount"):
        facts["price_pln"] = float(p.og["product:price:amount"].replace(",", "."))
    text = " ".join([facts.get("title", ""), facts.get("address_locality", ""), p.og.get("og:description", "")])
    if "area_m2" not in facts:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mkw)", text)
        if m:
            facts["area_m2"] = float(m.group(1).replace(",", "."))
    loc = find_locality(text)
    if loc:
        facts["locality"] = loc.slug
    return facts


def _walk(data):
    if isinstance(data, list):
        for item in data:
            yield from _walk(item)
    elif isinstance(data, dict):
        yield data
        for key in ("@graph", "itemOffered", "mainEntity", "about", "offers"):
            if key in data and isinstance(data[key], (dict, list)):
                yield from _walk(data[key])
