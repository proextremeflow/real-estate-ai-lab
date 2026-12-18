# Coastal platform ("Wybrzeże AI") — version 0.2

A web app for property on the Polish Baltic coast, from Świnoujście to Krynica Morska. It covers garages, parking spaces, apartments, houses, holiday homes, commercial units and four kinds of plots.

## Run it

```bash
python -m pip install -e ".[dev]"
python -m real_estate_ai.platform --dev            # http://127.0.0.1:8000, data in data/platform.sqlite3
REAI_ADMIN_EMAILS=you@example.com python -m real_estate_ai.platform --dev   # that account becomes a moderator
python -m pytest -q                                # 75 tests
```

On first start the app seeds a **synthetic** coastal market (2,400 offers and 1,200 transactions, clearly labelled as such) so that every feature works offline. Real data comes from the connectors (docs/DATA_SOURCES.md) and from ads placed on the portal.

`--dev` allows the session cookie over plain http on localhost. In production run behind HTTPS without `--dev`, and set `ANTHROPIC_API_KEY` if the advisor should use Claude.

## Features

| Area | What it does | Code |
| --- | --- | --- |
| Search | Polish natural-language queries ("dom do 900 tys. 2 km od morza w Ustce") become visible filters; list and map; sorting by deal score | `platform/nlsearch.py`, `api.py /api/search` |
| AI valuation (AVM) | All ten property types. A hedonic ridge model of log price per m² gives an 80 % interval calibrated on cross-validated residuals, comparable offers, nearby transactions and the factors behind the result. Asking and transaction prices are kept separate. A parcel can be valued by its number (ULDK). | `platform/avm.py` |
| Deal finder | An offer is a deal when it is ≥ 15 % below the model's out-of-fold estimate and below the lower bound of the interval. Prices more than 45 % below are flagged as possible scams instead. Price cuts and days on the market are taken into account. | `platform/deals.py` |
| Market | Median asking and transaction price per m² by type, per locality and quarter | `/api/market/{locality}` |
| Advisor | Q&A grounded in a knowledge base that cites the law. Covers the land register, coastal technical and protective belts, zoning (MPZP/WZ/general plan), flood risk, Natura 2000, agricultural land and KOWR, energy certificates, developers, short-term rentals and scams. Optionally phrased by Claude from the same material. Also step-by-step buying and selling, due-diligence checklists per property, purchase costs and the tax on a sale. | `platform/advisor.py`, `platform/costs.py` |
| Portal | Accounts, placing ads, price changes (with history), withdrawing ads and saved searches with alerts. Ad rules: energy indicators, business seller data and NIP check, developer price-list link, land-register (KW) check digit, marking staged photos. Scam signals hold an ad for a moderator. | `platform/rules.py`, `/api/ads` |
| Trust & safety (DSA) | Notice and action with good-faith confirmation, human moderation with a statement of reasons, transparency counts and an audit log | `/api/listings/{id}/notice`, `/api/admin/*`, `/api/transparency` |
| Privacy (RODO) | Data export (JSON), account deletion, only a session cookie, optional marketing consent | `/api/me/export`, `DELETE /api/me` |
| Sources | Registry of sources with their legal basis, a polite fetcher (robots.txt, allow list, blocked portals) and one-off analysis of a pasted link through schema.org data | `platform/connectors/` |

## Architecture

```
browser SPA (web/static: app.js, styles.css, Leaflet + OSM tiles)
      │  JSON over same-origin fetch, CSRF header, CSP
FastAPI app (platform/api.py)
      ├── nlsearch ── deals ── avm (fitted on start, refitted when listings change)
      ├── advisor (knowledge base, optional Claude) ── costs
      ├── rules (ad validation, moderation signals)
      ├── connectors (ULDK, RCN WFS, dane.gov.pl, OSM; fetcher policy)
      └── store (SQLite: listings, price history, users, sessions, searches, notices, audit)
```

The earlier baseline (`real_estate_ai.valuation`, `search`, `web_demo`) stays unchanged and tested.

## Quality figures (synthetic market, 18.12.2026)

- Valuation: median absolute error in 5-fold cross-validation 5.9–6.2 % (three seeds). Share of fresh synthetic offers inside the 80 % interval: tested to be between 68 % and 90 %. That set includes the 10 % of offers planted far off the market.
- Deal finder: recall 0.93–0.97 and precision 0.68–0.73 against planted bargains (three seeds). The model recovers the sea-distance effect and the transaction/asking ratio (0.93) used to generate the data.

These numbers show the method works on data whose rules are known. They say nothing yet about the real market; that needs RCN transactions and real offers.
