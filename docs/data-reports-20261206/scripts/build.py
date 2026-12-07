"""Local, deterministic report builder. Reads SQL metrics and authored Markdown; no networking."""
import sys, re, json, html, math, textwrap, hashlib, csv
from pathlib import Path
from collections import Counter
from datetime import date
import matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import markdown
from extract import ROOT, DATA, PROV, rebuild, writecsv
from support import build_support

ED=ROOT/'editorial'; REP=ROOT/'reports'; CH=ROOT/'charts'; esc=lambda x:html.escape(str(x),quote=True)
ACCESS='December 6, 2026 (Eastern time)';PUB='https://github.com/smolkapps/defunct-company-tracker-articles';METHOD='https://defunctcompanies.com/methodology.html'
PL=re.compile(r'\{\{\s*(\w+)\s*\}\}');plt.rcParams.update({'font.family':'DejaVu Sans','svg.fonttype':'none','svg.hashsalt':'private-dct-reports','axes.unicode_minus':False})

def fmt(x):return str(x) if x is not None else 'unknown'
def md(text):return markdown.markdown(text,extensions=['tables','attr_list','sane_lists','md_in_html'],output_format='html5')
def render_chart(id,s,vs,rv):
    c=s['chart']; title=rv(c['title']);sub=rv(c.get('subtitle',''));note=rv(c.get('note','')); xlab=rv(c.get('xlabel','Number of companies')); labels=[rv(r['label']) for r in c['rows']]; vals=[vs[r['key']] for r in c['rows']]; assert len(vals)==len(labels) and all(isinstance(v,(int,float)) and v>=0 for v in vals),(id,vals)
    base=CH/s['slug']; rows=[{'category':l,'value':v,'unit':s['metrics'][r['key']]['unit'],'metric_key':r['key']} for l,v,r in zip(labels,vals,c['rows'])];writecsv(base.with_suffix('.csv'),rows)
    tl=textwrap.wrap(title,56); sl=textwrap.wrap(sub,91); foot=textwrap.wrap(note,108); labs=['\n'.join(textwrap.wrap(l,width=27)) for l in labels];dens=sum(max(1,len(l.splitlines())*.68) for l in labs);htop=.68+.32*len(tl)+.23*len(sl); bot=.65+.16*len(foot)+.3; height=htop+bot+max(1.8,.44*dens);fig=plt.figure(figsize=(10.2,height),facecolor='#fcfaf4'); ax=fig.add_axes([.34,bot/height,.58,(height-bot-htop)/height]);ax.set_facecolor('#fcfaf4');maxv=max(vals) or 1; bars=ax.barh(range(len(vals)),vals,height=.58,color=['#145b56' if v==maxv else '#448080' for v in vals]);ax.set_yticks(range(len(labels)),labels=labs,fontsize=10,color='#162d32');ax.invert_yaxis();ax.set_xlim(0,maxv*1.17);ax.xaxis.set_major_locator(MaxNLocator(nbins=6,integer=all(int(v)==v for v in vals)));ax.xaxis.grid(True,color='#dbdfd8',lw=.75);ax.set_axisbelow(True);ax.set_xlabel(xlab,fontsize=10,loc='left',color='#344b4b',labelpad=6);ax.tick_params(axis='both',length=0,pad=7);ax.tick_params(axis='x',labelsize=9,colors='#465b59');[sp.set_visible(False) for sp in ax.spines.values()];ax.axvline(0,color='#687e78',lw=1.1)
    for b,v in zip(bars,vals):ax.text(v+maxv*.018,b.get_y()+b.get_height()/2,fmt(v),va='center',fontsize=10,color='#173c38',fontweight='bold')
    def place(y,text,**kwargs): fig.text(.045,1-y/height,text,va='top',**kwargs)
    place(.17,'DEFUNCT COMPANY TRACKER   /   DATA REPORTS     '+id,fontsize=9,color='#386f68',weight='bold');place(.42,'\n'.join(tl),fontsize=18,color='#162f2d',weight='bold',linespacing=1.02);place(.47+.31*len(tl),'\n'.join(sl),fontsize=10.5,color='#455b56',linespacing=1.15)
    fig.text(.045,.15/height,'\n'.join(foot),fontsize=8.4,color='#465d57',va='bottom');a11y=title+'. '+'; '.join(f'{l}: {fmt(v)}' for l,v in zip(labels,vals))+'. '+note
    fig.savefig(base.with_suffix('.png'),dpi=150,metadata={'Title':title,'Description':a11y});fig.savefig(base.with_suffix('.svg'),metadata={'Title':title,'Description':a11y,'Date':None});plt.close(fig)
    return rows,a11y

def table(headers,rows):
    val=lambda x:fmt(x).replace('|','\\|').replace('\n',' ')
    return '\n'.join(['| '+' | '.join(map(val,headers))+' |','| '+' | '.join(':---' for _ in headers)+' |']+['| '+' | '.join(map(val,r))+' |' for r in rows]);

def main():
    REP.mkdir(exist_ok=True);CH.mkdir(exist_ok=True);db,t=rebuild();register=[];sources=[];meta=[];cards=[]; counts={}; build_support(db,t)
    defs=sorted(ED.glob('[0-9][0-9].json'));assert len(defs)==10, 'Expected ten numbered editorial files.'
    for ix,sp in enumerate(defs):
        s=json.loads(sp.read_text());id=sp.stem;slug=s['slug'];assert re.fullmatch('[a-z0-9-]+',slug); title=s['title'];vs={};template=sp.with_suffix('.md').read_text();rawspec=sp.read_text();chartkeys={v['key'] for v in s['chart']['rows']};
        for k,v in s['metrics'].items():
            q=v['sql'].strip();assert q.upper().startswith(('SELECT','WITH')),(id,k);a=db.execute(q).fetchall();assert len(a)==len(a[0])==1,(id,k,a);x=a[0][0];vs[k]=x
            usage=[]
            for lab,location in [('body or appendix',template),('how we counted',s['how']),('chart annotation',json.dumps({f:s['chart'].get(f,'') for f in ['note','title','subtitle','xlabel','rows']})),('metadata',json.dumps([title,s['description'],s['question']]))]:
                if k in PL.findall(location):usage.append(lab)
            if k in chartkeys:usage.append('chart and data table')
            register.append(dict(report_id=id,report_slug=slug,metric_key=k,meaning=v['label'],value=fmt(x),unit=v['unit'],used_in='; '.join(usage) or 'supporting check',source_query=q,source_file='data/*.csv as named in SQL'))
        rv=lambda z:PL.sub(lambda m:fmt(vs[m.group(1)]),str(z)); title=rv(title);desc=rv(s['description']);que=rv(s['question'])
        for j,v in enumerate(s.get('literals',[]),1):register.append(dict(report_id=id,report_slug=slug,metric_key='literal_'+str(j),meaning=v['label'],value=v['value'],unit=v.get('unit','source fact'),used_in='source-bound text or rule',source_query=v.get('sql') or 'Read source for stated figure or policy',source_file=v['source']))
        for v in s.get('checks',[]):sources.append(dict(report_id=id,company=v.get('company',''),url=v['url'],accessed=v['accessed'],result=v['result'],finding=v['finding']))
        rows,alt=render_chart(id,s,vs,rv);fig='![{}](../charts/{}.png)\n\n**Chart data.** {}\n\n{}\n\n[Vector chart](../charts/{}.svg) · [Chart CSV](../charts/{}.csv)'.format(alt.replace('[','(').replace(']',')'),slug,rv(s['chart'].get('note','')),table(['Category',rv(s['chart']['xlabel'])],[[row['category'],row['value']] for row in rows]),slug,slug)
        for j,ext in enumerate(s.get('extra_tables') or [],1):
            q=ext['sql'].strip().rstrip(';'); rec=db.execute(q); dat=rec.fetchall();names=[i[0] for i in rec.description]; assert len(names)==len(ext['columns']);fig+='\n\n**'+rv(ext['title'])+'**\n\n'+table(ext['columns'],dat)
            for l,row in enumerate(dat):
                for m,x in enumerate(row):
                    if x is None:continue
                    head=ext['columns'][m];register.append(dict(report_id=id,report_slug=slug,metric_key=f'table{j}_r{l+1}_c{m+1}',meaning=f'{ext["title"]}: {row[0]}, {head}',value=x,unit=head,used_in='supplementary table',source_query=f'SELECT "{names[m]}" FROM ({q}) LIMIT 1 OFFSET {l}',source_file='data/*.csv as named in SQL'))
        countbox='> **How we counted.** '+rv(s['how']).strip();assert '{COUNTBOX}' in template and '{FIGURE}' in template,(id,'insertions');body=rv(template).replace('{COUNTBOX}',countbox).replace('{FIGURE}',fig)
        citation=f'**Dataset citation.** *Defunct Company Tracker*, supplied December 2026 review snapshot, [record-level extract](../data/records.csv), consulted {ACCESS}. The [public project]({PUB}) and [live methodology]({METHOD}) were checked {ACCESS}; neither is a substitute for this exact version. Reproduce the figures from the [query register](../numbers-check.csv).'
        tail='\n\n'+citation+'\n\n**Corrections:** [Review placeholder](../corrections.html). No submission channel is active in this package.'
        full='# '+title+'\n\n'+body.strip()+tail+'\n';(REP/(slug+'.md')).write_text(full);cdata=md(body+tail);
        ld={'@context':'https://schema.org','@type':'Article','headline':title,'description':desc,'inLanguage':'en','isAccessibleForFree':True,'citation':{'@type':'Dataset','name':'Defunct Company Tracker, supplied December 2026 snapshot','description':'Selected research records; article eligibility is a historical editorial decision.','identifier':'DCT-private-2026-12-06','isBasedOn':PUB},'articleSection':'Data reports'};ldtxt=json.dumps(ld,ensure_ascii=False).replace('</','<\\/');(REP/(slug+'.jsonld')).write_text(json.dumps(ld,ensure_ascii=False,indent=2)+'\n');nav='<a href="../index.html">All reports</a> · <a href="../numbers-check.csv">Numbers check</a>'
        document=page(title,desc,'../',f'<nav>{nav}</nav><main><header><span class="over">DATA REPORT {id} &nbsp; / &nbsp; PRIVATE REVIEW</span><h1>{esc(title)}</h1><p class="deck">{esc(que)}</p></header><article>{cdata}</article></main><footer>{nav}</footer>',ldtxt);(REP/(slug+'.html')).write_text(document)
        meta.append(dict(report_id=id,title=title,description=desc,slug=slug,html_path='reports/'+slug+'.html',markdown_path='reports/'+slug+'.md',jsonld_path='reports/'+slug+'.jsonld',dataset_id='DCT-private-2026-12-06',dataset_path='data/records.csv',corrections_placeholder='corrections.html',visibility='private review; noindex, nofollow'))
        cards.append(f'<li><span class="cardno">{id}</span><div><a href="reports/{slug}.html">{esc(title)}</a><p>{esc(desc)}</p></div></li>')
    writecsv(ROOT/'numbers-check.csv',register);writecsv(ROOT/'metadata.csv',meta);writecsv(PROV/'case-source-checks.csv',sources);n=db.execute("SELECT count(*),sum(eligible),sum(1-eligible) FROM records").fetchone();index=f'<main><header><span class="over">RESEARCH EDITION &nbsp; / &nbsp; PRIVATE REVIEW</span><h1>What the tracker can tell us</h1><p class="deck">{n[0]} researched companies. {n[1]} eligible articles. {n[2]} withheld decisions. Ten reports on what the evidence shows, and where it stops.</p></header><ol class="index">'+''.join(cards)+'</ol></main><footer><a href="README.md">Review guide</a> · <a href="data/records.csv">Records</a> · <a href="numbers-check.csv">Numbers check</a></footer>'; (ROOT/'index.html').write_text(page('Defunct Company Tracker | Data reports','Private research edition.','',index));(ROOT/'corrections.html').write_text(page('Corrections | Review placeholder','Private editorial placeholder.','','<nav><a href="index.html">All reports</a></nav><main><header><span class="over">PRIVATE REVIEW</span><h1>Corrections placeholder</h1><p class="deck">Nothing is submitted here.</p></header><article><p>To prepare a correction offline, note the report title, company ID or metric key, the disputed wording and a dated source that supports the change. Michael must review it and select a corrections destination before any future use. No form, mailbox or tracking is configured.</p></article></main>'))
    print(f'Rebuilt {len(meta)} reports and {len(register)} registered figures or source checks.')

def page(title,desc,prefix,content,jsonld=None):
    return '<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>'+esc(title)+'</title><meta name="description" content="'+esc(desc)+'"><link rel="stylesheet" href="'+prefix+'reading.css">'+('<script type="application/ld+json">'+jsonld+'</script>' if jsonld else '')+'</head><body><a class="skip" href="#content">Skip to content</a><div id="content" class="shell">'+content+'</div></body></html>\n'
if __name__=='__main__':main()
