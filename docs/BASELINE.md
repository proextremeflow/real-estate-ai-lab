# Data schema and price baseline

Covers roadmap steps 1 to 3 on **synthetic data only**. Nothing here says anything about a real market, and no result is a property valuation.

## Run

```sh
python -m pip install -e ".[dev]"
python -m pytest
python -m real_estate_ai generate --seed 1 --count 3000 --out /tmp/synthetic.csv
python -m real_estate_ai evaluate --data /tmp/synthetic.csv --cutoff 2026-06-01 --price-kind asking
```

No third-party runtime dependencies.

## CSV schema

Exactly these columns; extra columns are refused so that personal data cannot ride along unnoticed. Do not include addresses or names.

| Column | Rule |
|---|---|
| `id` | non-empty, unique in the file |
| `city` | non-empty |
| `property_type` | `apartment` or `house` |
| `area_m2` | positive decimal |
| `rooms` | integer, at least 1 |
| `condition` | free text, may be empty |
| `price_pln` | positive decimal |
| `price_kind` | `asking` or `transaction`; never mixed in an estimate |
| `observed_on` | `YYYY-MM-DD` |
| `source` | non-empty; `synthetic` for made-up rows |

A file with one bad row is rejected as a whole, with the line number.

## Methods

Both use only observations of the same city, property type and price kind, dated **before** the valuation date, and give no answer with fewer than 5.

- `city_median`: median price per m² of all of them, times the area.
- `similarity`: up to 10 closest within ±25 % of the area. Distance = relative area difference + 0.1 per room of difference + 0.1 if the condition differs.

The range is the lower and upper quartile of the comparables. It is **not** a calibrated prediction interval. An estimate reports the comparables used, the newest data date, the model version and whether any input was synthetic.

## Evaluation

Temporal split: learn from before the cutoff, score on the cutoff date and later. MAE in PLN, MAPE, share of true prices inside the range, and how many items could be estimated.

Result on 3000 synthetic rows (seed 1, cutoff 2026-06-01), run 2026-12-08:

| Price kind | Method | Tested | MAE PLN | MAPE % | In range % |
|---|---|---|---|---|---|
| asking | city_median | 492 | 99 421 | 12.3 | 43.7 |
| asking | similarity | 492 | 71 190 | 8.3 | 37.2 |
| transaction | city_median | 308 | 81 173 | 11.7 | 45.5 |
| transaction | similarity | 308 | 59 799 | 8.2 | 45.8 |

These numbers only show that the pipeline works: the generator's rules decide them. The generated prices drift upward over time and neither method corrects for it, which is one reason the range covers fewer than half of the later prices.

## Not done

- No real data source. Sources and licences are an open decision (see [PRODUCT_CONCEPT.md](PRODUCT_CONCEPT.md)).
- No geocoding (roadmap step 2): it needs a chosen provider or dataset.
- No standard-of-finish field beyond `condition`.
- No trend correction, hedonic model or gradient boosting (step 4).
