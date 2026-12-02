"""Frozen, sequential current-case budget experiment; historical runs are read only."""
from pathlib import Path
import argparse
from copy import deepcopy
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import sys
import tempfile
import time

# Set before pandas/numpy import. Route evaluation is sequential; no run workers.
THREADS = {k:'1' for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS',
                          'NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS']}
os.environ.update(THREADS)

REV = Path(__file__).resolve().parents[1]
ACTIVE = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
EXP = ACTIVE.parent / 'budget_review_20261201'
SOURCE = EXP / 'source/Logistics Planner'
INPUTS = EXP / 'inputs'
HIST = ACTIVE / 'runs/g_175107_470230'
SCALES = [1019.4,146.89933333333335,240.]
PREFS = {'equal':[1/3]*3,'distance':[.6,.2,.2],'fulfilment':[.2,.6,.2],'lateness':[.2,.2,.6]}
SEEDS = [11,29,47]
BUDGETS = [10,30,60,120]
FILES = ['factories.csv','orders.csv','items.csv','travel.csv','vehicles.csv','initial_vehicle_states.csv']

def stamp():
    return datetime.now(timezone.utc).isoformat()

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_json(path, obj):
    path.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')

def write_csv(path, rows):
    if not rows:
        return
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def load_module(path, name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def frozen_hashes():
    excluded={'__pycache__','.ipynb_checkpoints'}
    return {str(p.relative_to(EXP)):digest(p) for p in sorted((EXP/'source').rglob('*'))
            if p.is_file() and not excluded.intersection(p.parts) and p.suffix!='.pyc'} | {
            str(p.relative_to(EXP)):digest(p) for p in sorted(INPUTS.glob('*.csv'))}

def prepare():
    if EXP.exists():
        raise FileExistsError(f'Experiment already exists: {EXP}; use --run to resume the frozen schedule')
    EXP.mkdir()
    shutil.copytree(ACTIVE,SOURCE,ignore=shutil.ignore_patterns('runs','validation','__pycache__','.git','.ipynb_checkpoints'))
    INPUTS.mkdir()
    for name in FILES:
        shutil.copy2(HIST/'e/inputs'/name,INPUTS/name)
    shutil.copy2(Path(__file__),EXP/'runner_frozen.py')
    # Frozen copy uses the same resolved experiment/source paths; retain the
    # canonical runner hash and verify it before every execution.
    schedule=[]
    for pi,(pref,weights) in enumerate(PREFS.items()):
        for si,seed in enumerate(SEEDS):
            method=['conventional','same_pickup','standard'][si]
            schedule.append({'run_id':f'{pref}_{method}','preference':pref,'weights':weights,
                             'method':method,'seed':None,'adaptive_iterations':30})
            rotation=(pi*len(SEEDS)+si)%len(BUDGETS)
            order=BUDGETS[rotation:]+BUDGETS[:rotation]
            for budget in order:
                schedule.append({'run_id':f'{pref}_adaptive_{seed}_i{budget}',
                                 'preference':pref,'weights':weights,'method':'adaptive',
                                 'seed':seed,'adaptive_iterations':budget})
    assert len(schedule)==60
    info={'prepared_utc':stamp(),'frozen':True,'current_resources_only':True,
          'historical_data_source':str(HIST/'e/inputs'), 'normalization_scales':SCALES,
          'policy':'optional_waiting','standard_passes':50,'adaptive_budgets':BUDGETS,
          'seeds':SEEDS,'planned_adaptive_executions':48,'planned_control_executions':12,
          'order_rule':'Per preference/seed block: deterministic control, then rotated four-budget order; no outcome-based stopping',
          'timer':'API optimize runtime includes routing, result construction and validation; excludes data/engine setup and saving. Additional outer elapsed time is recorded.',
          'effort_counter':'Wrap the shared v4 rollout closure; count all complete-queue rollout invocations, including standard initialization, repair scoring and dispatch-consistency continuations. Not only unique adaptive forecasts; not a matched-effort design.',
          'hardware':{'cpu':'Intel(R) Core(TM) i7-9850H CPU @ 2.60GHz','physical_cores':6,
                      'logical_processors':12,'physical_memory_bytes':34074091520,
                      'source':'Read-only Get-CimInstance Win32_Processor/Win32_ComputerSystem on 2026-12-01'},
          'environment':{'python':sys.version,'executable':sys.executable,'os':platform.platform(),
                         'processor':platform.processor(),'thread_environment':THREADS,
                         'dependencies':{d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']}},
          'source_and_input_sha256':frozen_hashes(),'runner_sha256':digest(EXP/'runner_frozen.py'),
          'schedule':schedule,
          'original_protocol_sha256':digest(REV/'audit/phase3/NEXT_EXPERIMENT_PROTOCOL.txt'),
          'historical_source_not_relabelled':True,
          'interpretation':'Within this fixed case and three seeds; budgets can alter the dynamic trajectory. No independent demand replication, optimality or ideal iteration count established.'}
    write_json(EXP/'protocol_frozen.json',info)
    shutil.copy2(REV/'audit/phase3/NEXT_EXPERIMENT_PROTOCOL.txt',EXP/'protocol_text_frozen.txt')
    write_json(EXP/'status.json',{'completed':False,'completed_executions':0,'total_executions':60,'updated_utc':stamp()})
    print(json.dumps({'experiment':str(EXP),'prepared_runs':len(schedule),
                      'python':platform.python_version(),
                      'pandas':importlib.metadata.version('pandas')},indent=2),flush=True)

def api_and_counter(planner, instrument=True):
    api,_=planner._api('optional_waiting')
    original=api.make_engine
    counts={'complete_queue_rollout_calls':0}
    def instrumented(*args,**kwargs):
        ns,e=original(*args,**kwargs)
        if instrument:
            guard=e['v2_rollout']
            cell=guard.__closure__[guard.__code__.co_freevars.index('rollout')]
            rollout=cell.cell_contents
            assert rollout.__name__=='rollout'
            def counted(*a,**k):
                counts['complete_queue_rollout_calls']+=1
                return rollout(*a,**k)
            cell.cell_contents=counted
            # score_plan/choose/guarded_rollout share this one closure cell.
            assert any(c is cell for c in e['v2_choose'].__closure__)
        return ns,e
    api.make_engine=instrumented
    return api,counts

def self_check():
    planner=load_module(SOURCE/'planner.py','_frozen_budget_planner_check')
    fixture=load_module(SOURCE/'tests/test_company_workflow.py','_frozen_budget_fixture')
    with tempfile.TemporaryDirectory(dir=EXP) as directory:
        data_dir=fixture.make_company_fixture(Path(directory)/'data')
        records=[]
        for instrument in [False,True]:
            api,counter=api_and_counter(planner,instrument)
            data=api.load_dataset(data_dir)
            run=api.optimize(data,[1/3]*3,[10.,100.,240.],method='adaptive',seeds=[11],
                             search={'adaptive_iterations':10,'standard_passes':50})[0]
            records.append((run,counter))
        import pandas as pd
        assert records[0][0]['result']['Metrics']==records[1][0]['result']['Metrics']
        assert records[0][0]['result']['Journeys']==records[1][0]['result']['Journeys']
        for key in ['Schedule','Movements','Order_results','Driver_roster','Driver_activity']:
            pd.testing.assert_frame_equal(records[0][0]['result'][key],records[1][0]['result'][key])
        assert records[1][1]['complete_queue_rollout_calls']>0
        write_json(EXP/'instrumentation_self_check.json',{'passed':True,
            'synthetic_optimization_runs':2,'included_in_research_matrix':False,
            'unchanged_metrics_journeys_and_schedule_tables':True, 'counter':records[1][1]})
        print(json.dumps({'instrumentation_self_check':'PASS','counter':records[1][1]}),flush=True)

def run_experiment():
    protocol=json.loads((EXP/'protocol_frozen.json').read_text())
    assert frozen_hashes()==protocol['source_and_input_sha256'],'Frozen source/input changed'
    assert digest(Path(__file__))==protocol['runner_sha256'],'Runner changed since freeze'
    assert json.loads((EXP/'instrumentation_self_check.json').read_text())['passed']
    planner=load_module(SOURCE/'planner.py','_frozen_budget_planner')
    summary=[]
    started=time.perf_counter()
    for number,request in enumerate(protocol['schedule'],1):
        assert frozen_hashes()==protocol['source_and_input_sha256'],'Frozen source/input changed'
        folder=EXP/'executions'/request['run_id']
        if (folder/'run_record.json').exists():
            record=json.loads((folder/'run_record.json').read_text())
            assert record['completed'] and record['request']==request
            assert all(digest(folder/name)==value for name,value in record['output_sha256'].items())
            summary.append(record['summary'])
            continue
        if folder.exists():
            raise RuntimeError(f'Incomplete execution requires review before retry: {folder}')
        print(json.dumps({'starting':number,'total':60,**request,'utc':stamp()}),flush=True)
        api,counter=api_and_counter(planner)
        data=api.load_dataset(INPUTS)
        t=time.perf_counter()
        run=api.optimize(data,request['weights'],SCALES,method=request['method'],
                         seeds=[request['seed']] if request['seed'] is not None else [11],
                         search={'adaptive_iterations':request['adaptive_iterations'],'standard_passes':50})[0]
        outer=time.perf_counter()-t
        result=run['result'];ops=run['operator_log'];decisions=run['decision_log']
        consistency=result.get('Dispatch_consistency')
        if consistency is not None:
            assert consistency.Passed.all() and consistency.Absolute_error.le(1e-7).all()
        if request['method']=='adaptive':
            multi=decisions.loc[decisions.Eligible_jobs>1]
            expected=set(map(float,multi.Decision_minutes))
            assert set(map(float,ops.Decision_minutes))==expected
            for _,group in ops.groupby('Decision_minutes'):
                assert list(group.Iteration)==list(range(1,request['adaptive_iterations']+1))
        api.save_execution(run,folder)
        write_json(folder/'request.json',request)
        row={k:request[k] for k in ['run_id','preference','method','seed','adaptive_iterations']}
        row.update(result['Metrics'])
        row.update({'Late_orders':int(result['Order_results'].Lateness_minutes.gt(1e-8).sum()),
                    'Distinct_drivers':int(result['Driver_roster'].Driver_ID.nunique()),
                    'Driver_shifts':len(result['Driver_roster']),'Runtime_seconds':run['runtime_seconds'],
                    'Outer_seconds':outer,**counter,'Operator_iteration_records':len(ops),
                    'Dispatch_consistency_checks':len(consistency) if consistency is not None else 0,
                    'Feasible':True})
        record={'completed':True,'completed_utc':stamp(),'request':request,'summary':row,
                'output_sha256':{str(p.relative_to(folder)):digest(p) for p in sorted(folder.rglob('*')) if p.is_file()}}
        write_json(folder/'run_record.json',record)
        summary.append(row)
        write_csv(EXP/'results.csv',summary)
        write_json(EXP/'status.json',{'completed':len(summary)==60,'completed_executions':len(summary),
                   'total_executions':60,'last_run':request['run_id'],'updated_utc':stamp(),
                   'session_elapsed_seconds':time.perf_counter()-started})
        print(json.dumps({'finished':number,'total':60,'run_id':request['run_id'],
                          'J':row['Objective_score'],'seconds':row['Runtime_seconds'],**counter}),flush=True)
    assert len(summary)==60 and frozen_hashes()==protocol['source_and_input_sha256']
    print(json.dumps({'completed':60,'folder':str(EXP)}),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','self-check','run'])
    args=parser.parse_args()
    {'prepare':prepare,'self-check':self_check,'run':run_experiment}[args.mode]()
