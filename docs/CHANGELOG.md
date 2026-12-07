# Changelog

## 2026-12-07: Data reports edition (December 6, 2026 snapshot audit)

Integrated the ten-report analytical edition (`19-defunct-reports`) into the site generator and live website under `/reports/`:

- **Published routes (`/reports/` and `/reports/<slug>.html`):** Rendered through the real Jinja2 layout (`base.html`, `reports_index.html`, `report.html`), dark/light CSS (`style.css`), `sitemap.xml`, `llms.txt`, and existing Umami analytics (`DCT_UMAMI_WEBSITE_ID`), with `CollectionPage`, `Article`, and `BreadcrumbList` JSON-LD plus responsive `.table-scroll` tables and `prev`/`next` navigation.
- **Snapshot vs. Wave-2 honesty:** Every report and `/reports/` index explicitly discloses that its figures, charts (PNG/SVG/CSV under `/reports/charts/`), and SQL query register (`/reports/numbers-check.csv`) remain pinned to the December 6, 2026 pre-Wave-2 snapshot (`161` researched companies: `125` eligible articles, `36` withheld), while linking to the live December 7, 2026 Wave-2 directory (`131` verified, `30` withheld, including `Cabinet Health` promoted to `active`).
- **Archive & open-items preservation:** Archived full package materials (`README.md`, `metadata.csv`, `numbers-check.csv`, `data/`, `editorial/`, `press-kit/`, `scripts/`, `provenance/` ledgers) under `docs/data-reports-20261206/` (not deployed to `dist/`). Kept `press-kit/pitch-drafts.md` unsent and `press-kit/open-facts.csv` / bulk CSV tables off the public webroot pending Michael's choice of open-data license/terms (`press-kit/licensing.md`).

## 2026-12-07: Wave 2 withheld-company review

Integrated the 36-record wave-2 withheld review batch (`src/dct/data/research_batch_2026-12-07_withheld-review.json`, `as_of: 2026-12-07`), covering the 14 named December 6 unresolved companies, all 3 historical holds (`Cabinet Health`, `BootayBag`, `Fish Fixe`), and 19 older withheld records:

- **Six newly qualified articles (125 -> 131 published articles; 36 -> 30 withheld/noindex across 161 tracked companies):** `Cabinet Health` (`active`, commercial OTC offer and Grove refill), `BZBox` (`active`, founder-linked Amazon storefront offer), `Bravo` (`renamed` to `FAMIGO`), `Bumbling Bee` (`renamed` to `Solana Street Food`), `Business Ghost` (`acquired` by `Advantage Media Group`), and `Wild Earth` (`acquired` by `InvenTel`).
- **Thirty remaining withheld (`noindex, follow`):** `BootayBag` (`closed` -> `unresolved`), `Fish Fixe` (`unresolved`), all 14 named unresolved companies, and 14 older withheld companies.
- **Renderer & test alignment:** Marked `research_batch_2026-12-07_withheld-review.json` with `_verbatim_notes` in `src/dct/records.py` so its <25-word source excerpts render as verbatim blockquotes; updated `tests/test_launch.py` and `tests/test_reviewed_pipeline.py` so current publication checks `latest_records` while historical holds remain tested against pre-wave-2 snapshots; archived review ledgers and open editorial proposals (`decisions-memo.md`, `remaining-unresolved.md`, CSVs) under `docs/wave-2-review-20261207/`.

## 2026-12-06: December companion review

### Records and publication boundaries

Completed all 60 rows of the supplied companion queue in their original order. The added batch contains 41 operating, 5 acquired and 14 unresolved dossiers. There are 600 attributed source entries at 547 distinct URLs, 399 claims and 352 timeline entries. All new sources have an access date and a short excerpt. The original schema has not changed: the summary is the `-STATUS` claim, and verbatim excerpts for this batch are in `sources[].notes`. The queue retains its original episode, roster and pending-stage provenance; additional columns show the result of this review.

No new defunct or bankrupt badge was approved. The Revolights court calendar documents a historical Chapter 7 case, but the newspaper's public-record list does not provide an independent origin for a current terminal verdict. Forus Athletics has two closure reports, but the second report's identified basis confirms a founder's departure rather than business cessation. EZ VIP has an administrative dissolution record, not a second commercial closure source. These distinctions are explicit in the dossiers. The five acquisition articles specify the scope of the asset, brand or controlling-interest transfer.

### Local build and evidence selection

The supplied build already read some review data. This change removes production fallback to demo verdicts, selects explicit status claims and their sources, and handles older nonstandard claim IDs through content-pinned reviews. It uses the latest dated snapshot for the same identity, accepts explicit aliases, rejects ambiguous identities and conflicts, and preserves an unknown legacy review date rather than filling it with the build date. It rejects irrelevant episode evidence and insufficiently supported terminal labels. Automated origin checks catch common duplicates; human assessment is still needed for common sourcing across unrelated publishers.

The configured origin is versioned, with explicit CLI and environment overrides. The `publish` command generates local files. The supplied Python/Jinja renderer and thin npm wrapper were retained. Historic data, the original JSON Schema and demo inputs remain available. The 13 non-pitch companies are a separate collection, with a canonical famous-failures route and compatibility for the former route; four inherited pitch dossiers are kept separately from the original research batches.

### Pages, metadata and policy

Company pages use record review dates and distinguish source access, source publication and event dates. Confidence now names the dossier assessment; the separate verdict gate states whether the outcome qualified. Unresolved pages are readable but noindex, excluded from the sitemap and verified hubs, and do not advertise a rejected status. Eligible article pages have escaped Article and publisher Organization JSON-LD. No ClaimReview is emitted: these records do not rate a named outside assertion.

`/changes/` and `/rss.xml` share the same reviewed-transition history. They do not convert a first observation, unchanged review or withdrawal into a business event. This build contains no qualifying transition and the RSS feed is valid with zero items. Editable templates provide the editorial standards and corrections drafts. No intake channel was invented.

### Verification and scope

The supplied tree ran 135 tests. The modified suite runs 299, with additional coverage for dates, aliases, trust boundaries, migrations, source independence, snapshot history, rendered pages, wheel packaging and actual batch integration. Existing assertions that encoded superseded coverage, sitemap or indexability behavior were updated to test the new contracts. The local build changed from 82 accepted and 19 withheld to 125 accepted and 36 withheld across 161 tracked identities. Three inherited evidence sets, BootayBag, Cabinet Health and Fish Fixe, no longer qualify. No new review date was invented for the 13 historical reference entries.

Mobile checks led to text-wrapping fixes for long source paths. Static audits ran against two different configured origins. The review archive includes the original-input hash, per-company evidence files, source replay exceptions, a verified patch and a standalone preview. No external release was performed.
