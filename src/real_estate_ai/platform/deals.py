"""Opportunity finder: compares each active offer with the model's fair value and its own history.

A deal is an offer priced clearly below the model's held-out estimate and below the lower end
of its calibrated range. Offers that are far too cheap are flagged as suspicious instead: that
pattern is typical of scams and of data-entry errors, not of bargains.
"""
from __future__ import annotations

from datetime import date

from .avm import AVM

DEAL_DISCOUNT = 0.15
GOOD_DISCOUNT = 0.05
SUSPICIOUS = 0.45


def score_offer(avm: AVM, offer: dict, history: list[tuple[str, float]] | None = None, *, as_of: date | None = None) -> dict:
    fair, low, high = avm.fair_value(offer)
    price = offer["price_pln"]
    discount = 1 - price / fair
    history = history or []
    first = history[0][1] if history else price
    cuts = sum(1 for (_, a), (_, b) in zip(history, history[1:]) if b < a)
    cut_pct = round(100 * (1 - price / first), 1) if first > price else 0.0
    as_of = as_of or date.today()
    days = (as_of - date.fromisoformat(offer.get("first_seen") or offer["observed_on"])).days
    flags = []
    if discount >= SUSPICIOUS:
        flags.append("Cena o ponad 45% niższa od rynku: możliwy błąd albo oszustwo. Nie wpłacaj zaliczki przed oględzinami i sprawdzeniem księgi wieczystej.")
    if offer["property_type"] in ("apartment", "house", "holiday_home", "commercial") and not (offer.get("energy") or {}).get("ep") and not (offer.get("energy") or {}).get("none_declared"):
        flags.append("Brak danych ze świadectwa charakterystyki energetycznej w ogłoszeniu.")
    if discount >= SUSPICIOUS:
        label = "podejrzanie tanio"
    elif discount >= DEAL_DISCOUNT and price < low * 1.02:
        label = "okazja"
    elif discount >= GOOD_DISCOUNT:
        label = "dobra cena"
    elif discount <= -0.10:
        label = "powyżej rynku"
    else:
        label = "cena rynkowa"
    score = 50 + 180 * discount + 4 * min(cuts, 2) + (5 if days > 90 else 0)
    if label == "podejrzanie tanio":
        score = min(score, 40)
    reasons = [f"Szacunek modelu: {round(fair, -3):,.0f} zł (80%: {round(low, -3):,.0f}–{round(high, -3):,.0f} zł).".replace(",", " "),
               f"Cena ofertowa {'niższa' if discount > 0 else 'wyższa'} o {abs(round(100 * discount, 1))}%."]
    if cuts:
        reasons.append(f"Obniżki ceny: {cuts}, łącznie {cut_pct}% od pierwszej ceny.")
    if days > 90:
        reasons.append(f"Ogłoszenie widoczne od {days} dni: sprzedający może być skłonny do negocjacji.")
    return {"id": offer["id"], "label": label, "score": round(max(0, min(100, score))), "discount_pct": round(100 * discount, 1),
            "fair_pln": round(fair, -2), "low_pln": round(low, -2), "high_pln": round(high, -2), "price_cuts": cuts,
            "cut_pct": cut_pct, "days_listed": days, "flags": flags, "reasons": reasons}


def rank_deals(avm: AVM, offers: list[dict], histories: dict[str, list[tuple[str, float]]], *, as_of: date | None = None,
               include_suspicious: bool = False, limit: int = 30) -> list[dict]:
    out = []
    for o in offers:
        if o["price_kind"] != "asking" or o["status"] != "active":
            continue
        s = score_offer(avm, o, histories.get(o["id"]), as_of=as_of)
        if s["label"] == "okazja" or (include_suspicious and s["label"] == "podejrzanie tanio"):
            out.append({**s, "listing": o})
    out.sort(key=lambda d: (-d["score"], d["id"]))
    return out[:limit]
