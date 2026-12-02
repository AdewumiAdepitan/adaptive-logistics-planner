"""Inspect or functionally replay the original paper matrix after relocation."""
from pathlib import Path
import argparse
import csv
import hashlib
import importlib.util
import json
import platform
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
GROUPS={'current':'g_175107_470230','site71':'g_180334_989917',
        'repeat':'g_210345_124343','site04':'g_212102_920882'}
PREFS={'equal':'e','distance':'d','fulfilment':'f','lateness':'l'}
METHODS={'conventional':'Conventional','same_pickup':'Same-pickup consolidation','standard':'Standard reversal'}

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def api_at(folder,policy):
    path=folder/'planner.py'; spec=importlib.util.spec_from_file_location('_release_review_planner',path)
    planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)
    return planner._api(policy)[0]

def load_result(folder):
    import pandas as pd
    result={k:json.loads((folder/f).read_text()) for k,f in [('Journeys','journeys.json'),('Metrics','metrics.json')]}
    dtypes={k:str for k in ['Journey_ID','Vehicle_ID','Item_ID','Order_ID','Driver_ID','Shift_ID',
        'Factory_ID','From_factory_ID','To_factory_ID','Start_factory_ID','End_factory_ID']}
    for name in ['Schedule','Movements','Item_completions','Order_results','Driver_roster','Driver_activity','Driver_reuse_links']:
        result[name]=pd.read_csv(folder/(name.lower()+'.csv'),dtype=dtypes)
    return result

def review_all():
    rows=[]
    for label,group in GROUPS.items():
        for pref in PREFS.values():
            base=ROOT/'experiments/original/runs'/group/pref
            cfg=json.loads((base/'effective_settings.json').read_text())
            req=json.loads((base/'request.json').read_text())
            stage='Before' if label in {'current','repeat'} else 'After'
            api=api_at(ROOT/'planner',req['dispatch_policy'])
            data=api.load_dataset(base/('inputs' if stage=='Before' else 'upgraded_inputs'))
            ns,_=api.make_engine(data,cfg['weights'],cfg['normalization_scales'],req['search'])
            records=[r for r in read(base/'fresh_results.csv') if r['Scenario']==stage]
            if len(records)!=6:raise ValueError('Expected six executions')
            for r in records:
                ns['validate_staff_result'](load_result(base/r['Execution_folder']))
                rows.append({'group':label,'preference':pref,'method':r['Method'],'status':'PASS'})
    return {'status':'PASS','saved_plans_validated':len(rows),'main_matrix':72,'baseline_repeats':24,
            'new_optimization_runs':0,'details':rows}

def replay(args):
    group=GROUPS[args.group];pref=PREFS[args.preference]
    base=ROOT/'experiments/original/runs'/group/pref
    stage='Before' if args.group in {'current','repeat'} else 'After'
    req=json.loads((base/'request.json').read_text());cfg=json.loads((base/'effective_settings.json').read_text())
    name=f'Adaptive seed {args.seed}' if args.method=='adaptive' else METHODS[args.method]
    row=next(r for r in read(base/'fresh_results.csv') if r['Scenario']==stage and r['Method']==name)
    source=ROOT/('source_versions/original_generation' if args.source=='generation' else 'planner')
    if args.source=='generation':
        manifest=json.loads((base/'manifest.json').read_text())
        for name,digest in manifest['source_hashes'].items():
            if hashlib.sha256((source/name.replace('\\','/')).read_bytes()).hexdigest()!=digest:
                raise ValueError('Generation source mismatch: '+name)
    out=args.output.resolve()
    if out.exists():raise FileExistsError('Choose a NEW output folder')
    if any(out.is_relative_to(ROOT/p) for p in ['experiments','source_versions','planner','paper','third_party','provenance']):
        raise ValueError('Do not write replay output inside preserved materials')
    api=api_at(source,req['dispatch_policy'])
    data=api.load_dataset(base/('inputs' if stage=='Before' else 'upgraded_inputs'))
    start=time.perf_counter()
    run=api.optimize(data,cfg['weights'],cfg['normalization_scales'],method=args.method,
        seeds=[args.seed],search=req['search'])[0]
    # Apply the corrected current validator even to a generation-source replay.
    current=api_at(ROOT/'planner',req['dispatch_policy'])
    ns,_=current.make_engine(data,cfg['weights'],cfg['normalization_scales'],req['search'])
    ns['validate_staff_result'](run['result'])
    original=json.loads((base/row['Execution_folder']/'metrics.json').read_text())
    delta={k:run['result']['Metrics'][k]-float(v) for k,v in original.items()}
    current.save_execution(run,out)
    record={'group':args.group,'preference':args.preference,'method':args.method,'seed':args.seed,
        'source':args.source,'python':sys.version,'platform':platform.platform(),
        'elapsed_seconds':time.perf_counter()-start,'metric_differences':delta,
        'matches_within_1e_minus_8':all(abs(v)<1e-8 for v in delta.values()),
        'corrected_current_validator':'PASS',
        'role':'Functional replay, not a new research replicate; runtime not pooled with original timings'}
    (out/'replay_record.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    if not record['matches_within_1e_minus_8']:raise ValueError('Replay differs; see replay_record.json')
    return record

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    v=sub.add_parser('validate');v.add_argument('--report',type=Path)
    r=sub.add_parser('replay');r.add_argument('--group',choices=GROUPS,default='current')
    r.add_argument('--preference',choices=PREFS,default='equal')
    r.add_argument('--method',choices=[*METHODS,'adaptive'],default='conventional')
    r.add_argument('--seed',type=int,choices=[11,29,47],default=11)
    r.add_argument('--source',choices=['generation','current'],default='generation')
    r.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if sys.flags.optimize:raise RuntimeError('Run without -O or -OO')
    result=review_all() if args.action=='validate' else replay(args)
    if args.action=='validate' and args.report:
        if args.report.exists():raise FileExistsError('Choose a new report file')
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='details'},indent=2))
