"""Check job metadata against item visits in the twelve archived selected plans."""
from pathlib import Path
from collections import Counter
import csv
import json

REV=Path(__file__).resolve().parents[2]
DATA=REV/'data/selected_decisions'
with (DATA/'job_key.csv').open(encoding='utf-8',newline='') as f:
    jobs={r['Job_ID']:r['Item_IDs'].split(';') for r in csv.DictReader(f)}
records=[]
for folder in sorted((DATA/'raw').iterdir()):
    if not folder.is_dir():continue
    journeys=json.loads((folder/'journeys.json').read_text())
    seen=[];loads=[];unloads=[]
    for jid,j in journeys.items():
        ids=j['Job_IDs'];seen.extend(ids)
        expected=Counter(i for g in ids for i in jobs[g])
        loaded=Counter(i for v in j['Visits'] for i in v['Load_items'])
        delivered=Counter(i for v in j['Visits'] for i in v['Unload_items'])
        assert loaded==expected==delivered,(folder.name,jid,'Job/item binding mismatch')
        for g in ids:
            for action in ['Load_items','Unload_items']:
                positions=[h for h,v in enumerate(j['Visits']) if any(i in v[action] for i in jobs[g])]
                assert len(positions)==1,(folder.name,jid,g,action,'Job items split across visits')
        loads.extend(loaded.elements());unloads.extend(delivered.elements())
    assert Counter(seen)==Counter({g:1 for g in jobs})
    assert len(loads)==len(set(loads))==95 and Counter(loads)==Counter(unloads)
    records.append({'plan':folder.name,'job_assignments_checked':len(seen),'items_checked':len(loads),'journeys_checked':len(journeys),'status':'PASS'})
assert len(records)==12
summary={'scope':'Binding of declared jobs to actual item visits, including common job pickup/delivery visits',
    'plans':len(records),'assignments':sum(r['job_assignments_checked'] for r in records),'records':records,
    'note':'Checks these saved plans only; does not repair or certify the general validator.'}
(Path(__file__).resolve().parent/'saved_plan_bindings.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
