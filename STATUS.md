# Status

Last verified: 2026-12-18 (Linux, Python 3.13, headless Chromium).

| Item | State |
|---|---|
| Validated listing schema, synthetic data, baselines, temporal evaluation (0.1) | Done, tested |
| Coastal platform web app: search, natural-language Polish queries, map | Done, tested (API and browser) |
| AVM for all ten property types with calibrated 80 % intervals | Done, tested on synthetic data only |
| Deal finder, scam signals | Done, tested on synthetic data (recall 0.93–0.97, precision 0.68–0.73) |
| Advisor, process steps, checklists, purchase costs, sale tax | Done, tested; Claude path tested with a mocked API |
| Portal: accounts, ads with legal checks, moderation (DSA), RODO export and deletion | Done, tested |
| Connectors RCN, ULDK, dane.gov.pl, OSM; polite fetcher | Parsers tested on fixtures; **not run against live services** |
| Real data, deployment, legal review of draft documents | Not started |

`python -m pytest`: 75 tests pass (32 from 0.1, 43 new).

## Decisions needed

1. Legal entity data and lawyer review of the draft terms, privacy policy and DSA pages.
2. Partner agreements for portal data (Otodom, OLX) — or stay with open data and own ads.
3. Hosting (EU), domain, e-mail for alerts; whether to enable Claude for the advisor (API costs).
4. Licence for the repository code.
