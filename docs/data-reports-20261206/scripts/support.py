"""Generate supplemental fact checks and press materials; no live actions."""
from extract import ROOT, DATA, PROV, writecsv
import csv

def build_support(db,t):
    sql=lambda q:db.execute(q).fetchone()[0]
    qs=[
        ('Resolved identities','companies','SELECT COUNT(*) FROM records','One row per normalized tracker identity, including withheld dossiers.'),
        ('Identity across multiple detailed snapshots','companies','SELECT COUNT(*) FROM records WHERE versions > 1','Latest version wins after alias resolution. No histories should be inferred from successive batches of different firms.'),
        ('Duplicate final slugs','excess rows','SELECT COUNT(*)-COUNT(DISTINCT id) FROM records','Final slug is unique in this snapshot; aliases are not separate rows.'),
        ('Mapped proposal differs from gate label','companies','SELECT COUNT(*) FROM records WHERE mapped_status <> gate_status','These raw labels are not verified results; use outcome rather than raw_status.'),
        ('Explicit unresolved label','companies',"SELECT COUNT(*) FROM records WHERE raw_status='unresolved'",'A subset, not the entire withheld cohort.'),
        ('Withheld after grading','companies','SELECT COUNT(*) FROM records WHERE eligible=0','Missing supported verdict, not evidence of closure.'),
        ('Missing review date','companies','SELECT COUNT(*) FROM records WHERE as_of IS NULL','No imputation from transaction date, citation date, file date or current date.'),
        ('Pitch dossiers without a numeric season','pitch companies',"SELECT COUNT(*) FROM records WHERE family='pitch' AND first_season IS NULL",'Shown as missing, not silently excluded from pitch totals.'),
        ('Pitch dossiers without a dated appearance','pitch companies',"SELECT COUNT(*) FROM records WHERE family='pitch' AND first_air_date IS NULL",'First complete date rule; an appearance is not required for dossier inclusion.'),
        ('No recorded appearances','pitch companies',"SELECT COUNT(*) FROM records WHERE family='pitch' AND appearances_n=0",'An empty list does not refute an appearance.'),
        ('Multiple appearance entries','pitch companies','SELECT COUNT(*) FROM records WHERE appearances_n>1','Do not join appearances to companies without deciding the counting unit.'),
        ('Negative computed time gap','companies','SELECT COUNT(*) FROM records WHERE gap_days<0','No negative spans retained; value is diagnostic, not a survival estimate.'),
        ('Missing source-access date','source entries','SELECT COUNT(*) FROM sources WHERE source_access IS NULL OR trim(source_access)=\'\'','Includes imported notable citations and inherited pitch citations; cannot substitute as_of.'),
        ('Missing publication field','source entries',"SELECT COUNT(*) FROM sources WHERE source_published IS NULL OR trim(source_published)=''",'Remaining values may be years, event notes, ranges or other text rather than a complete date.'),
        ('Repeated exact URL within same dossier','excess entries','SELECT SUM(n-1) FROM (SELECT COUNT(*) n FROM sources GROUP BY id,url)','Preserve source objects and IDs. One URL can support different claims; the verifier separately canonicalizes verdict citations.'),
        ('Repeated exact URL across source inventory','excess entries','SELECT COUNT(*)-COUNT(DISTINCT url) FROM sources','Not all entries are independent authors, studies or corroboration; includes URLs shared across different dossiers.'),
        ('No official registry collection in schema','notable companies','SELECT COUNT(*) FROM records WHERE registry_n IS NULL','Not applicable is distinct from a pitch dossier that has an empty array.'),
        ('Wave ledger differences','companion records',"SELECT COUNT(*) FROM wave_check WHERE index_status<>json_status OR index_source_n<>record_source_n OR index_as_of<>record_as_of OR (index_intent='verified article')<>(route_type='article')",'Matched by normalized display name, not Wave 1 slug. Agreement is consistency, not independent confirmation of truth.'),
    ];quality=[dict(diagnostic=name,value=sql(q),unit=unit,source_query=q,interpretation=why) for name,unit,q,why in qs];writecsv(DATA/'quality-issues.csv',quality)
    press=ROOT/'press-kit'; get=lambda where='1':sql('SELECT COUNT(*) FROM records WHERE '+where);alln=get();ok=get('eligible=1');hold=get('eligible=0');pitch=get("family='pitch'");notable=get("family='notable'");active=get("outcome='active'");acq=get("outcome='acquired'");unc=get("raw_status='unresolved'");aged=get('as_of IS NULL');terminal=get("outcome IN ('bankrupt','defunct')");rsc=get("outcome IN ('bankrupt','defunct') AND support_n>=2");comp=get("cohort='companion'");capt=get("cohort='companion' AND outcome='active'");cq=get("cohort='companion' AND outcome='acquired'");cu=get("cohort='companion' AND eligible=0");missing=sql("SELECT COUNT(*) FROM sources WHERE source_access IS NULL OR source_access=''")
    note=f'''# What is being counted?

**Methodology note for editors | Private review | December 2026 snapshot**

The Defunct Company Tracker materials cover **{alln} researched identities**: {pitch} pitch dossiers and {notable} selected corporate histories. The original local renderer marks {ok} eligible for an article and withholds {hold}. Those are outcomes of a review process, not a survey of businesses. The files do not define a complete cohort of Shark Tank contestants or a comparison group.

**From input to row.** We read every production research batch, added the separate inherited pitch dossiers, and joined the notable-company roster to its status records. The repository resolves primary names and declared aliases and chooses the latest dated record within an identity. Sample fixtures and the Wave 1 review index are not extra cases. We reproduced article eligibility with the snapshot's status adapter and verifier rather than counting labels in the raw JSON. The {comp} companion records reconcile to {capt} active, {cq} acquired and {cu} withheld. “Withheld” is not a negative outcome.

**What qualifies.** A status must use evidence about the verdict itself. In the detailed dossiers, a source for a television appearance is not enough. An acquisition calls for a named successor, not simply a proposed deal. Defunct and bankrupt verdicts require at least two relevant support groups under the gate. Multiple hostnames do not guarantee separate origins. Imported notable fixtures use a different evidence structure. “Active” is not a finding about profits, entity standing or uninterrupted retail availability.

**Dates and missingness.** A dossier review date is not a source-access date, filing date or broadcast date. {aged} records have no review date; those fields remain blank. Case checks in this edition do not reset them. The underlying public project differed from the attachment. Counts describe the attachment, not a claim that the same totals are on the live site.

**Reuse.** [Open facts](open-facts.csv) is the stripped factual extract. Cite *Defunct Company Tracker, supplied December 2026 snapshot; private report extract*, and give the cohort and eligibility filter with every number. [Dictionary](../data/dictionary.md) · [Queries](../numbers-check.csv) · [Public project](https://github.com/smolkapps/defunct-company-tracker-articles) · [Public methodology](https://defunctcompanies.com/methodology.html), both checked December 6, 2026 (ET). Consult [license and reuse notes](licensing.md) before redistribution.
''';(press/'methodology.md').write_text(note)
    from markdown import markdown
    (press/'methodology.html').write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Methodology for editors</title><link rel="stylesheet" href="../reading.css"><style>@page{size:A4;margin:16mm}@media print{body{font-size:10pt}h1{font-size:22pt}p{margin:.6em 0}.shell{max-width:none}}</style></head><body><main class="shell">'+markdown(note)+'</main></body></html>\n')
    draft=f'''# Five pitches for editorial review

Unsent drafts. No recipient, contact information or delivery channel has been added. “The tracker” below means the supplied December 2026 snapshot, not the present-day company population.

## The denominator changes the story

**Subject:** Which companies are missing from a company-status index?

The tracker marks {active} records active. An editor counting only its {ok} eligible articles gets a different impression than one counting all {alln} researched identities. We can supply the row-level data and the query for each denominator, with the pitch dossiers separated from the selected corporate histories. This is a story about how to read an index, not a claim about the survival rate of television contestants.

## An acquisition is not a closure

**Subject:** What a named buyer does, and does not, establish

Across the researched records, {acq} qualify as acquired. The label requires a named successor but does not by itself say what was bought, whether a product is still sold or what the founders earned. The report pairs the count with transaction-specific sources so readers can see the difference between the database label and a deal's scope.

## A file can be full and still be withheld

**Subject:** When leaving a business status unresolved is the finding

There are {hold} withheld records, but only {unc} started with an explicit unresolved label. The remainder illustrate why the source test matters even when a dossier proposes an answer. The review package keeps the withheld rows in the denominator and separates insufficient evidence from a statement that a company closed.

## A filing is not a second witness

**Subject:** Counting independent support instead of counting links

The snapshot contains {terminal} eligible records labeled defunct or bankrupt. In {rsc} of them, the gate recognizes at least two support groups. This describes the gate, not an independent audit of each publisher. The accompanying feature compares that result with the kinds of repeated reporting that cannot establish another independent origin.

## Which date did you mean?

**Subject:** A review date is not a transaction date

In this snapshot {aged} researched records have no recorded review date, and {missing} source entries lack an access date. A join that fills one field from the other would make the data look more precise than it is. We can offer an annotated extract showing which dates belong to the company review and which to individual citations.

All figures: [attached record table](../data/records.csv), [source inventory](../data/sources.csv) and [quality queries](../data/quality-issues.csv), consulted December 6, 2026 (ET). Definitions: [public project](https://github.com/smolkapps/defunct-company-tracker-articles) and [methodology](https://defunctcompanies.com/methodology.html), accessed December 6, 2026 (ET). Figures are from the supplied version, not the live collection.
''';(press/'pitch-drafts.md').write_text(draft)
