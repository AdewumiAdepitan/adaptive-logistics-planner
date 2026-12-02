"""Verify and summarize all preregistered runs without selecting favorable trials."""
from pathlib import Path
import csv
import hashlib
import json
import math
import statistics
import importlib.util

REV = Path(__file__).resolve().parents[1]
ACTIVE = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
EXP = ACTIVE.parent / 'budget_review_20261201'
OUT = REV / 'audit/phase4'
DATA = REV / 'data/budget_experiment'
BUDGETS = [10,30,60,120]
PREFS = ['equal','distance','fulfilment','lateness']
SEEDS = [11,29,47]
METRICS = ['Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes','Objective_score']

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def csv_rows(path):
    with path.open(newline='',encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def save_csv(name,rows):
    with (DATA/name).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

if __name__=='__main__':
    status=json.loads((EXP/'status.json').read_text())
    assert status['completed'] and status['completed_executions']==60, status
    protocol=json.loads((EXP/'protocol_frozen.json').read_text())
    assert all(sha(EXP/name)==value for name,value in protocol['source_and_input_sha256'].items())
    assert sha(EXP/'runner_frozen.py')==protocol['runner_sha256']
    def module(path,name):
        spec=importlib.util.spec_from_file_location(name,path)
        value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
        return value
    frozen=module(EXP/'source/Logistics Planner/planner.py','_budget_saved_validation')
    api,_=frozen._api('optional_waiting')
    data=api.load_dataset(EXP/'inputs')
    loader=module(REV/'audit/phase1/revalidate_archives.py','_budget_result_loader')
    validators={};saved_checks=[]
    records=[]
    for request in protocol['schedule']:
        folder=EXP/'executions'/request['run_id']
        record=json.loads((folder/'run_record.json').read_text())
        assert record['completed'] and record['request']==request
        assert all(sha(folder/name)==value for name,value in record['output_sha256'].items())
        r=record['summary']
        assert r['Feasible']
        cache_key=(request['preference'],request['adaptive_iterations'])
        if cache_key not in validators:
            ns,_=api.make_engine(data,request['weights'],protocol['normalization_scales'],
                                 {'standard_passes':50,'adaptive_iterations':request['adaptive_iterations']})
            validators[cache_key]=ns['validate_staff_result']
        saved=loader.load_result(folder)
        validators[cache_key](saved)
        assert all(abs(saved['Metrics'][k]-r[k])<1e-10 for k in METRICS)
        saved_checks.append({'run_id':request['run_id'],'saved_plan_revalidation':'PASS',
                             'summary_matches_saved_metrics':True})
        calc=sum(w*float(r[k])/scale for w,k,scale in zip(request['weights'],METRICS[:3],protocol['normalization_scales']))
        assert abs(calc-r['Objective_score'])<1e-10
        records.append(r)
    assert len({r['run_id'] for r in records})==60
    OUT.mkdir(exist_ok=True);DATA.mkdir(exist_ok=True)
    save_csv('all_fresh_runs.csv',records)
    save_csv('saved_plan_validation.csv',saved_checks)
    summaries=[];paired=[];reproduction=[]
    for pref in PREFS:
        subset=[r for r in records if r['preference']==pref]
        standard=next(r for r in subset if r['method']=='standard')
        for budget in BUDGETS:
            group=[r for r in subset if r['method']=='adaptive' and r['adaptive_iterations']==budget]
            assert sorted(r['seed'] for r in group)==SEEDS
            row={'preference':pref,'adaptive_iterations':budget,'runs':len(group)}
            scores=[r['Objective_score'] for r in group]
            row.update({'mean_J':statistics.mean(scores),'sample_sd_J':statistics.stdev(scores),
                        'min_J':min(scores),'max_J':max(scores),
                        'mean_runtime_seconds':statistics.mean(r['Runtime_seconds'] for r in group),
                        'mean_rollout_calls':statistics.mean(r['complete_queue_rollout_calls'] for r in group),
                        'mean_multi_job_decisions':statistics.mean(r['Operator_iteration_records']/budget for r in group),
                        'mean_distance_km':statistics.mean(r['Total_distance_km'] for r in group),
                        'mean_fulfilment_minutes':statistics.mean(r['Mean_fulfilment_minutes'] for r in group),
                        'mean_lateness_minutes':statistics.mean(r['Mean_lateness_minutes'] for r in group),
                        'fresh_standard_J':standard['Objective_score'],
                        'seeds_better_than_standard':sum(r['Objective_score']<standard['Objective_score']-1e-9 for r in group)})
            baseline=[r['Objective_score'] for r in subset if r['method']=='adaptive' and r['adaptive_iterations']==30]
            row['mean_J_reduction_vs_30_percent']=100*(statistics.mean(baseline)-row['mean_J'])/statistics.mean(baseline)
            summaries.append(row)
        for seed in SEEDS:
            base=next(r for r in subset if r['method']=='adaptive' and r['seed']==seed and r['adaptive_iterations']==30)
            for budget in BUDGETS:
                r=next(r for r in subset if r['method']=='adaptive' and r['seed']==seed and r['adaptive_iterations']==budget)
                paired.append({'preference':pref,'seed':seed,'iterations':budget,
                               'J_30':base['Objective_score'],'J_budget':r['Objective_score'],
                               'J_reduction_vs_30_percent':100*(base['Objective_score']-r['Objective_score'])/base['Objective_score'],
                               'runtime_30':base['Runtime_seconds'],'runtime_budget':r['Runtime_seconds'],
                               'same_seed_not_independent_demand':True})
        original=csv_rows(ACTIVE/'runs/g_175107_470230'/dict(zip(PREFS,['e','d','f','l']))[pref]/'fresh_results.csv')
        for r in subset:
            if r['method']=='adaptive' and r['adaptive_iterations']!=30:
                continue
            label={'conventional':'Conventional','same_pickup':'Same-pickup consolidation','standard':'Standard reversal'}.get(r['method'],f"Adaptive seed {r['seed']}")
            old=next(row for row in original if row['Method']==label)
            reproduction.append({'preference':pref,'method':label,
                **{k+'_difference':r[k]-float(old[k]) for k in METRICS},
                'runtime_comparable_to_original':False,
                'reason':'Fresh corrected source and Python/pandas environment; historical timing not pooled'})
    save_csv('budget_summary.csv',summaries)
    save_csv('paired_seed_comparisons.csv',paired)
    save_csv('historical_30_controls.csv',reproduction)
    selections=[];assignments=[]
    for pref in PREFS:
        candidates=[r for r in records if r['preference']==pref]
        best=min(candidates,key=lambda r:r['Objective_score'])
        tied=[r['run_id'] for r in candidates if abs(r['Objective_score']-best['Objective_score'])<=1e-9]
        selections.append({'preference':pref,'selected_run':best['run_id'],'method':best['method'],
                           'seed':best['seed'],'adaptive_iterations':best['adaptive_iterations'] if best['method']=='adaptive' else None,
                           **{k:best[k] for k in METRICS},'tied_run_ids':' / '.join(tied),
                           'selection_scope':'Lowest J among all 15 fresh trials for this preference; not an optimal budget or global optimum'})
        journeys=json.loads((EXP/'executions'/best['run_id']/'journeys.json').read_text())
        seen=[]
        for jid,j in journeys.items():
            for g in j['Job_IDs']:
                seen.append(g)
                assignments.append({'preference':pref,'run_id':best['run_id'],'Job_ID':g,
                                    'Vehicle_ID':j['Vehicle_ID'],'Journey_ID':jid,
                                    'Dispatch_minutes':j['Dispatch_minutes'],'x_gv':1})
        assert len(seen)==len(set(seen))==51
    save_csv('best_evaluated_trials.csv',selections)
    save_csv('selected_job_assignments.csv',assignments)
    # Preserve the actual environment spec independently of the active package's
    # historical recommended requirements, which were not silently installed.
    deps=protocol['environment']['dependencies']
    spec_lines=[f"# Experiment interpreter: {protocol['environment']['python'].splitlines()[0]}"]
    for package in ['pandas','numpy','matplotlib','ipykernel','nbformat','nbclient']:
        match=next((name for name in deps if name.lower()==package),None)
        if match:spec_lines.append(f'{package}=={deps[match]}')
    (DATA/'requirements_experiment.txt').write_text('\n'.join(spec_lines)+'\n',encoding='utf-8')
    maximum=max(abs(r[k+'_difference']) for r in reproduction for k in METRICS)
    evidence={'completed_executions':60,'adaptive_executions':48,'deterministic_controls':12,
              'protocol_sha256':sha(EXP/'protocol_frozen.json'),'all_frozen_source_input_hashes_match':True,
              'all_saved_output_hashes_match':True,'all_scores_reconstruct':True,'all_runs_feasible':True,
              'all_60_saved_plans_revalidated_with_frozen_source':True,
              'historical_control_max_absolute_metric_difference':maximum,
              'historical_controls_match_within_1e_minus_8':maximum<1e-8,
              'all_run_records_sha256':{r['run_id']:sha(EXP/'executions'/r['run_id']/'run_record.json') for r in records},
              'environment':protocol['environment'],'hardware':protocol['hardware'],
              'no_independent_demand_replication':True,'equal_effort_comparison':False,
              'best_mean_budgets_in_tested_set':{pref:[r['adaptive_iterations'] for r in summaries
                  if r['preference']==pref and abs(r['mean_J']-min(s['mean_J'] for s in summaries if s['preference']==pref))<=1e-9] for pref in PREFS}}
    (OUT/'evidence.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    # Plotting is separate so it cannot change the recorded solver environment.
    print(json.dumps({k:v for k,v in evidence.items() if k not in {'environment','hardware','all_run_records_sha256'}},indent=2))
