# Legal requirements and how the platform meets them (checked 18.12.2026)

Not legal advice: the requirements were mapped to features by the engineering team. A lawyer must review this and the draft documents in `web/static/legal/` before launch.

| Requirement | Source | Implementation |
| --- | --- | --- |
| A valuation is not an appraisal report | ustawa o gospodarce nieruchomościami (only a licensed valuer issues an operat szacunkowy) | Every valuation says so (`avm.DISCLAIMER`); the terms of service repeat it |
| Energy certificate data in ads | ustawa o charakterystyce energetycznej budynków, art. 11 and 13 | Ads for buildings and units need EP, EK and EU, or a declaration that no certificate exists yet (`rules.validate_ad`) |
| Developers' price transparency | ustawa o ochronie praw nabywcy lokalu, in force 11.07.2025 | Developer ads must link to the price list; dane.gov.pl price lists can be imported |
| Notice and action, statement of reasons, transparency | DSA (Reg. (EU) 2022/2065), art. 15, 16, 17 | Report button with good-faith confirmation; a human decides with a written statement; counts at `/api/transparency`; audit log |
| Traceability of traders | DSA art. 30 | Business sellers give name, address, NIP (checked) and contact |
| Transparency of AI | AI Act (Reg. (EU) 2024/1689), art. 50 | Advisor answers are labelled as generated automatically; the page "Jak działa AI" explains the valuation, deals, search and moderation. The valuation is not used to assess people (not a high-risk use) |
| Misleading images | ustawa o przeciwdziałaniu nieuczciwym praktykom rynkowym | Staged or AI-altered photos must be marked |
| Personal data | RODO / GDPR | Data minimisation (no tracking cookies), passwords hashed with scrypt, export (art. 15/20), deletion (art. 17), separate optional marketing consent, PESEL-like numbers flagged in ads. Map tiles come from OSM servers, which receive the user's IP address (stated in the privacy policy) |
| Security | good practice, NIS2 if applicable | CSP without inline scripts, CSRF header, HttpOnly SameSite=Strict cookies, rate limits on login, reports and link analysis, HTTPS-only fetcher, path-safe static files |
| Data sources | database sui generis right, terms of the portals | See DATA_SOURCES.md: no crawling of listing portals |
| Tax and cost figures | ustawa o PCC, rozporządzenie on the notarial fee, ustawa o kosztach sądowych, ustawa o PIT | One table of rates in `costs.RATES`, with the date it was checked. The top cap of the notarial fee changed on 05.11.2026 and must be verified before relying on amounts above 2 mln zł |
| Brokerage | ustawa o gospodarce nieruchomościami (pośrednictwo) | The platform is not a broker; if brokerage or transaction services are added: an agent's civil-liability insurance, a written brokerage contract and AML obligations (ustawa o przeciwdziałaniu praniu pieniędzy) must be analysed first |

## Open questions for the owner and a lawyer

1. Service provider details, contact point (DSA art. 11–12), complaint handling and out-of-court dispute settlement.
2. Whether to seek partner agreements with Otodom and OLX (API access) and with developers.
3. Retention periods for notices, moderation decisions and logs.
4. Whether any paid features or broker services are planned (they change obligations: consumer law, AML).
