"""Transaction costs and the tax on a sale, by the rules in force in Poland (checked 18.12.2026).

Every amount is the legal maximum or the statutory rate, with the rule it comes from, so the
user can check it. The rates live in RATES (one place to update) with their source and date.
This is information, not tax or legal advice.
"""
from __future__ import annotations

from datetime import date

RATES = {
    "checked_on": "2026-12-18",
    "pcc_rate": 0.02,               # ustawa o podatku od czynności cywilnoprawnych, art. 7 ust. 1 pkt 1 lit. a
    "pcc_first_home": True,          # zwolnienie art. 9 pkt 17 (pierwsze mieszkanie lub dom, rynek wtórny), od 31.08.2023
    "vat_notary": 0.23,
    "court_fee_ownership": 200,      # wpis własności do księgi wieczystej
    "court_fee_mortgage": 200,       # wpis hipoteki
    "court_fee_new_register": 100,   # założenie księgi wieczystej (np. nowy lokal)
    "copies_estimate": 200,          # wypisy aktu (szacunek, zależy od liczby stron)
    # Maximum notarial fee (rozporządzenie MS w sprawie maksymalnych stawek taksy notarialnej), § 3.
    # Value brackets: (upper bound, fixed part, rate over the lower bound). The cap for the highest
    # values was amended with effect from 05.11.2026: verify the cap before relying on it above 2 mln zł.
    "notary_brackets": [(3_000, 0, 0.0, 100), (10_000, 3_000, 0.03, 100), (30_000, 10_000, 0.02, 310), (60_000, 30_000, 0.01, 710),
                        (1_000_000, 60_000, 0.004, 1_010), (2_000_000, 1_000_000, 0.002, 4_770), (float("inf"), 2_000_000, 0.0025, 6_770)],
    "notary_cap": 10_000,
    "pit_rate": 0.19,                # PIT od odpłatnego zbycia nieruchomości przed upływem 5 lat (art. 10 ust. 1 pkt 8, art. 30e)
}
NOTES = [
    "Taksa notarialna to stawka maksymalna; notariusz może pobrać mniej. Przy sprzedaży lokalu mieszkalnego maksimum to połowa stawki.",
    "Na rynku pierwotnym VAT jest w cenie i nie płaci się PCC; dochodzi umowa deweloperska i umowa przeniesienia własności.",
    "Zwolnienie z PCC przy pierwszym mieszkaniu lub domu ma warunki (m.in. brak wcześniejszej własności, wyjątek dla udziału do 50% ze spadku).",
    "Kwoty mają charakter informacyjny i nie są poradą podatkową ani prawną.",
]


def notary_fee_max(value: float) -> float:
    for upper, lower, rate, fixed in RATES["notary_brackets"]:
        if value <= upper:
            return min(RATES["notary_cap"], fixed + rate * (value - lower))
    raise AssertionError


def purchase_costs(price: float, *, property_type: str, market: str = "secondary", first_home: bool = False,
                   mortgage: bool = False, new_land_register: bool = False, agent_pct: float = 0.0) -> dict:
    if price <= 0:
        raise ValueError("Cena musi być dodatnia")
    if market not in ("secondary", "primary"):
        raise ValueError("Rynek: secondary albo primary")
    items = []
    residential = property_type in ("apartment", "house", "holiday_home")
    if market == "secondary":
        exempt = first_home and property_type in ("apartment", "house")
        items.append({"name": "Podatek PCC 2%", "amount": 0.0 if exempt else round(price * RATES["pcc_rate"], 2),
                      "rule": "Zwolnienie: pierwsze mieszkanie/dom" if exempt else "art. 7 ust. 1 pkt 1 lit. a ustawy o PCC"})
    fee = notary_fee_max(price) * (0.5 if property_type == "apartment" else 1.0)
    items.append({"name": "Taksa notarialna (maks., netto)", "amount": round(fee, 2), "rule": "rozporządzenie o maksymalnych stawkach taksy notarialnej"})
    items.append({"name": "VAT od taksy 23%", "amount": round(fee * RATES["vat_notary"], 2), "rule": "ustawa o VAT"})
    items.append({"name": "Wpis własności do KW", "amount": RATES["court_fee_ownership"], "rule": "ustawa o kosztach sądowych w sprawach cywilnych"})
    if new_land_register or market == "primary":
        items.append({"name": "Założenie księgi wieczystej", "amount": RATES["court_fee_new_register"], "rule": "ustawa o kosztach sądowych"})
    if mortgage:
        items.append({"name": "Wpis hipoteki", "amount": RATES["court_fee_mortgage"], "rule": "ustawa o kosztach sądowych"})
    items.append({"name": "Wypisy aktu (szacunek)", "amount": RATES["copies_estimate"], "rule": "taksa za wypisy, zależna od liczby stron"})
    if agent_pct:
        commission = price * agent_pct / 100
        items.append({"name": f"Prowizja pośrednika {agent_pct:g}% + VAT", "amount": round(commission * 1.23, 2), "rule": "umowa pośrednictwa"})
    total = round(sum(i["amount"] for i in items), 2)
    return {"price": price, "items": items, "total": total, "total_with_price": round(price + total, 2),
            "share_pct": round(100 * total / price, 2), "notes": NOTES, "rates_checked_on": RATES["checked_on"],
            "residential": residential}


def sale_tax(*, acquired_on: date, sold_on: date, sale_price: float, acquisition_cost: float,
             improvements: float = 0.0, sale_costs: float = 0.0, own_housing_spend: float = 0.0) -> dict:
    """PIT on selling property acquired less than five full calendar years before the sale.

    The five years run from the end of the calendar year of acquisition. Income may be exempt in
    the proportion in which the revenue is spent on own housing needs within three years
    (ulga mieszkaniowa, art. 21 ust. 1 pkt 131).
    """
    free_from = date(acquired_on.year + 6, 1, 1)
    revenue = sale_price - sale_costs
    income = revenue - acquisition_cost - improvements
    if sold_on >= free_from:
        return {"taxable": False, "tax": 0.0, "free_from": free_from.isoformat(),
                "explanation": f"Sprzedaż po upływie 5 lat od końca roku nabycia ({acquired_on.year}): brak PIT."}
    if income <= 0:
        return {"taxable": True, "tax": 0.0, "income": round(income, 2), "free_from": free_from.isoformat(),
                "explanation": "Brak dochodu (strata), PIT 0 zł. Zeznanie PIT-39 nadal trzeba złożyć."}
    exempt_share = min(1.0, max(0.0, own_housing_spend / revenue)) if revenue > 0 else 0.0
    taxable_income = income * (1 - exempt_share)
    tax = round(taxable_income * RATES["pit_rate"])
    return {"taxable": True, "income": round(income, 2), "exempt_share": round(exempt_share, 4), "taxable_income": round(taxable_income, 2),
            "tax": float(tax), "free_from": free_from.isoformat(),
            "explanation": (f"Sprzedaż przed {free_from.isoformat()}: 19% PIT od dochodu. "
                            + (f"Ulga mieszkaniowa zwalnia {round(100 * exempt_share)}% dochodu. " if exempt_share else "")
                            + "Rozliczenie w PIT-39 do 30 kwietnia następnego roku.")}
