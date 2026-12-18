# Data sources and the law (checked 18.12.2026)

| Source | Use | Legal basis / licence | State in code |
| --- | --- | --- | --- |
| Rejestr Cen Nieruchomości (GUGiK), WFS `https://mapy.geoportal.gov.pl/wss/service/rcn` | transaction prices of flats, plots and built plots | Public and free of charge since 13.02.2026 (amendment of Prawo geodezyjne i kartograficzne) | `connectors/official.py: rcn_transactions, parse_rcn_gml`. **Verify** layer names and attribute names with GetCapabilities and DescribeFeatureType; the mapping is in `RCN_FIELDS` |
| ULDK (GUGiK) `https://uldk.gugik.gov.pl/` | parcel geometry and area by parcel number; valuation by parcel number | public service | `lookup_parcel, parse_uldk` (EPSG:2180 → WGS84 conversion tested) |
| dane.gov.pl, developers' price lists | offer prices and their history on the primary market | Developers must publish prices daily (ustawa o ochronie praw nabywcy lokalu, amended 21.05.2025, in force 11.07.2025) | `parse_developer_csv` finds columns by name. **Verify** against current files and the dataset search API |
| OpenStreetMap (Overpass) | beaches, schools, shops, stops near a property | ODbL 1.0, attribution "© współtwórcy OpenStreetMap" | `amenities_query, nearest_amenities` |
| Ads on the platform | the portal's own offers | contract with the advertiser (terms of service) | `/api/ads` |
| Otodom, OLX and other portals | offers | **Only through a partner API under an agreement.** Their terms forbid scraping, and their databases are protected by the sui generis right (Directive 96/9/EC, ustawa o ochronie baz danych) | registry entries with `enabled: false`; their domains are on `BLOCKED_DOMAINS` |
| Other websites | offers marked up with schema.org | robots.txt, allow list, identification, delay between requests, structured data only, no copying of photos or descriptions | `Fetcher`, `extract_listing` |
| A link pasted by a user | one-off comparison with the valuation | user request, robots.txt, nothing stored | `/api/sources/analyze` |

No live calls were made to these services while building version 0.2: the development environment had no access to them. Parsers are tested on fixtures that follow the documented formats. Before production, run each connector against the live service and record the result here.
