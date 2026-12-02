"""Read-only, independent service/loading checks on all 72 reported executions."""
from pathlib import Path
from collections import Counter
import csv
import json

REV=Path(__file__).resolve().parents[2]
WORKSPACE=REV.parents[2]
ARCH=WORKSPACE/'Project Data Verification/huawei_review/Logistics Planner/runs'
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
items={r['Item_ID']:r for r in rows(ARCH/'g_175107_470230/inputs/items.csv')}
jobs={r['Job_ID']:r['Item_IDs'].split(';') for r in rows(REV/'data/selected_decisions/job_key.csv')}
checks=[]
for run,scenario in [('g_175107_470230','Before'),('g_180334_989917','After'),('g_212102_920882','After')]:
    for pref in ['e','d','f','l']:
        folder=ARCH/run/pref
        chosen=[r for r in rows(folder/'fresh_results.csv') if r['Scenario']==scenario]
        assert len(chosen)==6
        for row in chosen:
            src=folder/row['Execution_folder'];js=json.loads((src/'journeys.json').read_text())
            seen=[];loaded=[];unloaded=[];peak=0.0
            for jid,j in js.items():
                seen.extend(j['Job_IDs']);expected=Counter(i for g in j['Job_IDs'] for i in jobs[g])
                load=Counter(i for v in j['Visits'] for i in v['Load_items'])
                unload=Counter(i for v in j['Visits'] for i in v['Unload_items'])
                assert load==unload==expected,(src,jid,'job/item binding')
                stack=[];q=0.0
                for v in j['Visits']:
                    for iid in v['Unload_items']:
                        assert stack and stack.pop()==iid,(src,jid,'LIFO/precedence')
                        assert v['Factory_ID']==items[iid]['Delivery_ID']
                        q-=float(items[iid]['Demand']);unloaded.append(iid)
                        assert q>=-1e-8
                    for iid in v['Load_items']:
                        assert v['Factory_ID']==items[iid]['Pickup_ID']
                        stack.append(iid);q+=float(items[iid]['Demand']);loaded.append(iid)
                        assert q<=15.0+1e-8,(src,jid,'capacity')
                        peak=max(peak,q)
                assert not stack and abs(q)<1e-8
                for g in j['Job_IDs']:
                    for action in ['Load_items','Unload_items']:
                        h=[k for k,v in enumerate(j['Visits']) if any(i in v[action] for i in jobs[g])]
                        assert len(h)==1,(src,jid,g,'job together')
            assert Counter(seen)==Counter({g:1 for g in jobs})
            assert Counter(loaded)==Counter(unloaded)==Counter({i:1 for i in items})
            comp=rows(src/'item_completions.csv')
            assert Counter(r['Item_ID'] for r in comp)==Counter({i:1 for i in items})
            checks.append(dict(Run=run,Preference=pref,Scenario=scenario,Method=row['Method'],
                Execution=row['Execution_folder'],Jobs=len(seen),Items=len(loaded),Peak_load=peak,Status='PASS'))
assert len(checks)==72
out=Path(__file__).resolve().parent
with (out/'reported_service_checks.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(checks[0]));w.writeheader();w.writerows(checks)
summary=dict(executions=72,job_assignments=sum(r['Jobs'] for r in checks),item_deliveries=sum(r['Items'] for r in checks),
    scope='Equations (5)-(7), (11)-(12), item origin/destination and pickup precedence; saved executions only',
    status='PASS',new_optimization_runs=0)
(out/'reported_service_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
