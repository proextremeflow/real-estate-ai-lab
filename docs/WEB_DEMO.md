# Local property browser — prototype

Run from the repository root in an environment with the existing package installed:
`python -m real_estate_ai.web_demo --data data/samples/synthetic_listings.csv`.
The localhost URL is printed by the server. No new dependencies. Only synthetic records are accepted. It uses the existing validated filter engine with pagination, source/date disclosure and separate asking/transaction prices. No valuation, real listings, map, authentication or AI integration is claimed.

This is a local-only engineering demo, not a deployable service. Do not bind it to a public interface. Next: verify end-to-end, add an authorized real-data importer with source provenance and design a production API.

New pytest cases cover price-kind separation, HTML escaping and invalid queries. Full tests and browser run pending; no claim of execution in this commit.
