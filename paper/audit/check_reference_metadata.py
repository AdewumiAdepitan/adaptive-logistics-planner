"""Check bibliographic DOI metadata at the primary Crossref registry.

This checks identity/metadata, not whether a paper supports every cited claim.
Author-deposited arXiv, conference PDF and undated code sources are reviewed
separately because they are not all Crossref journal records.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import re
import unicodedata
import time
from urllib.request import Request, urlopen
from urllib.parse import quote

REV=Path(__file__).resolve().parents[1]
OUT=REV/'audit/phase6/references'

def normalize(text):
    text=unicodedata.normalize('NFKD',text)
    return re.sub('[^a-z0-9]','',text.lower())

def fetch(entry):
    key,body=entry
    def field(name):
        m=re.search(r'\b'+name+r'\s*=\s*\{',body)
        if not m:return ''
        depth=1;start=m.end()
        for i in range(start,len(body)):
            if body[i]=='{':depth+=1
            if body[i]=='}':depth-=1
            if depth==0:return body[start:i]
        raise ValueError('Unclosed field: '+key+'/'+name)
    doi=field('doi');title=field('title');year=field('year')
    row={'key':key,'doi':doi,'article_title':title,'article_year':year}
    if not doi or doi.startswith('10.48550/'):
        return {**row,'status':'separate_primary_source_review'}
    url='https://api.crossref.org/works/'+quote(doi,safe='')
    try:
        cached=OUT/(key+'.json')
        if cached.exists():data=json.loads(cached.read_text(encoding='utf-8'))
        else:
            time.sleep(1)
            request=Request(url,headers={'User-Agent':'ResearchBibliographyReview/1.0','Accept':'application/json'})
            with urlopen(request,timeout=35) as response:data=json.load(response)['message']
            data={k:v for k,v in data.items() if k in {'title','author','volume','issue','page',
                'article-number','published','published-print','published-online','issued','DOI','URL','container-title'}}
            cached.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
        actual=data.get('title',[''])[0]
        actualpages=data.get('page',data.get('article-number',''))
        declared_families=[normalize(a.split(',')[0]) for a in field('author').split(' and ')]
        registry_families=[normalize(a.get('family','')) for a in data.get('author',[])]
        years={str(data[k]['date-parts'][0][0]) for k in ['published','published-print','published-online','issued']
               if data.get(k,{}).get('date-parts')}
        return {**row,'status':'matched' if normalize(title)==normalize(actual) and year in years else 'review',
            'registry_title':actual,'registry_years':';'.join(sorted(years)),
            'registry_authors':'; '.join(' '.join([a.get('given',''),a.get('family','')]) for a in data.get('author',[])),
            'registry_volume':data.get('volume',''),'registry_issue':data.get('issue',''),
            'registry_pages':actualpages,'registry_url':url,
            'volume_matches':field('volume')==data.get('volume',''),
            'pages_match':field('pages').replace('--','-')==actualpages,
            'author_families_match':declared_families==registry_families}
    except Exception as exc:
        return {**row,'status':'retrieval_failed','error':str(exc),'registry_url':url}

if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    bib=(REV/'references.bib').read_text(encoding='utf-8')
    entries=[(m[1],m[2]) for m in re.finditer(r'@\w+\{([^,]+),\s*(.*?)(?=\n@|\Z)',bib,re.S)]
    with ThreadPoolExecutor(max_workers=1) as pool:rows=list(pool.map(fetch,entries))
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/'metadata_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
    summary={'entries':len(rows),'matched':sum(r['status']=='matched' for r in rows),
             'needs_review':[r for r in rows if r['status'] in {'review','retrieval_failed'}],
             'separate_primary_sources':[r['key'] for r in rows if r['status']=='separate_primary_source_review'],
             'metadata_field_differences':[r['key'] for r in rows if r['status']=='matched'
                 and not all(r[k] for k in ['volume_matches','pages_match','author_families_match'])],
             'scope':'Bibliographic identity/title/year check; authors/volume/pages are recorded for manual comparison. Not a full-text support audit.'}
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(summary,indent=2,ensure_ascii=False))
