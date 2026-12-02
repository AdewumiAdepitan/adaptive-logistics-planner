"""Apply current full validators to saved runs without regenerating their plans."""
from pathlib import Path
import csv
import hashlib
import importlib.util
import json
import pandas as pd
import sys

REV=Path(__file__).resolve().parents[2]
ROOT=REV.parents[2]/'Project Data Verification/huawei_review/Logistics Planner'
ARCH=ROOT/'runs'
spec=importlib.util.spec_from_file_location('_archive_validation_planner',ROOT/'planner.py')
planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)
def load_result(folder):
    result={k:json.loads((folder/f).read_text()) for k,f in [('Journeys','journeys.json'),('Metrics','metrics.json')]}
    dtypes={k:str for k in ['Journey_ID','Vehicle_ID','Item_ID','Order_ID','Driver_ID','Shift_ID','Factory_ID','From_factory_ID','To_factory_ID','Start_factory_ID','End_factory_ID']}
    for name in ['Schedule','Movements','Item_completions','Order_results','Driver_roster','Driver_activity','Driver_reuse_links']:
        result[name]=pd.read_csv(folder/(name.lower()+'.csv'),dtype=dtypes)
    return result

if __name__=='__main__':
    rows=[]
    for run,scenario in [('g_175107_470230','Before'),('g_180334_989917','After'),('g_212102_920882','After')]:
        for pref in ['e','d','f','l']:
            folder=ARCH/run/pref
            cfg=json.loads((folder/'effective_settings.json').read_text())
            request=json.loads((folder/'request.json').read_text())
            api,_=planner._api(request['dispatch_policy'])
            data=api.load_dataset(folder/('inputs' if scenario=='Before' else 'upgraded_inputs'))
            ns,engine=api.make_engine(data,cfg['weights'],cfg['normalization_scales'],request['search'])
            with (folder/'fresh_results.csv').open(encoding='utf-8',newline='') as f:selected=[r for r in csv.DictReader(f) if r['Scenario']==scenario]
            assert len(selected)==6
            for r in selected:
                path=folder/r['Execution_folder']
                row={'run':run,'preference':pref,'scenario':scenario,'method':r['Method'],'execution':r['Execution_folder']}
                try:
                    ns['validate_staff_result'](load_result(path))
                    row.update(status='PASS',error='')
                except Exception as exc:
                    row.update(status='FAIL',error=f'{type(exc).__name__}: {exc}')
                rows.append(row)
    out=Path(__file__).resolve().parent
    with (out/'current_validator_archive_checks.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    paths=[ROOT/'planner.py',ROOT/'routing_engine.py',ROOT/'company_workflow.py',ROOT/'model_settings.json',ROOT/'dispatch_v3.py',ROOT/'dispatch_v4.py',*sorted((ROOT/'engine').glob('*.py'))]
    summary={'package_version':planner.VERSION,'executions':len(rows),'passed':sum(r['status']=='PASS' for r in rows),
        'failures':[r for r in rows if r['status']=='FAIL'],'new_optimization_runs':0,
        'source_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    (out/'current_validator_archive_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k!='source_hashes'},indent=2))
    sys.exit(0 if not summary['failures'] and len(rows)==72 else 1)
