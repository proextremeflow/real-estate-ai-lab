# Status

Last verified: 2026-12-08.

| Item | State |
|---|---|
| Validated listing schema and CSV import/export | Done, tested |
| Synthetic data generator and 200-row sample | Done, tested |
| Price per m² and similarity baselines | Done, tested on synthetic data only |
| Temporal split with MAE and MAPE | Done, tested |
| Real data, geocoding, UI, AI explanations | Not started |

`python -m pytest`: 32 tests pass on Python 3.11 and 3.13.

## Decisions needed

1. Which data sources, under which licences?
2. Pilot region and a single price definition (asking or transaction).
3. Language of new documentation: existing documents are Polish, new ones are English.
