"""Rebuild factual tables using only the supplied inputs and their bundled gate."""
import csv, json, sqlite3, sys, re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROV=ROOT/'provenance'; SRC=PROV/'dct/data'; DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
sys.path.insert(0,str(PROV))
from dct.models import Company, StatusReport
from dct.records import load_record_files, latest_records, chronological_records, record_fingerprint, normalize_identity, merge_records, RECORD_STATUS_MAP
from dct.verify import verify_report, independent_supports, canonical_source_url

def load(p): return json.loads(Path(p).read_text())
def writecsv(path, rows, fields=None):
    rows=list(rows); keys=fields or list(rows[0]); path=Path(path); path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore',lineterminator='\n');w.writeheader();w.writerows(rows)

def rebuild():
    paths=sorted(SRC.glob('research_batch_*.json'))+[SRC/'legacy-pitch-records.json']; rev=[]; loc={}; snapshots=Counter()
    for p in paths:
        for i,r in enumerate(load_record_files([str(p)])):
            rev.append(r);loc[record_fingerprint(r)]=(p.name,i)
    latest=latest_records(rev); byname={normalize_identity(r['company']['name']):r for r in latest}
    for v in chronological_records(rev):snapshots[normalize_identity(v['company']['name'])]+=1
    old=load(SRC/'legacy-statuses.json'); notable=[Company.from_dict(x) for x in load(SRC/'legacy-companies.json')['companies']]; companies,fx=merge_records(rev,notable,old)
    ledger={normalize_identity(x['company']):x for x in csv.DictReader((PROV/'review/review-index.csv').open())}
    tables={k:[] for k in ['records','appearances','sources','claims','registry','wave_check']}
    for c in sorted(companies,key=lambda x:x.slug):
        k=normalize_identity(c.name);d=byname.get(k,{});p=fx[c.name.strip().lower()];gate=verify_report(StatusReport.from_dict(dict(p,company={'name':c.name,'aliases':list(c.aliases)}))); eligible=int(gate.publishable)
        fn,ix=loc[record_fingerprint(d)] if d else ('legacy-statuses.json',c.name.strip().lower()); raw=d.get('status',p['status']);cohort='notable' if not d else ('companion' if 'companions' in fn else ('inherited_pitch' if fn=='legacy-pitch-records.json' else 'earlier_batch'))
        ap=d.get('episode_appearances',[]); firstseason=min((a['season'] for a in ap if isinstance(a.get('season'),int)),default=None)
        dates=sorted(a['episode_date'] for a in ap if re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(a.get('episode_date','')))); asof=gate.as_of or None
        lag=(date.fromisoformat(asof)-date.fromisoformat(dates[0])).days if dates and asof else None
        src=d.get('sources',[]) if d else p.get('citations',[]); sids={canonical_source_url(x.url) for x in gate.citations};good=[x for x in gate.citations if not gate.status.is_terminal or not re.search(r'episode roster|episode database|official pitch|appearance index|product.safety recall|unrelated',' '.join([x.title,x.source_type or '',x.snippet or '']).casefold())]
        if eligible:route='article'
        elif d:route='evidence dossier'
        else:route='none'
        row=dict(id=c.slug,name=c.name,family='pitch' if d else 'notable',cohort=cohort,raw_status=raw,mapped_status=RECORD_STATUS_MAP.get(raw,raw),gate_status=gate.status.value,eligible=eligible,outcome=gate.status.value if eligible else 'withheld',as_of=asof,successor=gate.successor or None,alias_n=len(c.aliases),legal_n=len(d.get('company',{}).get('legal_entities',[])) if d else None,appearances_n=len(ap) if d else None,first_season=firstseason,first_air_date=dates[0] if dates else None,gap_days=lag,registry_n=len(d.get('registry_records',[])) if d else None,claim_n=len(d.get('claims',[])) if d else None,source_n=len(src),status_url_n=len(gate.citations),support_n=independent_supports(good),dated_source_n=sum(bool(s.get('accessed')) for s in src),versions=snapshots[k] if d else 1,route_type=route,company_path=f'/companies/{c.slug}.html' if route!='none' else None,input_file=fn,input_locator=str(ix))
        tables['records'].append(row)
        for i,a in enumerate(ap):
            deal=a.get('deal_closed');tables['appearances'].append(dict(id=c.slug,ordinal=i+1,kind=a.get('kind'),season=a.get('season'),episode=a.get('episode'),air_date=a.get('episode_date'),ask_present=int(bool(a.get('ask'))),offer_present=int(bool(a.get('offer'))),deal_state=('yes' if deal is True else 'no' if deal is False else 'null' if 'deal_closed' in a else 'absent'),guide_url=a.get('episode_guide_url'),video_url=a.get('video_url')))
        for i,s in enumerate(src):
            tables['sources'].append(dict(id=c.slug,source_id=s.get('id') or f'legacy-{i+1}',source_type=s.get('source_type'),url=s.get('url'),source_access=s.get('accessed'),source_published=s.get('published'),status_url_match=int(canonical_source_url(s['url']) in sids)))
        for cl in d.get('claims',[]):tables['claims'].append(dict(id=c.slug,claim_id=cl['id'],level=cl['evidence_level'],source_ids='|'.join(cl['source_ids'])))
        for g in d.get('registry_records',[]):tables['registry'].append(dict(id=c.slug,entity_name=g.get('entity_name'),source_id=g.get('source_id'),accessed=g.get('accessed')))
        if cohort=='companion':
            v=ledger.get(k);assert v is not None,(k,'missing');tables['wave_check'].append(dict(id=c.slug,index_status=v['status'],json_status=raw,index_intent=v['page_intent'],route_type=route,index_as_of=v['review_as_of'],record_as_of=asof,index_source_n=int(v['source_count']),record_source_n=len(src)))
    assert len(ledger)==len(tables['wave_check']); assert len({r['id'] for r in tables['records']})==len(companies)
    con=sqlite3.connect(':memory:')
    for name,rows in tables.items():
        fields=list(rows[0]); numeric={k for k in fields if any(isinstance(r.get(k),int) for r in rows)}
        con.execute('CREATE TABLE '+name+' ('+', '.join('"'+k+'" '+('INTEGER' if k in numeric else 'TEXT') for k in fields)+')');con.executemany('INSERT INTO '+name+' VALUES ('+','.join('?' for k in fields)+')',[[r[k] for k in fields] for r in rows]);writecsv(DATA/(name+'.csv'),rows)
    facts=['id','name','family','cohort','as_of','outcome','eligible','first_season','first_air_date','status_url_n','company_path','input_file','input_locator'];writecsv(ROOT/'press-kit/open-facts.csv',tables['records'],facts)
    return con, tables
if __name__=='__main__':
    db,t=rebuild();print('Company decisions:',db.execute('SELECT outcome, count(*) FROM records GROUP BY outcome').fetchall());print('By family:',db.execute('SELECT family, eligible,count(*) FROM records GROUP BY 1,2').fetchall());print('Row counts:',{k:len(v) for k,v in t.items()});print('Wave discrepancies:',db.execute("SELECT * FROM wave_check WHERE index_status!=json_status OR index_source_n!=record_source_n OR index_as_of!=record_as_of OR (index_intent='verified article')!=(route_type='article')").fetchall());
