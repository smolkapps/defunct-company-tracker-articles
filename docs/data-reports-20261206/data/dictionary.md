# Reading the tables

Start with `records.csv`. Its key is `id`, one tracker identity, not one legal entity, product, appearance, or source. Join child tables through `id`. When joining multiple child tables, aggregate each first to avoid multiplying rows. CSVs are UTF-8, comma-separated, with headers. Blank means not supplied, not applicable or not derivable, as distinguished below. Counts of zero mean the measured collection was available and empty. In SQLite the builder represents missing numeric/date fields as NULL. `1` means yes and `0` means no in binary indicator columns.

## records.csv

| Field | Meaning |
| :--- | :--- |
| `id`, `name` | Repository slug, and exact display name of resolved identity. A slash in a display name is not a separate record. |
| `family` | `pitch` (detailed pitch dossiers including inherited entries) or `notable` (separately selected legacy corporate histories). |
| `cohort` | `earlier_batch` for the pre-December research batches; `companion` for the December companion batch; `inherited_pitch` for the dedicated legacy pitch file; `notable` for the joined corporate roster and status fixtures. These strata are not sampling weights. |
| `raw_status` | Original label in the selected primary input, before mapping or grading. Do not present rejected proposed labels as facts. |
| `mapped_status` | Vocabulary conversion only, e.g. `operating` to `active`, `unresolved` to `unknown`, `closed` or `dissolved` to `defunct`. Not eligibility. The eligible legacy vocabulary is retained. |
| `gate_status` | Label after the snapshot adapter and verifier. Eligibility must still be tested separately. |
| `eligible` | Whether the supplied production gate considers the report publishable. Describes an editorial rule, not an action taken here. |
| `outcome` | `gate_status` if eligible, otherwise `withheld`. Use this safe column for aggregates or the press file. |
| `as_of` | Recorded status review date, ISO calendar date if known. An undated inherited record stays blank, even when source or event dates exist. It is not the time of a live check for this project. |
| `successor` | Named successor or acquirer returned by the adapter, if any. Do not infer the scope of assets or continuing operations from this field. Blank is not proof of no later transaction. |
| `alias_n` | Count of strings in the merged company alias list, not unique brands or legal names. Casing and spacing variants can count. |
| `legal_n` | Count of entries in the detailed dossier’s legal-entity name array. Not a count of independently established entities; absent schema for `notable` is blank. |
| `appearances_n` | Count of all structured appearance entries for a detailed pitch dossier; blank for notables. Includes clip, compilation and unresolved entries. |
| `first_season` | Lowest numeric season in any recorded appearance; blank if none. This assigns a company once, not necessarily to its debut in the world. Not applicable to notables. |
| `first_air_date` | Earliest complete ISO calendar date in the recorded episode-date fields; ignores missing or incomplete dates. Not necessarily the same row as the lowest numbered season. |
| `gap_days` | `as_of` minus `first_air_date` in calendar days, only if both available. Not continuous trading time, retail duration, time since company founding or observation of failure. |
| `registry_n` | Count of structured registry entries, not proof of standing. Zero for a detailed record with an empty array; blank for notables. |
| `claim_n` | Count of all claim objects in the detailed dossier across evidence levels; blank for notables. |
| `source_n` | All source entries in the detailed dossier or all fixture citation entries for a notable. Includes sources unrelated to the verdict; scope differs by family. Not a count of distinct sources across the dataset. |
| `status_url_n` | Number of usable, canonically deduplicated status citations remaining in the verifier, not general dossier sources. Unknown outcomes can have many dossier sources and no accepted status citations. |
| `support_n` | Verifier’s count of connected provenance groups after status relevance filtering. Canonical publisher, explicit origin/publisher and matching titles or excerpts may merge evidence. A proxy for independence, not a human determination. |
| `dated_source_n` | Source rows with a nonempty recorded access date. Imported notable citations did not supply one. Does not count dates of this package’s live checks. |
| `versions` | Detailed snapshots in the resolved identity group, or one imported notable status record. Do not treat dated rows for different companies as a longitudinal series. |
| `route_type`, `company_path` | Snapshot renderer’s route class (`article`, `evidence dossier`, or `none`) and its site-root-relative path if emitted. A withheld dossier has a noindex route, not an approved status article. No assertion about current live deployments. |
| `input_file`, `input_locator` | Selected input under `../provenance/dct/data/`; zero-based JSON array position for detailed files or property key for `legacy-statuses.json`. Notable identity information comes from `legacy-companies.json`. |

## Child and comparison tables

| File | Grain and fields |
| :--- | :--- |
| `appearances.csv` | One appearance object, keyed by `id` and one-based `ordinal`. `kind` is the dossier's type, not independent verification of airtime. `season`, `episode`, `air_date`, `guide_url` and `video_url` are supplied fields. `ask_present` and `offer_present` mean nonempty field, including prose about no offer. `deal_state` distinguishes exact boolean `yes` / `no`, explicit `null`, and key `absent`. None is a code for business status. |
| `sources.csv` | One dossier source entry or legacy fixture citation. Composite key `id, source_id`; synthetic `legacy-N` IDs identify fixture citation order. `source_type`, `url`, `source_access`, `source_published` retain source metadata. The publication field can contain partial dates or descriptive text, not just ISO dates. `status_url_match` identifies canonical URLs in the verified report’s citation list; a matching URL is not proof every claim citing it backs the status. |
| `claims.csv` | One claim object per detailed dossier, keyed by `id, claim_id`; `level` is the original evidence category, and `source_ids` are dossier-local IDs separated by a vertical bar. Claim text is in the private inputs only. |
| `registry.csv` | One registry entry in the detailed array: `id`, reported `entity_name`, `source_id`, and entry-level `accessed`. The entity may differ from the brand. Additional caveats and jurisdiction remain in the private original. |
| `wave_check.csv` | One row per companion in the supplied Wave 1 review index. `index_status`, `index_as_of`, `index_source_n`, `index_intent` come from that index. `json_status`, `record_as_of`, `record_source_n`, `route_type` are independently rebuilt from production data. The index is a check, never extra observations. |
| `quality-issues.csv` | Each diagnostic includes its value, unit, actual SQL and interpretive or corrective note. |
| `../press-kit/open-facts.csv` | The subset of `records.csv` whose headers appear in this file. Safe `outcome` only. Does not include source excerpts, raw rejected allegations, registry IDs, summaries, confidence scores, or article prose. |
| `../provenance/case-source-checks.csv` | Public pages actually read or attempted for individual report examples. `accessed` belongs to this review; `result` and `finding` limit what each check can establish. This is not a re-verification of the whole corpus. |
| `../provenance/public-comparison.csv` | Public raw-file GET results and SHA-256 values compared with bytes of the supplied inputs. A match establishes version equality for that file only. |
| `../provenance/route-oracle.csv` | Locally rendered company routes and article/noindex status from the original supplied repository. Used as a separate regression check. |

`numbers-check.csv` at the root keys a figure by report ID and metric key, identifies its unit and placement, and carries an executable SQLite scalar query. Rows for fixed source facts or editorial thresholds identify the original source rather than disguising them as measured outcomes. Chart CSVs join via their metric keys within the report. Bibliographic dates, URLs, slug digits, report numbers and chart tick marks are identifiers or display aids, not statistical findings.
