"""Coastal platform: geography, valuation model, deals, Polish search, costs and ad rules."""
from datetime import date
from math import exp

import pytest

from real_estate_ai.platform import costs, rules
from real_estate_ai.platform.avm import AVM
from real_estate_ai.platform.deals import rank_deals, score_offer
from real_estate_ai.platform.geo import distance_to_sea_m, find_locality
from real_estate_ai.platform.nlsearch import parse
from real_estate_ai.platform.seed import AS_OF, TRANSACTION_DISCOUNT, generate_market, sea_factor
from real_estate_ai.platform.store import Store


@pytest.fixture(scope="module")
def market():
    store = Store()
    planted = generate_market(store, seed=11)
    model = AVM(store.listings("price_kind='asking'"), store.listings("price_kind='transaction'"))
    return store, model, planted


@pytest.mark.parametrize("text, slug", [("mieszkanie w Ustce", "ustka"), ("dom na Helu", "hel"), ("w Krynicy Morskiej", "krynica-morska"),
                                        ("koło Łeby", "leba"), ("Jastrzębiej Górze", "jastrzebia-gora"), ("w Gdyni", "gdynia"), ("przy plaży", None)])
def test_localities_in_inflected_polish(text, slug):
    found = find_locality(text)
    assert (found.slug if found else None) == slug


def test_distance_to_sea_orders_coast_and_inland():
    beach_sopot = distance_to_sea_m(54.4425, 18.5700)
    koszalin, slupsk = distance_to_sea_m(54.194, 16.172), distance_to_sea_m(54.464, 17.028)
    assert beach_sopot < 600 < 8_000 < koszalin < slupsk < 25_000


def test_model_recovers_the_rules_of_the_synthetic_market(market):
    _, model, _ = market
    base = {"property_type": "apartment", "locality": "kolobrzeg", "area_m2": 60, "condition": "good"}
    near = model.value({**base, "distance_to_sea_m": 100}).per_m2
    far = model.value({**base, "distance_to_sea_m": 3000}).per_m2
    assert abs(near / far - sea_factor(100) / sea_factor(3000)) < 0.12
    assert abs(model.tx_ratio["flat"][0] - TRANSACTION_DISCOUNT) < 0.03
    assert model.cv_mape < 9


def test_prediction_interval_is_calibrated_on_unseen_data(market):
    _, model, _ = market
    other = Store()
    generate_market(other, seed=99, offers=600, transactions=0)
    inside = total = 0
    for o in other.listings("price_kind='asking'"):
        if o["id"] in ():
            continue
        v = model.value(o)
        total += 1
        inside += v.low_pln <= o["price_pln"] <= v.high_pln
    # 80 % nominal; planted deals and overpriced offers (10 %) sit outside by design.
    assert 0.68 <= inside / total <= 0.9, inside / total


def test_deals_find_planted_bargains(market):
    store, model, planted = market
    ranked = rank_deals(model, store.listings("price_kind='asking'"), store.histories(), as_of=AS_OF, limit=500)
    found = {d["id"] for d in ranked}
    hit = found & set(planted["deal"])
    assert len(hit) / len(planted["deal"]) >= 0.6, (len(hit), len(planted["deal"]))
    assert len(hit) / len(found) >= 0.6
    assert not found & set(planted["overpriced"])


def test_far_too_cheap_is_suspicious_not_a_deal(market):
    store, model, _ = market
    offer = dict(store.listings("price_kind='asking' AND property_type='apartment'")[0])
    fair = model.fair_value(offer)[0]
    offer.update(id="x", price_pln=fair * 0.4)
    s = score_offer(model, offer, as_of=AS_OF)
    assert s["label"] == "podejrzanie tanio" and s["score"] <= 40 and "oszustwo" in s["flags"][0]


def test_every_property_type_gets_a_valuation(market):
    _, model, _ = market
    for kind, area in [("garage", 18), ("parking", 12.5), ("commercial", 80), ("holiday_home", 60), ("plot_agricultural", 12000),
                       ("plot_recreational", 700), ("plot_commercial", 3000), ("house", 150)]:
        v = model.value({"property_type": kind, "locality": "rewal", "area_m2": area})
        assert v.low_pln < v.mid_pln < v.high_pln and v.comparables, kind


@pytest.mark.parametrize("query, expected", [
    ("dom do 900 tys. 2 km od morza w Ustce", {"property_type": "house", "locality": "ustka", "max_price": 900_000, "max_sea_m": 2000}),
    ("kawalerka w Sopocie z widokiem na morze", {"property_type": "apartment", "max_rooms": 1, "locality": "sopot", "sea_view": True}),
    ("mieszkanie 3 pokoje 50-70 m2 do 1,2 mln w Gdyni", {"min_rooms": 3, "min_area": 50, "max_area": 70, "max_price": 1_200_000}),
    ("tania działka budowlana z MPZP koło Łeby", {"property_type": "plot_building", "zoning": "mpzp", "deals_only": True, "locality": "leba"}),
    ("okazje garaż Kołobrzeg", {"property_type": "garage", "locality": "kolobrzeg", "deals_only": True}),
])
def test_polish_natural_language_search(query, expected):
    f = parse(query)["filters"]
    assert {k: f.get(k) for k in expected} == expected


def test_purchase_costs_follow_the_published_rules():
    c = costs.purchase_costs(500_000, property_type="apartment")
    items = {i["name"]: i["amount"] for i in c["items"]}
    assert items["Podatek PCC 2%"] == 10_000
    assert items["Taksa notarialna (maks., netto)"] == 1_385      # half of 1010 + 0.4 % × 440 000
    assert costs.purchase_costs(500_000, property_type="apartment", first_home=True)["items"][0]["amount"] == 0
    assert all("PCC" not in i["name"] for i in costs.purchase_costs(500_000, property_type="apartment", market="primary")["items"])
    assert costs.notary_fee_max(10_000_000) == 10_000


def test_sale_tax_five_year_rule_and_housing_relief():
    free = costs.sale_tax(acquired_on=date(2021, 6, 1), sold_on=date(2027, 1, 1), sale_price=800_000, acquisition_cost=500_000)
    taxed = costs.sale_tax(acquired_on=date(2021, 6, 1), sold_on=date(2026, 12, 31), sale_price=800_000, acquisition_cost=500_000)
    half = costs.sale_tax(acquired_on=date(2024, 1, 1), sold_on=date(2026, 1, 1), sale_price=800_000, acquisition_cost=500_000, own_housing_spend=400_000)
    assert free["tax"] == 0 and not free["taxable"]
    assert taxed["tax"] == 57_000
    assert half["tax"] == 28_500


def _ad(**kw):
    ad = {"property_type": "apartment", "locality": "kolobrzeg", "title": "Mieszkanie przy plaży, 2 pokoje", "description": "x" * 50,
          "price_pln": 600_000, "area_m2": 48, "energy": {"ep": 90, "ek": 70, "eu": 50}, "seller": {"type": "private"}}
    ad.update(kw)
    return ad


def test_ad_rules_energy_business_developer_and_kw():
    assert rules.validate_ad(_ad())[0] == []
    assert any("EP" in e for e in rules.validate_ad(_ad(energy={}))[0])
    assert rules.validate_ad(_ad(energy={"none_declared": True}))[0] == []
    biz = {"type": "business", "name": "Nad Morzem sp. z o.o.", "address": "Kołobrzeg, ul. Morska 1", "nip": "5260250995", "contact": "+48 600 000 000"}
    assert rules.validate_ad(_ad(seller=biz))[0] == []
    assert any("NIP" in e for e in rules.validate_ad(_ad(seller={**biz, "nip": "1234567890"}))[0])
    assert any("cennikiem" in e for e in rules.validate_ad(_ad(seller={**biz, "developer": True}))[0])
    digit = rules.kw_check_digit("GD1G", "00012345")
    assert rules.valid_kw(f"GD1G/00012345/{digit}") and not rules.valid_kw(f"GD1G/00012345/{(digit + 1) % 10}")
    assert any("oznaczyć" in e for e in rules.validate_ad(_ad(photos_edited=True))[0])
    assert any("działki" in e for e in rules.validate_ad(_ad(property_type="plot_building", energy={}))[0])


def test_moderation_flags_scam_phrases_and_prices():
    flags = rules.moderation_flags(_ad(description="Jestem za granicą, klucze wyślę kurierem po wpłacie zaliczki przed obejrzeniem."), 600_000)
    assert len(flags) >= 2
    assert rules.moderation_flags(_ad(price_pln=200_000), 600_000)
    assert rules.moderation_flags(_ad(), 600_000) == []
