"""Rules for publishing an ad on the portal, and automatic moderation signals.

Legal basis (Poland / EU, checked 18.12.2026):
- Energy performance: if a certificate exists, the ad gives EP, EK and EU (ustawa o charakterystyce
  energetycznej budynków, art. 13); the platform asks every seller of a building or a unit to
  either enter them or declare that no certificate exists yet.
- Developers: offer prices must match the price list published on the developer's website and in
  dane.gov.pl (jawność cen, in force since 11.07.2025); the ad links to that price list.
- Business sellers: name, address, NIP and contact (DSA art. 30 traceability of traders, applied
  as good practice to all business ads).
- Visualisations: digitally staged or AI-altered photos must be marked (unfair commercial practices).
Automatic flags never remove an ad by themselves: they send it to a moderator, who decides and
gives a statement of reasons (DSA art. 17).
"""
from __future__ import annotations

import re

from .catalog import BUILDING_TYPES, CONDITIONS, PLOT_TYPES, PROPERTY_TYPES, ZONING
from .geo import BY_SLUG

KW_VALUES = {**{str(d): d for d in range(10)}, "X": 10, "A": 11, "B": 12, "C": 13, "D": 14, "E": 15, "F": 16, "G": 17, "H": 18,
             "I": 19, "J": 20, "K": 21, "L": 22, "M": 23, "N": 24, "O": 25, "P": 26, "R": 27, "S": 28, "T": 29, "U": 30,
             "W": 31, "Y": 32, "Z": 33}
SCAM_PATTERNS = [r"zaliczk\w* przed", r"western union", r"moneygram", r"przeslij kod", r"blik", r"jestem za granic", r"kryptowalut",
                 r"wylacznie przez (whatsapp|telegram)", r"klucze wysle", r"kurier.*klucz"]
PESEL = re.compile(r"\b\d{11}\b")
_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")


def kw_check_digit(court: str, number: str) -> int:
    """Check digit of a land and mortgage register number (KW), e.g. GD1G/00012345/?.
    Weights 1, 3, 7 repeated over the 4 characters of the court code and the 8 digits."""
    chars = (court.upper() + number)
    if len(chars) != 12 or any(c not in KW_VALUES for c in chars):
        raise ValueError("Niepoprawny numer KW")
    weights = (1, 3, 7) * 4
    return sum(KW_VALUES[c] * w for c, w in zip(chars, weights)) % 10


def valid_kw(text: str) -> bool:
    m = re.fullmatch(r"\s*([A-Z0-9]{4})/(\d{8})/(\d)\s*", text.upper())
    return bool(m) and kw_check_digit(m.group(1), m.group(2)) == int(m.group(3))


def validate_ad(ad: dict) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings). Errors block publication."""
    errors, warnings = [], []
    kind = ad.get("property_type")
    if kind not in PROPERTY_TYPES:
        errors.append("Wybierz typ nieruchomości.")
    if ad.get("locality") not in BY_SLUG:
        errors.append("Wybierz miejscowość z listy.")
    title = (ad.get("title") or "").strip()
    if not 10 <= len(title) <= 120:
        errors.append("Tytuł: od 10 do 120 znaków.")
    if len((ad.get("description") or "").strip()) < 40:
        errors.append("Opis: co najmniej 40 znaków.")
    try:
        price, area = float(ad.get("price_pln")), float(ad.get("area_m2"))
        if price <= 0 or area <= 0:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Podaj dodatnią cenę i powierzchnię.")
    if ad.get("condition") and ad["condition"] not in CONDITIONS:
        errors.append("Nieznany stan nieruchomości.")
    energy = ad.get("energy") or {}
    if kind in BUILDING_TYPES - {"garage"}:
        has = all(isinstance(energy.get(k), (int, float)) and energy[k] > 0 for k in ("ep", "ek", "eu"))
        if not has and not energy.get("none_declared"):
            errors.append("Podaj wskaźniki EP, EK i EU ze świadectwa charakterystyki energetycznej albo zaznacz, że świadectwa jeszcze nie sporządzono.")
        if energy.get("none_declared"):
            warnings.append("Przy sprzedaży trzeba przekazać kupującemu świadectwo charakterystyki energetycznej.")
    if kind in PLOT_TYPES and (ad.get("features") or {}).get("zoning") not in ZONING:
        errors.append("Dla działki wskaż: MPZP, warunki zabudowy albo brak planu.")
    seller = ad.get("seller") or {}
    if seller.get("type") == "business":
        for field, label in (("name", "nazwę firmy"), ("address", "adres"), ("nip", "NIP"), ("contact", "kontakt")):
            if not (seller.get(field) or "").strip():
                errors.append(f"Sprzedawca firmowy: podaj {label} (identyfikowalność przedsiębiorcy, DSA art. 30).")
        if seller.get("nip") and not valid_nip(seller["nip"]):
            errors.append("Niepoprawny NIP.")
        if seller.get("developer") and not (seller.get("price_list_url") or "").startswith("https://"):
            errors.append("Deweloper: podaj adres strony z cennikiem (jawność cen mieszkań).")
    elif seller.get("type") != "private":
        errors.append("Wskaż, czy sprzedajesz jako osoba prywatna, czy firma.")
    if ad.get("kw") and not valid_kw(ad["kw"]):
        errors.append("Numer księgi wieczystej ma niepoprawną cyfrę kontrolną.")
    if ad.get("photos_edited") and not ad.get("photos_edited_disclosed"):
        errors.append("Zdjęcia wirtualnie zaaranżowane lub zmienione przez AI trzeba oznaczyć w ogłoszeniu.")
    for field in ("title", "description"):
        if PESEL.search(ad.get(field) or ""):
            warnings.append("Usuń z treści numery wyglądające na PESEL (dane osobowe).")
    return errors, warnings


def moderation_flags(ad: dict, valuation_mid: float | None = None) -> list[str]:
    text = ((ad.get("title") or "") + " " + (ad.get("description") or "")).casefold().translate(_FOLD)
    flags = [f"Podejrzana fraza: „{p}”" for p in SCAM_PATTERNS if re.search(p, text)]
    if valuation_mid and float(ad.get("price_pln") or 0) < 0.55 * valuation_mid:
        flags.append("Cena poniżej 55% wyceny modelu (możliwe oszustwo lub błąd).")
    return flags


def valid_nip(nip: str) -> bool:
    digits = re.sub(r"\D", "", nip)
    if len(digits) != 10:
        return False
    weights = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    check = sum(int(d) * w for d, w in zip(digits, weights)) % 11
    return check != 10 and check == int(digits[9])
