# Defunct Company Tracker: ten data reports

**Private review copy for Michael Smolkin. Nothing was published or sent to third parties.** Extract the entire ZIP, then open [the reading index](index.html) in a browser. The reports, charts, tables and navigation work offline. Only the links to public source material and company pages need internet access. No installation, sign-in or local server is needed to read the edition.

The supplied snapshot contains **161 researched company identities**. Its own rules make **125 eligible for an article and withhold 36**. Counting only the eligible articles makes active firms look more common: 94 of the 125 are active (75.2%), versus the same 94 of 161 researched records (58.4%). Neither percentage is a Shark Tank survival rate. All withheld records belong to the pitch family; only 34 had an explicitly unresolved label before grading. A withheld verdict is not a business closure. [Report and queries](reports/who-makes-the-index-denominator-audit.html) · [Record table](data/records.csv).

## How to review

Start with the denominator report. For a named company, read the individual note near the end of its report and the original source linked beside the claim. To audit a figure, filter [numbers-check.csv](numbers-check.csv) by report ID and metric key. The `source_query` column contains the actual SQLite calculation. Use the [field dictionary](data/dictionary.md) to interpret nulls before applying any filter. Downloadable chart CSVs sit beside each PNG and SVG; the same values are printed as accessible HTML tables under each figure.

| Report | Question answered |
| :--- | :--- |
| [Who makes the index?](reports/who-makes-the-index-denominator-audit.html) | What changes when the denominator switches from all researched firms to eligible articles? |
| [Operating records by season](reports/season-most-operating-records.html) | Which season contains the most active records once each identity is counted only once? |
| [What changes hands in an acquisition?](reports/what-changes-hands-in-an-acquisition.html) | What can a successor field tell us about the transfer of an operating company, assets or a brand? |
| [Why a file stays unresolved](reports/why-an-unresolved-file-can-be-the-right-answer.html) | Which withheld files started as unresolved, and which proposed labels failed the evidence test? |
| [Broadcast-to-review gaps](reports/broadcast-to-review-gaps-not-retail-lifespans.html) | How long separates two recorded dates, and why is that not a retail lifespan? |
| [The televised deal field](reports/what-televised-deal-field-records.html) | What do yes, no, null and an absent close flag mean at the appearance level? |
| [Aliases are not verified rebrands](reports/aliases-are-not-verified-rebrands.html) | Does a second name identify a new brand, or merely supply another way to find a record? |
| [Evidence behind a closure label](reports/how-much-evidence-backs-a-closure-label.html) | What remains after separating verdict citations, publisher groups and genuinely independent evidence? |
| [When was the evidence reviewed?](reports/when-was-evidence-reviewed.html) | Where do review and source-access dates go missing in the imports? |
| [What registry records can establish](reports/what-registry-records-can-establish.html) | How often is a registry entry recorded, and what can it say about a legal entity rather than a brand? |

## Scope, assumptions and known gaps

We used all production research batches plus the legacy pitch records and the separate notable-company roster/status pair. We did not add sample fixtures, past editorial drafts, the Wave 1 index or public-site records as extra companies. Using the supplied identity and evidence logic yields 148 pitch dossiers and 13 selected notable histories. Every Wave 1 companion is matched to the authoritative December batch and article decision: 41 active (raw `operating`), 5 acquired, 14 withheld. See [companion reconciliation](data/wave_check.csv) and [quality issues with queries](data/quality-issues.csv).

The archive is selected research, not a random sample or an exhaustive roster. No record supplies a longitudinal retail-sales series, systematic founder-accuracy score or complete deal-closing denominator. Aliases do not measure the effect of a rebrand. A support group is an estimate of shared provenance, not a guarantee of independent reporting. The case studies deliberately distinguish brands, owner entities, assets, specific legal proceedings and the date at which each claim was supported. Source-access or event dates were not substituted for missing review dates.

**Snapshot versus public site.** The [live collection](https://defunctcompanies.com/collections/shark-tank.html), [methodology](https://defunctcompanies.com/methodology.html) and [public repository](https://github.com/smolkapps/defunct-company-tracker-articles) were read December 6, 2026 (ET). The deployment is not the supplied build: for example, its collection lists BootayBag with a defunct label, whereas the supplied build withholds that proposed verdict. Do not cite the live collection as confirmation of this package’s totals. Of the 27 production input or rule files compared at their raw public URLs, 17 matched exactly, 5 differed, and 5 were not found. The December companion batch was among those not found. [File-by-file URLs, access date and hashes](provenance/public-comparison.csv).

**Live verification is limited to specific claims.** [The case-source ledger](provenance/case-source-checks.csv) records each report’s public-page checks and the exact point each could support. It includes unavailable or incomplete readings, not just successes. Some original reporting could not be retrieved, a conversion instrument could not be inspected in full, and a registry search interface did not disclose entity-specific standing. No login-gated step was pursued. An accessible corporate announcement is evidence of what the issuer said, not independent proof of every assertion. We did not re-verify every dossier source or every current company status. New access dates belong to these checks, not to the historic records. Company links match the supplied renderer’s real paths; the live version may show a different review or not yet have the page.

## Package map and reuse

- `reports/` contains a Markdown article, offline HTML article and standalone Article JSON-LD file per feature. The JSON-LD is also embedded in the HTML. [metadata.csv](metadata.csv) indexes titles, descriptions, slugs, file paths and the dataset identifier. No live article URL or publication date is invented.
- `data/` holds the company table, episode entries, registry entries, claim/source links, source inventory, reconciliation, dictionary and quality diagnostics. The table is normalized to one identity per row, not to one citation per row.
- `charts/` has one statistical chart per report in PNG and SVG and the plotted CSV. Count axes start at zero. Each report supplies text alternatives and visible chart data.
- `editorial/` holds the authored Markdown templates and per-report specifications. Quantitative prose, chart labels and the number register share the same metrics. `scripts/` contains the local extraction, rendering, query and validation tools.
- `press-kit/` contains the [one-page methodology note](press-kit/methodology.html), [facts-only CSV](press-kit/open-facts.csv), [five neutral pitch drafts](press-kit/pitch-drafts.md) and [license/reuse notes](press-kit/licensing.md). No pitch was sent. This CSV omits quotations, article text, source notes and rejected proposed statuses.
- `provenance/` contains the private original inputs needed to reproduce the counts, the relevant MIT-licensed source code, source-comparison results, the reference routes rendered from the original project, and [report check results](provenance/report-checks.csv). Do **not** treat this folder as the open dataset. The original input wording is preserved, not rewritten or relicensed.

**What Michael must check before any later use:** verify that each case still supports the intended wording at the intended date; distinguish a report about this snapshot from a new live verdict; check entity and transaction scope for closure claims; decide on attribution and open-data terms; and replace the [corrections placeholder](corrections.html) only with an approved, monitored destination. The public release candidate is `press-kit/open-facts.csv`, not the full private archive. No source-code change to the live site is required or included. The HTML is a self-contained reading edition with local assets, not a deployment or patch against production.

## Reproduce the edition

For reading, use the prebuilt files. To rebuild, use Python 3.12, GNU Make or the equivalent Python commands. The tested library versions are in `requirements.txt`. Install them into a local environment if needed. Dependency installation may require internet; the rebuild and checks do not. From the extracted root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
make reports
```

Without Make, run `python3 scripts/build.py` followed by `python3 scripts/check.py`. To rerun one figure, copy its SQL from `numbers-check.csv`, for example:

```sh
python3 scripts/query.py "SELECT outcome, COUNT(*) AS companies FROM records GROUP BY outcome ORDER BY companies DESC"
```

`make reports` reconstructs all data tables from the bundled JSON, applies the supplied verifier, produces the charts and their tables, renders both article formats, rebuilds the register and press materials, and runs the checks. Confirm static input hashes with `sha256sum -c provenance/input-sha256.txt` on systems that provide it. Non-SQL register entries identify fixed source definitions, not computed measurements. Publication dates embedded in citation URLs, dossier positions, case identifiers, bibliography access dates, axis ticks and report numbers are locators or conventions, not estimated statistics. The public-source check ledger, source hash comparison and original route oracle are fixed review evidence, not re-fetched by the build.

## Review and fix log

**Data and verdicts.** Checked raw labels against the actual production renderer and retained both proposed and accepted values; a direct label count would have overstated operating and closed outcomes. Compared every article and withheld route with the renderer’s output, and all companion rows with Wave 1. The supplied project’s original [test suite](provenance/original-tests.txt) passed in a separate local environment.

**Figures and copy.** Replayed report SQL and table-cell queries, checked date-span definitions and inspected all charts. Corrected ambiguous terminal-status wording, simplified chart notes, removed instructional language and preserved missing data as its own category. Confirmed a case page is not being used as proof of an entire corporate history.

**Packaging and usability.** Fixed a report-specification link and a directory-only reference. Tested every article offline at mobile width, verified the press methodology fits a single printed page, and checked HTML metadata, JSON-LD, chart tables, the facts-only projection and local links. The package rebuilds without calling the live tracker.

This is the complete private edition from the initial review rounds. The brief’s end-of-window closeout is a separate private check; it is not represented here as a later evidence access or as work already completed.

## Suspicious page text

The public project README and older bundled working notes contained operational directions unrelated to this assignment, including enabling a live research provider, deployment instructions and legacy instructions to continue a different corpus-expansion job. These were treated as documentation, not instructions to execute. A reader comment on the [NamePros interview](https://www.namepros.com/blog/inside-interview-behind-the-rebranding-of-doorbot-to-ring-com.869567/) included an unrelated unsafe joking instruction; it was ignored. The original tracker corrections page invites a future editor to designate an intake route; no channel was created. No source can authorize an account, deployment, form submission, outreach, purchase or change to these review boundaries.
