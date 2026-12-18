"""Advisor: buying and selling guidance, due-diligence checklists and a grounded Q&A.

The knowledge base below is short, written for this product, and cites the law it rests on.
Answers are built from it and from the platform's own data (valuation, deal score, costs). A
language model (Anthropic Claude) can rephrase and combine those grounded pieces when an API key
is configured; it is told to use only the supplied material. Without a key the advisor works
fully offline. Every AI answer is labelled as such (AI Act, art. 50) and is not legal advice.
"""
from __future__ import annotations

import json
import os
import re

import httpx

from .catalog import PLOT_TYPES, PROPERTY_TYPES

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

KB: list[dict] = [
    {"id": "kw", "title": "Księga wieczysta", "tags": "ksiega wieczysta kw dzial hipoteka sluzebnosc wlasciciel obciazenia ekw",
     "text": "Sprawdź księgę wieczystą w Elektronicznych Księgach Wieczystych (ekw.ms.gov.pl): dział II (kto jest właścicielem, "
             "czy zgadza się ze sprzedającym), dział III (służebności, prawa osób trzecich, roszczenia, ostrzeżenia o egzekucji) "
             "i dział IV (hipoteki). Zapytaj o wzmianki o wnioskach w toku.", "law": "ustawa o księgach wieczystych i hipotece"},
    {"id": "coast-belt", "title": "Pas techniczny i ochronny nad morzem", "tags": "pas techniczny ochronny nadbrzezny morze plaza wydma urzad morski budowa brzeg",
     "text": "Działka tuż przy brzegu może leżeć w pasie technicznym lub ochronnym (pas nadbrzeżny). W pasie technicznym "
             "korzystanie z gruntu do innych celów niż ochrona brzegu wymaga udziału dyrektora urzędu morskiego, a w pasie ochronnym "
             "inwestycje uzgadnia się z nim. Zanim kupisz, sprawdź granice pasów w zarządzeniu właściwego urzędu morskiego "
             "(Szczecin albo Gdynia) i zapytaj gminę o MPZP.", "law": "ustawa o obszarach morskich RP i administracji morskiej, art. 36–37"},
    {"id": "zoning", "title": "Plan miejscowy, warunki zabudowy, plan ogólny", "tags": "mpzp plan miejscowy wz warunki zabudowy plan ogolny budowa dzialka budowlana przeznaczenie",
     "text": "Przeznaczenie działki sprawdzisz w miejscowym planie (MPZP) w urzędzie gminy lub na Geoportalu; bez planu potrzebna jest "
             "decyzja o warunkach zabudowy. Po reformie planowania gminy uchwalają plany ogólne, które wpływają na możliwość wydania WZ. "
             "Poproś gminę o wypis i wyrys z planu.", "law": "ustawa o planowaniu i zagospodarowaniu przestrzennym"},
    {"id": "flood", "title": "Ryzyko powodzi i erozji", "tags": "powodz zalanie erozja sztorm cofka isok ryzyko woda",
     "text": "Sprawdź mapy zagrożenia i ryzyka powodziowego (ISOK, Wody Polskie) oraz cofkę na zalewach. Przy pierwszej linii brzegowej "
             "zapytaj o ochronę brzegu i historię podmyć; to wpływa na ubezpieczenie i wartość.", "law": "Prawo wodne"},
    {"id": "nature", "title": "Natura 2000 i ochrona przyrody", "tags": "natura 2000 park narodowy rezerwat ochrona przyrody wolinski slowinski",
     "text": "Wiele terenów nadmorskich leży w obszarach Natura 2000 albo w otulinie parków narodowych (Woliński, Słowiński). "
             "To może ograniczać zabudowę i wymagać oceny oddziaływania na środowisko.", "law": "ustawa o ochronie przyrody"},
    {"id": "agri", "title": "Działka rolna: ograniczenia obrotu", "tags": "rolna rolnik kowr pierwokup ustroj rolny nieruchomosc rolna hektar",
     "text": "Nabycie nieruchomości rolnej podlega ustawie o kształtowaniu ustroju rolnego: zależnie od powierzchni i nabywcy "
             "może być potrzebna zgoda Dyrektora Generalnego KOWR, a KOWR może mieć prawo pierwokupu lub nabycia. Ustal status działki "
             "(ewidencja gruntów, MPZP) i skonsultuj z notariuszem przed umową przedwstępną.", "law": "ustawa o kształtowaniu ustroju rolnego"},
    {"id": "energy", "title": "Świadectwo charakterystyki energetycznej", "tags": "swiadectwo energetyczne charakterystyka ep eu ek klasa energetyczna ogloszenie",
     "text": "Sprzedający budynek lub lokal przekazuje kupującemu świadectwo charakterystyki energetycznej. Jeśli świadectwo sporządzono, "
             "ogłoszenie podaje wskaźniki zapotrzebowania na energię (EP, EK, EU). Kupujący nie może zrzec się prawa do świadectwa.",
     "law": "ustawa o charakterystyce energetycznej budynków, art. 11 i 13"},
    {"id": "costs", "title": "Koszty zakupu", "tags": "koszty pcc podatek notariusz taksa oplaty sadowe wypisy prowizja",
     "text": "Na rynku wtórnym płacisz 2% PCC (zwolnienie przy pierwszym mieszkaniu lub domu), taksę notarialną z VAT, opłaty sądowe "
             "za wpisy do księgi wieczystej i wypisy aktu. Kalkulator na platformie liczy maksymalne kwoty.", "law": "ustawa o PCC; rozporządzenie w sprawie taksy notarialnej"},
    {"id": "sale-tax", "title": "Podatek przy sprzedaży", "tags": "sprzedaz podatek pit 5 lat ulga mieszkaniowa dochod pit-39",
     "text": "Sprzedaż przed upływem 5 lat od końca roku nabycia to dochód opodatkowany 19% (PIT-39). Ulga mieszkaniowa zwalnia dochód, "
             "jeśli w ciągu 3 lat wydasz przychód na własne cele mieszkaniowe.", "law": "ustawa o PIT, art. 10 ust. 1 pkt 8, art. 21 ust. 1 pkt 131"},
    {"id": "developer", "title": "Zakup od dewelopera", "tags": "deweloper rynek pierwotny umowa deweloperska rachunek powierniczy dfg prospekt jawnosc cen cennik",
     "text": "Przy rynku pierwotnym poproś o prospekt informacyjny, sprawdź rachunek powierniczy i Deweloperski Fundusz Gwarancyjny. "
             "Deweloperzy publikują ceny ofertowe i ich historię na swojej stronie oraz w dane.gov.pl; porównaj cenę z ogłoszenia z cennikiem.",
     "law": "ustawa o ochronie praw nabywcy lokalu mieszkalnego lub domu jednorodzinnego oraz o DFG"},
    {"id": "rental", "title": "Wynajem krótkoterminowy nad morzem", "tags": "najem krotkoterminowy wynajem turysci airbnb booking zwrot inwestycja wspolnota",
     "text": "Przed zakupem pod wynajem sprawdź regulamin wspólnoty i uchwały gminy, sezonowość obłożenia, opłatę miejscową lub uzdrowiskową "
             "i obowiązki rejestracyjne usług hotelarskich. Unijne rozporządzenie o najmie krótkoterminowym wprowadza rejestrację w gminach.",
     "law": "ustawa o usługach hotelarskich; rozporządzenie (UE) 2024/1028"},
    {"id": "scam", "title": "Bezpieczeństwo i oszustwa", "tags": "oszustwo zaliczka przelew podejrzane bezpieczenstwo falszywe ogloszenie",
     "text": "Nie wpłacaj zaliczek przed oględzinami i sprawdzeniem księgi wieczystej. Umowę przedwstępną zawieraj najlepiej u notariusza; "
             "zadatek wpłacaj na rachunek wskazany w umowie, nie na prośbę z komunikatora.", "law": "Kodeks cywilny, art. 389–394"},
    {"id": "garage", "title": "Garaż i miejsce parkingowe", "tags": "garaz miejsce parkingowe postojowe hala garazowa udzial wspolnota",
     "text": "Miejsce w hali garażowej to często udział w lokalu niemieszkalnym z umową quoad usum; garaż wolnostojący bywa na gruncie "
             "gminy (dzierżawa) albo w użytkowaniu wieczystym. Sprawdź, co dokładnie kupujesz i jakie są opłaty.", "law": "ustawa o własności lokali"},
]

PROCESS = {
    "buy": [
        {"step": "Budżet i finansowanie", "detail": "Policz koszty (kalkulator), sprawdź zdolność kredytową i wkład własny."},
        {"step": "Wyszukiwanie i wycena", "detail": "Porównaj ofertę z wyceną modelu i transakcjami z RCN."},
        {"step": "Oględziny", "detail": "Stan techniczny, wilgoć i zasolenie przy morzu, instalacje, dojazd zimą i latem."},
        {"step": "Sprawdzenie prawne", "detail": "Księga wieczysta, MPZP/WZ, pas nadbrzeżny, Natura 2000, ryzyko powodzi, świadectwo energetyczne."},
        {"step": "Negocjacje", "detail": "Argumenty z wyceny, historii ceny i czasu na rynku."},
        {"step": "Umowa przedwstępna", "detail": "Najlepiej w formie aktu notarialnego; zadatek albo zaliczka z jasnymi warunkami."},
        {"step": "Kredyt i umowa przyrzeczona", "detail": "Decyzja kredytowa, akt notarialny, PCC i opłaty pobiera notariusz."},
        {"step": "Odbiór", "detail": "Protokół zdawczo-odbiorczy, liczniki, klucze, zmiana umów na media."},
    ],
    "sell": [
        {"step": "Wycena", "detail": "Wycena modelu i porównanie z transakcjami; ustal cenę wywoławczą i minimalną."},
        {"step": "Dokumenty", "detail": "Odpis KW, świadectwo charakterystyki energetycznej, zaświadczenia (brak zameldowań, brak zaległości), wypis z MPZP dla działek."},
        {"step": "Ogłoszenie", "detail": "Zdjęcia bez wprowadzających w błąd zmian (oznacz wizualizacje), wskaźniki energetyczne, rzetelny opis."},
        {"step": "Prezentacje i negocjacje", "detail": "Odpowiadaj na pytania kupujących, zbieraj oferty."},
        {"step": "Umowa przedwstępna i akt", "detail": "Notariusz, zadatek, termin wydania."},
        {"step": "Podatek", "detail": "Jeśli sprzedajesz przed upływem 5 lat od końca roku nabycia: PIT-39 (kalkulator)."},
    ],
}


def _fold(text: str) -> str:
    return text.casefold().translate(_FOLD)


def checklist(subject: dict) -> list[dict]:
    """Due-diligence items for a property, most specific first."""
    kind = subject.get("property_type")
    sea = subject.get("distance_to_sea_m")
    ids = ["kw"]
    if sea is not None and sea < 500:
        ids.append("coast-belt")
    if kind in PLOT_TYPES or kind in ("house", "holiday_home"):
        ids += ["zoning", "nature"]
    if kind == "plot_agricultural":
        ids.append("agri")
    if sea is not None and sea < 1500:
        ids.append("flood")
    if kind in ("apartment", "house", "holiday_home", "commercial"):
        ids.append("energy")
    if kind in ("garage", "parking"):
        ids.append("garage")
    if kind in ("apartment", "holiday_home"):
        ids.append("rental")
    ids += ["costs", "scam"]
    by_id = {e["id"]: e for e in KB}
    return [by_id[i] for i in dict.fromkeys(ids)]


def retrieve(question: str, k: int = 3) -> list[dict]:
    words = set(re.findall(r"[a-z0-9]+", _fold(question)))
    scored = []
    for e in KB:
        tags = set(e["tags"].split())
        hit = sum(1 for w in words for t in tags if len(w) >= 3 and (w.startswith(t[:5]) or t.startswith(w[:5])))
        if hit:
            scored.append((hit, e))
    scored.sort(key=lambda t: -t[0])
    return [e for _, e in scored[:k]]


def answer(question: str, context: dict | None = None, *, client: httpx.Client | None = None) -> dict:
    """Grounded answer. Uses Claude when ANTHROPIC_API_KEY is set, otherwise the knowledge base."""
    if not question.strip():
        raise ValueError("Pytanie jest puste")
    context = context or {}
    notes = retrieve(question)
    if context.get("property_type"):
        notes = notes + [e for e in checklist(context) if e not in notes][:2]
    if not notes:
        notes = [e for e in KB if e["id"] in ("kw", "costs")]
    sources = [{"id": e["id"], "title": e["title"], "law": e["law"]} for e in notes]
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            text = _ask_claude(question, context, notes, key, client)
            return {"answer": text, "sources": sources, "engine": "claude", "ai_generated": True, "disclaimer": _DISCLAIMER}
        except (httpx.HTTPError, KeyError, ValueError):
            pass   # fall back to the offline answer
    parts = [f"**{e['title']}.** {e['text']} _(Podstawa: {e['law']}.)_" for e in notes]
    if context.get("valuation"):
        v = context["valuation"]
        parts.insert(0, f"Wycena modelu: {v.get('mid_pln'):,.0f} zł (80%: {v.get('low_pln'):,.0f}–{v.get('high_pln'):,.0f} zł).".replace(",", " "))
    return {"answer": "\n\n".join(parts), "sources": sources, "engine": "baza wiedzy", "ai_generated": True, "disclaimer": _DISCLAIMER}


_DISCLAIMER = "Odpowiedź wygenerowana automatycznie na podstawie bazy wiedzy platformy. To informacja, nie porada prawna ani podatkowa."
MODEL = os.environ.get("REAI_CLAUDE_MODEL", "claude-sonnet-5-5")


def _ask_claude(question: str, context: dict, notes: list[dict], key: str, client: httpx.Client | None) -> str:
    system = ("Jesteś doradcą platformy nieruchomości na polskim wybrzeżu. Odpowiadasz po polsku, zwięźle, wyłącznie na podstawie "
              "MATERIAŁÓW i KONTEKSTU. Nie wymyślaj liczb, przepisów ani ofert. Jeśli materiały nie wystarczają, powiedz, co sprawdzić "
              "i u kogo (notariusz, gmina, urząd morski, rzeczoznawca). Nie udzielasz porady prawnej ani podatkowej.")
    content = json.dumps({"pytanie": question, "kontekst": context, "materialy": notes}, ensure_ascii=False)
    http = client or httpx.Client(timeout=30)
    r = http.post("https://api.anthropic.com/v1/messages",
                  headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                  json={"model": MODEL, "max_tokens": 900, "system": system, "messages": [{"role": "user", "content": content}]})
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")


def type_label(kind: str) -> str:
    return PROPERTY_TYPES.get(kind, {}).get("label", kind)
