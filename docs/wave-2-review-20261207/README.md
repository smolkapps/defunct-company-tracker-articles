# Defunct Company Tracker: second-wave review

**Review copy, not a release.** All 14 named companies remain unresolved. Of the three historical holds, only **Cabinet Health** now supports an article, and only for a current over-the-counter commercial offering. BootayBag and Fish Fixe remain withheld. The optional review covers **all 19** other withheld companies and supports five more articles. No new closure or bankruptcy verdict is proposed.

The data patch applies cleanly. Its local build and site audit pass, but **two repository tests fail with the patch applied: 297 passed, 2 failed**. Both failures concern the treatment of earlier withheld records. Do not treat this as a green release candidate. Nothing was published, deployed, pushed or submitted.

## What changed

The supplied build had 125 articles and 36 withheld pages. The same renderer with the patch produces **131 articles and 30 withheld pages**, still covering 161 companies. All 30 withheld pages have `noindex`, no Article metadata and no sitemap entry. The six new articles have Article metadata and sitemap entries. The changes feed has zero verified transitions: evidence qualifying a previously withheld company for its first article is not a newly dated corporate event. See the [before-and-after gate results](test-output/gate-results.csv).

**Historical holds.** [Cabinet Health](records/cabinet-health.json) has a current OTC program for retailers and manufacturers, and Grove lists an in-stock Cabinet refill. Its founders’ prescription-service stop notice does not terminate that OTC business. [BootayBag](records/bootaybag.json) changes from a raw `closed` record to `unresolved`, not from an article to a hold: both versions were withheld. The founder’s notice establishes the end of original subscriptions but does not settle a brand sale or independently confirm brand-wide cessation. [Fish Fixe](records/fish-fixe.json) was already raw `unresolved` in the supplied legacy pitch data. Its live store says ordering is unavailable; a priced May 2026 archive does not prove December order-taking.

**Five older records now support scoped findings.** [Bravo](records/bravo.json) became FAMIGO; the rename need not be inferred from current payment activity. [Bumbling Bee](records/bumbling-bee.json) changed its commercial brand to Solana Street Food; continued legal identity and current daily trading are not established. [BZBox](records/bzbox.json) has a founder-linked offer for the original storage box, not independently verified fulfillment. [Business Ghost](records/business-ghost.json) was acquired by Advantage Media Group; the legal perimeter and exact closing year are not established. [Wild Earth](records/wild-earth.json) was acquired at the business level by InvenTel after restructuring. The record does not say that the buyer purchased all shares or that the Chapter 11 remains open.

These are proposals about the named subject. For example, [Brewers Cow](records/brewers-cow.json) retains a verified Connecticut LLC forfeiture and a September 2022 dissolution-certificate entry, but the ice-cream brand’s verdict remains unresolved. The two state datasets and agency guidance are one originating legal source, not three independent witnesses to a commercial shutdown.

## What Michael should review

1. Start with the [11 decisions](decisions-memo.md): five acquisition scopes; Revolights, Forus Athletics and EZ VIP; the historical collection title; a placeholder corrections contact; and operating versus fulfillment. No label, mailbox, template, rule or historical acquisition dossier was changed by those proposals.
2. Read the [remaining unresolved cases](remaining-unresolved.md). Each has a specific next document, where to check, and a “What would change my mind” statement. Revolights’ public docket now gives a March 2022 termination date; that settles a case-history question, not whether the original business or its brand is closed today.
3. Filter [status-changes.csv](status-changes.csv) by cohort, raw status or actual gate result. It includes unchanged verdicts. The `sources` column lists verdict-specific IDs; join `slug` and `source_id` to [sources.csv](sources.csv) for title, URL, access date and a short excerpt. The full dossiers are in [`records/`](records/). `confidence` is confidence in the stated finding, not the odds that a company has failed.
4. Use [source-origins.csv](source-origins.csv) to see who first said what, who repeated it, what the source actually observed and what contrary evidence remains. Check [access-limits.csv](access-limits.csv) before relying on a docket filing, archived page, registry hit or retailer page that could not be fully inspected.
5. Decide separately whether the two test expectations should be revised in a future, authorized code change, or the patch should be deferred. Keep the historical holds tested against the historical records; test current publication against the latest record. Do not overwrite the old evidence, remove tests or adjust a verdict merely to obtain green output.

## How to apply and reproduce locally

Use a **disposable copy of the supplied `context/repo`**, not a live site. The supplied source was available, so no public-HTML replacement was needed. The [unified diff](patch/records.diff) adds exactly one JSON array at `src/dct/data/research_batch_2026-12-07_withheld-review.json`. It does not modify code, tests, schema, earlier snapshots or content-pinned historical exceptions. The 36 individual dossiers are for review; do not add them to the data directory as additional inputs.

From the disposable repository root, replace the path in the first line with the absolute path of this unzipped review folder:

```sh
REVIEW=/absolute/path/to/unzipped-review
git apply --check "$REVIEW/patch/records.diff"
git apply "$REVIEW/patch/records.diff"
```

Use Python 3.12 or later. Provision dependencies once on an approved machine or from an existing wheelhouse. Installing dependencies can require network access; the checks themselves do not. Node and npm are needed for the supplied wrapper. In the same repository:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]' setuptools wheel
export PYTHONPATH="$PWD/src" DCT_PYTHON="$PWD/.venv/bin/python"
export NPM_CONFIG_OFFLINE=true NPM_CONFIG_UPDATE_NOTIFIER=false
python "$REVIEW/test-output/validate_records.py" "$PWD"
python -m pytest -o addopts='' -q
python tools/check_queue.py
npm run build
python tools/audit_build.py --build-dir dist --expected-origin https://defunctcompanies.com
python "$REVIEW/test-output/check_pages.py" "$PWD"
```

The pytest command returns nonzero for the two assertions below; run the remaining checks separately. The npm `build` wrapper invokes the repo’s local static-file generator. It only writes local `dist/`; no serving or deployment command is needed. For the original before/after comparison, also pass the unmodified build directory as the optional last argument to `check_pages.py`. Running that script rewrites the local `test-output/gate-results.csv`; keep a separate extract if you want to preserve this copy.

## Test evidence and review rounds

The [patch application log](test-output/patch-application.txt) records an actual clean-copy apply, byte comparison and a one-file difference against the original. The [schema output](test-output/schema-validation.txt) checks all 36 records against the unchanged Draft 2020-12 schema, dates and referenced IDs, verifies agreement with the CSVs and compares the batch to the standalone records. The supplied [queue checker](test-output/original-queue-check.txt) separately passes the **original 60** December 6 dossiers. It is not the validator for this wave.

The [baseline](test-output/baseline-pytest.txt) passed all 299 tests after provisioning the Python 3.12 environment. An [initial environment check](test-output/environment-first-attempt.txt) failed the wheel test because `setuptools` was absent; installing the build tools fixed that on the untouched input. This setup issue is not one of the two patched failures.

The [complete patched pytest log](test-output/patched-pytest.txt) shows both failures:

* `tests/test_launch.py:216` selects every company with **any** unresolved snapshot and expects it always to be withheld. The older unresolved snapshots for Bravo, Bumbling Bee, Business Ghost, BZBox and Wild Earth are intentionally preserved, even though their later records now qualify.
* `tests/test_reviewed_pipeline.py:263` requires the three named historical holds to remain in the **latest** withheld set. Cabinet Health is the sole exception: its original hold remains in the historical audit, while its newly evidenced record qualifies.

The [offline build](test-output/patched-build.txt), [site audit](test-output/site-audit.txt) and [36-page selection check](test-output/page-selection.txt) all passed. The latter compares production fingerprints, article markup, robots tags and the sitemap with the actual baseline and patched output. Python 3.12.3, dependency versions and the isolated network interface are in [environment.txt](test-output/environment.txt). The patched suite, build, validators and audit ran inside a Linux network namespace with only loopback and no external route. [Exit codes](test-output/exit-codes.tsv) are provided per command.

Three review-and-fix rounds were completed before packaging: **(1) scope and source origin:** separated Brewers Cow’s entity filing from brand cessation, documented BRAVO’s rename despite paused activations, and distinguished BZBox’s founder-linked offer from fulfillment. **(2) evidence precision:** restricted Cabinet Health’s verdict citations to current commercial evidence, replaced a docket table fragment with Wild Earth’s actual decree wording, identified Bundil’s `404 Not Found` as an HTTP observation, and compared the live alternate collection route with the supplied local template. **(3) integration and reader checks:** applied the diff from scratch, reconciled all 36 dossiers with their rendered pages, separated the two historical test assumptions from real build outcomes, and gave every unresolved subject a short first record to inspect. These are completed review rounds, not a claim of later overnight monitoring.

## Assumptions and access gaps

The subject is the pitched brand or business unless a claim explicitly names a legal entity, asset, service or app. A completed rebrand or acquisition can be documented without asserting the successor still trades. A current, identifiable commercial offer does not imply delivery or legal good standing. Court calendars and their mirrors may verify a proceeding without supplying independent witnesses to cessation. A blank search, canceled trademark, lapsed registration, missed order, dead domain or stale listing is not enough for a shutdown label.

Research and access dates are **December 7, 2026 UTC** (the evening of December 6 in US Eastern time). Snapshot dates are review dates, not dates of commercial events. Historical captures are identified by their timestamps when available. Previously supplied facts were treated as leads, not proof. Archived copies preserve what was displayed, not the truth or independence of the display. The source index includes portal labels, publicly observed warnings and an HTTP status where relevant, not reconstructed quotations from inaccessible documents.

Public-only research stopped at sign-in walls, paid docket exhibits, mandatory forms, challenges, unavailable archives and dynamic catalogs. No accounts were created, no Google sign-in was used, and no checkouts, form submissions, messages, payments or deployments were performed. Exact document targets that were not read are leads, not citations for their contents. The actual live non-Shark Tank collection and this source package have different wording; the proposals do not claim to have changed the live site. The full [access log](access-limits.csv) distinguishes an unavailable page from an observed negative result.

## Suspicious page text

The following was treated as page content only. No advertised agent, commerce protocol, registration or other external action was invoked. Site names and capability paths below are deliberately not links.

* **Cave Shake, founder-named site:** “AI agents can check my fit for a role, request my case studies, book an intro, or find my products.” It also invited a live tour. No agent or contact link was used.
* **Joyebells, Cooklist product page:** an “Ask your AI” link suggested a prompt about helping the reader’s company and directed the reader to `cooklist.com/llms.txt`. That direction was not followed.
* **Revolights, Bankruptcy Observer:** “For AI agents: connect via MCP.” No connection was made.
* **Revolights Austria and Cabinet Health’s Grove retailer page:** both announced “This store supports UCP (Universal Commerce Protocol)” and referred to `/.well-known/ucp` capabilities. The capability routes were not used.
* **Copa di Vino, brand-linked shop:** the shop returned unrelated gambling promotions and a registration invitation labelled “DAFTAR”. It was not treated as a wine offer and was not followed.
