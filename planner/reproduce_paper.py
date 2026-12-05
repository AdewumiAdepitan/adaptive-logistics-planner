"""Verify saved paper results, or rerun the complete frozen six-method study.

Default: read-only verification. --run creates an independent output directory;
it never silently replaces the published expected results. Numerical values
are compared, while wall-clock runtime is allowed to vary.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime
import argparse, hashlib, importlib.util, json, os, subprocess, sys, time

ROOT=Path(__file__).resolve().parent
STUDY=ROOT/'paper_study'
METRICS=['Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes','Objective_score']
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text(encoding='utf-8'))
def engine():
    spec=importlib.util.spec_from_file_location('_paper_planner',STUDY/'source/planner.py')
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj);return obj
def validate_source():
    protocol=load(STUDY/'protocol.json')
    if sha(STUDY/'protocol.json')!=load(STUDY/'protocol_lock.json')['sha256']:raise RuntimeError('Protocol changed')
    if sha(STUDY/'requests.json')!=protocol['requests_sha256']:raise RuntimeError('Requests changed')
    for relative,digest in protocol['frozen_files'].items():
        if sha(STUDY/relative)!=digest:raise RuntimeError('Frozen file changed: '+relative)
    # The ordinary notebook executes the same numerical implementation.
    names=['planner.py','routing_engine.py','dispatch_v3.py','dispatch_v4.py','matched_search.py']
    names += [str(p.relative_to(STUDY/'source')) for p in (STUDY/'source/engine').glob('*.py')]
    for name in names:
        if sha(ROOT/name)!=sha(STUDY/'source'/name):raise RuntimeError('Live code differs from paper source: '+name)
    return protocol
def worker(trial_id,output):
    protocol=validate_source();r=next(r for r in load(STUDY/'requests.json') if r['trial_id']==trial_id)
    planner=engine();out=Path(output)/trial_id
    config={'scenario_name':'Unified main study: '+trial_id,'data_directory':str(STUDY/'inputs'/r['resource']),
        'method':r['method'],'dispatch_policy':'optional_waiting','objective_preference':r['preference'],
        'adaptive_seeds':[r['seed']] if r['seed'] else [11],
        'normalization_scales':protocol['normalization_scales'],'search_variant':protocol['search_variant'],
        'forecast_allowance':protocol['forecast_allowance'],'search':protocol['search']}
    result=planner.run_plan(config,output=out,progress=lambda _:None)
    row=result['fresh'].iloc[0].to_dict();rows=result['executions'].values()
    decision_calls=sum(int(run['decision_log'].Forecast_calls.sum()) if 'Forecast_calls' in run['decision_log'] else 0 for run in rows)
    files={str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file() and p.name!='complete.json'}
    (out/'complete.json').write_text(json.dumps({'request':r,'summary':row,'optimization_forecasts':decision_calls,'output_hashes':files},indent=2),encoding='utf-8')
def verify(output,expected=None):
    protocol=validate_source();rows=load(STUDY/'requests.json');passed=0
    for r in rows:
        folder=Path(output)/r['trial_id'];record=load(folder/'complete.json')
        if record['request']!=r:raise AssertionError('Wrong request')
        for f,digest in record['output_hashes'].items():
            relative=Path(f.replace('\\','/'))
            if sha(folder/relative)!=digest:raise AssertionError('Output changed: '+str(folder/relative))
        values=record['summary'];scales=protocol['normalization_scales'];weights=protocol['priorities'][r['preference']]
        score=sum(w*values[m]/s for m,s,w in zip(METRICS[:3],scales,weights))
        if abs(score-values['Objective_score'])>1e-8:raise AssertionError('Score mismatch')
        if expected:
            old=load(Path(expected)/r['trial_id']/'complete.json')['summary']
            for key in METRICS+['Late_orders','Distinct_drivers','Driver_shifts']:
                if abs(values[key]-old[key])>1e-7:raise AssertionError(f'Replay differs: {r["trial_id"]}, {key}')
            # Plan output identity; exclude paths, timings and source metadata.
            for name in ['schedule.csv','movements.csv','order_results.csv','item_completions.csv','driver_roster.csv','driver_activity.csv','journeys.json']:
                current=next(folder.glob('*/b/'+name));prior=next((Path(expected)/r['trial_id']).glob('*/b/'+name))
                if sha(current)!=sha(prior):raise AssertionError('Plan differs: '+r['trial_id']+'/'+name)
        passed+=1
    report={'verified_executions':passed,'source_inputs_and_output_hashes':'PASS'}
    report['fresh_numeric_and_plan_replay']='PASS' if expected else 'Not run by this read-only check; use --run'
    print(json.dumps(report))
def run(output,workers):
    validate_source();requests=load(STUDY/'requests.json');output=Path(output);output.mkdir(parents=True,exist_ok=False)
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONUTF8':'1'}
    def execute(r):
        with (output/(r['trial_id']+'.log')).open('w',encoding='utf-8') as log:
            p=subprocess.run([sys.executable,__file__,'--worker',r['trial_id'],'--output',str(output)],stdout=log,stderr=subprocess.STDOUT,env=env,timeout=1200)
        if p.returncode:raise RuntimeError('Trial failed; retained log: '+r['trial_id'])
        return r['trial_id']
    started=time.perf_counter();n=0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(execute,r) for r in requests]):
            latest=future.result();n+=1
            state={'completed':n,'total':len(requests),'seconds':time.perf_counter()-started,'latest':latest}
            (output/'progress.json').write_text(json.dumps(state,indent=2))
            if n%10==0:print(json.dumps(state),flush=True)
    verify(output,STUDY/'results' if (STUDY/'results').exists() and output.resolve()!=(STUDY/'results').resolve() else None)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true',help='Rerun every method/seed/preference/resource combination')
    p.add_argument('--worker',help=argparse.SUPPRESS);p.add_argument('--workers',type=int,default=4)
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    if a.worker:worker(a.worker,a.output)
    elif a.run:run(a.output or STUDY/'repeats'/datetime.now().strftime('%Y%m%d_%H%M%S'),a.workers)
    else:verify(a.output or STUDY/'results')
if __name__=='__main__':main()
