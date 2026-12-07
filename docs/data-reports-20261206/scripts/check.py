"""Validate the private deliverable without sending network requests. Run after build.py."""
from bs4 import BeautifulSoup
import csv,re,json,hashlib
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit,unquote
from extract import ROOT,PROV,rebuild,writecsv

def rows(p):
    with open(p,encoding='utf-8',newline='') as f:return list(csv.DictReader(f))

def prose_len(html):
    return len(re.findall(r"\b[\w]+(?:['’\-][\w]+)*\b",html,flags=re.U))

def main():
    db,t=rebuild();db.execute('PRAGMA query_only=ON');met=rows(ROOT/'metadata.csv'); ns=rows(ROOT/'numbers-check.csv'); oracle=rows(PROV/'route-oracle.csv');route={r['company_path']:r['route_type'] for r in oracle};assert len(met)==len(set(x['slug'] for x in met))==10
    cmp=lambda x: sorted((r['id'],r['company_path'],r['route_type']) for r in x); assert cmp(oracle)==cmp(t['records']),'Changed decision relative to original local renderer'
    for line in (PROV/'input-sha256.txt').read_text().splitlines():
        h,p=line.split(None,1);assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h,p
    assert db.execute('select count(*),sum(eligible),sum(1-eligible) from records').fetchone()==(161,125,36)
    assert db.execute("SELECT count(*) FROM wave_check WHERE index_status<>json_status OR index_as_of<>record_as_of OR index_source_n<>record_source_n OR (index_intent='verified article')<>(route_type='article')").fetchone()[0]==0
    output=[]
    for m in met:
        id=m['report_id'];s=m['slug'];p=ROOT/m['html_path'];ht=p.read_text();soup=BeautifulSoup(ht,'html.parser');node=json.loads(soup.find('script',type='application/ld+json').string);assert node['@type']=='Article' and node['headline']==m['title'];assert soup.h1.get_text()==m['title'] and soup.find('meta',attrs={'name':'description'})['content']==m['description'];assert 'noindex' in soup.find('meta',attrs={'name':'robots'})['content'];assert 'How we counted' in soup.get_text();assert soup.find('img',alt=True) and soup.find('table') and soup.find('blockquote');assert not soup.find(['form','iframe']);assert all(tag.get('type')=='application/ld+json' for tag in soup.select('script'));assert '{FIGURE}' not in ht and '{COUNTBOX}' not in ht and '{{' not in ht
        words=[];outlinks=0;cmpaths=set();appendix=False
        for e in soup.article.children:
            if getattr(e,'name',None) in {'h2','h3'} and re.search(r'company notes|company.by.company|company appendix',e.get_text(),re.I):appendix=True
            if appendix:continue
            if getattr(e,'name',None)=='p' and not e.find('img') and not e.get_text().startswith(('Chart data.','Vector chart','Complete season coverage')):words.append(e.get_text(' ',strip=True))
        total=prose_len(' '.join(words));assert appendix,(id,'missing company appendix');assert 1180<=total<=2000,(id,total,'feature length outside tolerance; inspect section conventions')
        for a in soup.select('[href], img[src]'):
            link=a.get('href',a.get('src',''));u=urlsplit(link)
            if u.netloc:
                assert u.scheme in ['https','http'] and not u.username and not u.password,link
                if u.hostname=='defunctcompanies.com' and u.path.startswith('/companies/'):
                    assert u.path in route,(id,link);cmpaths.add(u.path)
                outlinks+=1
            elif u.path:
                f=(p.parent/unquote(u.path)).resolve();assert f.is_relative_to(ROOT) and f.is_file(),(id,link)
        assert cmpaths,(id,'missing company page links');local_ns=[r for r in ns if r['report_id']==id];mk={n['metric_key']:n for n in local_ns};assert len(local_ns)==len(mk); replay=0
        for r in local_ns:
            if r['source_query'].upper().startswith(('SELECT','WITH')):
                val=db.execute(r['source_query']).fetchall();assert len(val)==len(val[0])==1,(id,r['metric_key']); assert str(val[0][0] if val[0][0] is not None else 'unknown')==r['value'],(id,r['metric_key']);replay+=1
            else:assert r['source_file'] and r['unit']
        ch=rows(ROOT/'charts'/f'{s}.csv');assert all(r['value']==mk[r['metric_key']]['value'] for r in ch);assert (ROOT/'charts'/f'{s}.png').read_bytes().startswith(b'\x89PNG');assert '<svg' in (ROOT/'charts'/f'{s}.svg').read_text();assert node==json.loads((ROOT/m['jsonld_path']).read_text());assert len(soup.select('img'))==1;assert len(ch)>1
        for e in soup(['script','style']):e.decompose()
        visible=soup.get_text(' ',strip=True);assert '—' not in visible and '--' not in visible,(id,'prohibited dash in visible report')
        output.append(dict(report_id=id,slug=s,feature_prose_words=total,registered_figures=len(local_ns),rerun_scalar_queries=replay,chart_categories=len(ch),distinct_tracker_paths=len(cmpaths),status='pass'))
    writecsv(PROV/'report-checks.csv',output)
    for key in ['id','name','as_of','outcome','company_path','input_file','input_locator']:
        assert [str(r[key] if r[key] is not None else '') for r in t['records']]==[r[key] for r in rows(ROOT/'press-kit/open-facts.csv')]
    print('All original build routes agree. All registered scalar queries and chart series replayed. Local links, metadata, layouts and book length checks passed.');print('Feature prose word counts:',[r['feature_prose_words'] for r in output])
if __name__=='__main__':main()
