"""Connectors (with a mocked network) and the HTTP API end to end."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from real_estate_ai.platform import advisor
from real_estate_ai.platform.api import create_app
from real_estate_ai.platform.connectors import Fetcher, PolicyError, extract_listing
from real_estate_ai.platform.connectors.official import (nearest_amenities, parse_developer_csv, parse_rcn_gml, parse_uldk,
                                                         puwg92_to_wgs84, wgs84_to_puwg92)

H = {"X-Requested-With": "reai"}
PAGE = """<html><head><title>Mieszkanie 52 m2 Ustka</title>
<meta property="og:title" content="Mieszkanie 52 m² z balkonem, Ustka">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Offer","price":"520000","priceCurrency":"PLN",
"itemOffered":{"@type":"Apartment","floorSize":{"@type":"QuantitativeValue","value":52},"numberOfRooms":2,
"address":{"addressLocality":"Ustka"},"geo":{"latitude":54.58,"longitude":16.86}}}</script></head><body></body></html>"""


def fetcher_with(routes: dict[str, httpx.Response]) -> Fetcher:
    def handler(request: httpx.Request) -> httpx.Response:
        key = f"{request.url.scheme}://{request.url.host}{request.url.path}"
        return routes.get(key, httpx.Response(404))
    return Fetcher(client=httpx.Client(transport=httpx.MockTransport(handler)), delay_s=0, sleep=lambda s: None)


def test_fetcher_policy_robots_blocked_portals_and_https():
    f = fetcher_with({"https://example.org/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private"),
                      "https://example.org/oferta": httpx.Response(200, text=PAGE, headers={"content-type": "text/html"})})
    assert f.get("https://example.org/oferta").status_code == 200
    for url in ("https://example.org/private/1", "http://example.org/oferta", "https://www.otodom.pl/pl/oferta/x", "https://www.olx.pl/d/oferta/y"):
        with pytest.raises(PolicyError):
            f.get(url)
    allow = fetcher_with({}); allow.allow_domains = ("gov.pl",)
    with pytest.raises(PolicyError):
        allow.check("https://example.org/a")


def test_unreachable_robots_means_no_crawl():
    f = fetcher_with({"https://down.example/robots.txt": httpx.Response(503)})
    with pytest.raises(PolicyError):
        f.get("https://down.example/oferta")


def test_structured_data_extraction():
    facts = extract_listing(PAGE, "https://example.org/oferta")
    assert facts["price_pln"] == 520000 and facts["area_m2"] == 52 and facts["locality"] == "ustka" and facts["rooms"] == 2
    assert facts["lat"] == 54.58


def test_puwg92_round_trip_and_reference_point():
    x, y = wgs84_to_puwg92(52.0, 19.0)
    assert abs(y - 500000) < 1e-6 and abs(x - 459309.2) < 1.0
    lat, lon = puwg92_to_wgs84(*wgs84_to_puwg92(54.58, 16.86))
    assert abs(lat - 54.58) < 1e-7 and abs(lon - 16.86) < 1e-7


def test_uldk_parcel_parsing_area_and_centroid():
    x, y = wgs84_to_puwg92(54.58, 16.86)           # 100 m × 100 m square around a point in Ustka, easting first in WKT
    ring = f"{y-50} {x-50},{y+50} {x-50},{y+50} {x+50},{y-50} {x+50},{y-50} {x-50}"
    text = f"0\nSRID=2180;POLYGON(({ring}))|221201_1.0001.123/4|pomorskie|słupski|Ustka|Ustka|123/4\n"
    p = parse_uldk(text)
    assert abs(p.area_m2 - 10000) < 0.5 and abs(p.lat - 54.58) < 1e-5 and abs(p.lon - 16.86) < 1e-5 and p.number == "123/4"
    with pytest.raises(LookupError):
        parse_uldk("-1 brak wyników")


def test_developer_price_list_and_rcn_and_osm():
    csv_text = ("Nazwa dewelopera;Miejscowość;Nr lokalu lub domu;Powierzchnia użytkowa lokalu;Cena m 2 powierzchni użytkowej lokalu;"
                "Cena lokalu mieszkalnego lub domu jednorodzinnego;Data od której obowiązuje cena\n"
                "Nad Morzem sp. z o.o.;Kołobrzeg;A12;45,5;14 000,00;637 000,00;2026-12-01\nNad Morzem sp. z o.o.;Kołobrzeg;A13;50;15000;;2026-12-01\n")
    rows = parse_developer_csv(csv_text)
    assert rows[0]["price_pln"] == 637000 and rows[0]["area_m2"] == 45.5 and rows[1]["price_pln"] == 750000
    gml = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ms="http://mapserver.gis.umn.edu/mapserver" xmlns:gml="http://www.opengis.net/gml/3.2">
      <wfs:member><ms:lokale><ms:tran_cena_brutto>612000</ms:tran_cena_brutto><ms:dok_data>2026-03-02</ms:dok_data><ms:lok_pow_uzyt>51,2</ms:lok_pow_uzyt>
      <ms:geom><gml:Point><gml:pos>748345.38 361733.18</gml:pos></gml:Point></ms:geom></ms:lokale></wfs:member></wfs:FeatureCollection>"""
    tx = parse_rcn_gml(gml)
    assert tx[0]["price"] == 612000 and tx[0]["area"] == 51.2 and abs(tx[0]["lat"] - 54.58) < 1e-4
    near = nearest_amenities({"elements": [{"lat": 54.581, "lon": 16.86, "tags": {"natural": "beach"}}, {"center": {"lat": 54.59, "lon": 16.86}, "tags": {"amenity": "school"}}]}, 54.58, 16.86)
    assert 100 < near["beach"] < 120 and near["school"] > 1000


def test_advisor_uses_claude_only_with_grounding_and_falls_back(monkeypatch):
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Sprawdź pas techniczny w urzędzie morskim."}]})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    r = advisor.answer("Czy mogę budować przy plaży?", {"property_type": "plot_building", "distance_to_sea_m": 150},
                       client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert r["engine"] == "claude" and r["ai_generated"] and "pas techniczny" in r["answer"]
    assert "coast-belt" in seen["body"]["messages"][0]["content"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    r = advisor.answer("Jakie są koszty notariusza?")
    assert r["engine"] == "baza wiedzy" and r["sources"]


@pytest.fixture(scope="module")
def client():
    routes = {"https://example.org/robots.txt": httpx.Response(404),
              "https://example.org/oferta": httpx.Response(200, text=PAGE, headers={"content-type": "text/html"})}
    app = create_app(fetcher=fetcher_with(routes), admin_emails=("mod@example.com",), secure_cookies=False)
    return TestClient(app)


def test_security_headers_and_csrf(client):
    r = client.get("/api/meta")
    assert "default-src 'self'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY"
    assert client.post("/api/costs/purchase", json={"price": 1}).status_code == 403
    assert client.post("/api/costs/purchase", json={"price": 500000, "property_type": "apartment"}, headers=H).json()["total"] > 10000


def test_search_listing_deals_market_valuation(client):
    r = client.get("/api/search", params={"q": "mieszkanie z widokiem na morze w Sopocie"}).json()
    assert r["filters"]["locality"] == "sopot" and all(i["features"]["sea_view"] for i in r["items"]) and r["total"] > 0
    deals = client.get("/api/deals").json()["items"]
    assert deals and all(d["label"] == "okazja" for d in deals)
    detail = client.get(f"/api/listings/{deals[0]['id']}").json()
    assert detail["valuation"]["comparables"] and detail["checklist"][0]["id"] == "kw" and detail["deal"]["discount_pct"] >= 15
    m = client.get("/api/market/sopot").json()
    assert m["types"]["apartment"]["asking_median_m2"] > m["types"]["apartment"]["transaction_median_m2"]
    v = client.post("/api/valuation", json={"property_type": "plot_building", "locality": "leba", "area_m2": 1000, "distance_to_sea_m": 150,
                                            "features": {"utilities": ["power"], "zoning": "none"}, "asking_price": 100000}, headers=H).json()
    assert v["asking_check"]["verdict"] == "poniżej przedziału" and any(c["id"] == "coast-belt" for c in v["checklist"])
    assert client.post("/api/valuation", json={"property_type": "castle", "area_m2": 1, "locality": "hel"}, headers=H).status_code == 422


def test_analyze_link_and_blocked_portal(client):
    r = client.post("/api/sources/analyze", json={"url": "https://example.org/oferta"}, headers=H).json()
    assert r["facts"]["price_pln"] == 520000 and r["valuation"]["mid_pln"] > 0 and r["stored"] is False
    assert client.post("/api/sources/analyze", json={"url": "https://www.otodom.pl/pl/oferta/x"}, headers=H).status_code == 422


def test_account_ad_notice_moderation_and_rodo(client):
    seller = TestClient(client.app)
    assert seller.post("/api/auth/register", json={"email": "sprzedawca@example.com", "password": "bardzo-dlugie-haslo"}, headers=H).status_code == 422
    assert seller.post("/api/auth/register", json={"email": "sprzedawca@example.com", "password": "bardzo-dlugie-haslo", "accept_terms": True}, headers=H).status_code == 200
    bad = seller.post("/api/ads", json={"property_type": "apartment", "title": "Mieszkanie", "description": "krótko", "locality": "hel", "area_m2": 40, "price_pln": 500000}, headers=H)
    assert bad.status_code == 422 and len(bad.json()["detail"]["errors"]) >= 3
    ad = {"property_type": "apartment", "title": "Mieszkanie 2 pokoje 300 m od plaży w Helu", "description": "Słoneczne mieszkanie z balkonem, odnowione w 2025 roku, blisko portu i plaży.",
          "locality": "hel", "area_m2": 45, "price_pln": 690000, "condition": "good", "energy": {"ep": 110, "ek": 90, "eu": 70}, "seller": {"type": "private"}}
    ok = seller.post("/api/ads", json=ad, headers=H).json()
    assert ok["status"] == "active" and ok["valuation"]["mid_pln"] > 0
    scam = seller.post("/api/ads", json={**ad, "description": "Jestem za granicą, klucze wyślę kurierem po wpłacie zaliczki przed obejrzeniem mieszkania."}, headers=H).json()
    assert scam["status"] == "draft" and scam["moderation"]
    assert client.get(f"/api/listings/{ok['id']}").status_code == 200
    assert seller.patch(f"/api/ads/{ok['id']}/price", json={"price_pln": 650000}, headers=H).status_code == 200
    notice = client.post(f"/api/listings/{ok['id']}/notice", json={"reason": "misleading", "explanation": "Zdjęcia pokazują inne mieszkanie.", "good_faith": True}, headers=H)
    assert notice.status_code == 200
    assert seller.get("/api/admin/notices").status_code == 403
    mod = TestClient(client.app)
    mod.post("/api/auth/register", json={"email": "mod@example.com", "password": "moderator-haslo-123", "accept_terms": True}, headers=H)
    nid = mod.get("/api/admin/notices").json()["items"][0]["id"]
    assert mod.post(f"/api/admin/notices/{nid}/decision", json={"action": "block", "statement": "Zdjęcia nie przedstawiają oferowanego lokalu."}, headers=H).status_code == 200
    assert client.get(f"/api/listings/{ok['id']}").status_code == 404
    assert client.get("/api/transparency").json()["decisions"]["block"] == 1
    export = seller.get("/api/me/export").json()
    assert export["account"]["email"] == "sprzedawca@example.com" and len(export["ads"]) == 2 and "password" not in json.dumps(export)
    assert seller.delete("/api/me", headers=H).status_code == 200
    assert seller.get("/api/me").json()["user"] is None


def test_login_rate_limit(client):
    c = TestClient(client.app)
    codes = [c.post("/api/auth/login", json={"email": "nikt@example.com", "password": "zle-haslo-123"}, headers=H).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429
