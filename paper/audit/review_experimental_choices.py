"""Read-only research audit and post-hoc rescoring; no routing is executed."""
from pathlib import Path
import csv
import hashlib
import json
import math
import statistics

REV = Path(__file__).resolve().parents[1]
ROOT = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
OUT = REV / 'audit/phase3'
DATA = REV / 'data/experimental_review'
RUNS = [('Current','g_175107_470230','Before'),('Site71','g_180334_989917','After'),('Site04','g_212102_920882','After')]
PREFS = {'e':'Equal','d':'Distance','f':'Fulfilment','l':'Lateness'}
KEYS = ['Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes']
L_SCALES = [30.,60.,120.,240.,480.,960.]

def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def save_csv(name, rows, folder=DATA):
    with (folder/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)

def flag(value):
    return str(value).lower() == 'true'

if __name__ == '__main__':
    OUT.mkdir(exist_ok=True);DATA.mkdir(exist_ok=True)
    hashes={}; score_errors=[]; refs=[]; comparisons=[]; scale_rows=[]; decisions=[]; sources=[]
    for resource,run_id,stage in RUNS:
        for pref,preference in PREFS.items():
            folder=ROOT/'runs'/run_id/pref
            cfg=json.loads((folder/'effective_settings.json').read_text())
            request=json.loads((folder/'request.json').read_text())
            manifest=json.loads((folder/'manifest.json').read_text())
            assert manifest['completed'] and request['dispatch_policy']=='optional_waiting'
            assert request['search']=={'standard_passes':50,'adaptive_iterations':30}
            weights,scales=cfg['weights'],cfg['normalization_scales']
            assert scales==[1019.4,146.89933333333335,240.]
            paths=[folder/'effective_settings.json',folder/'request.json',folder/'manifest.json',folder/'fresh_results.csv']
            rows=[r for r in read_csv(folder/'fresh_results.csv') if r['Scenario']==stage]
            assert len(rows)==6
            for r in rows:
                calculated=sum(w*float(r[k])/s for w,k,s in zip(weights,KEYS,scales))
                score_errors.append(abs(calculated-float(r['Objective_score'])))
            conventional=next(r for r in rows if r['Method']=='Conventional')
            pickup=next(r for r in rows if r['Method']=='Same-pickup consolidation')
            winner=min(rows,key=lambda r:float(r['Objective_score']))
            for baseline in [conventional,pickup]:
                comparisons.append({'resource':resource,'preference':preference,'selected_method':winner['Method'],
                    'comparator':baseline['Method'],'selected_J':float(winner['Objective_score']),
                    'comparator_J':float(baseline['Objective_score']),
                    'score_reduction_percent':100*(float(baseline['Objective_score'])-float(winner['Objective_score']))/float(baseline['Objective_score']),
                    **{k+'_change_percent':100*(float(winner[k])-float(baseline[k]))/float(baseline[k]) if float(baseline[k]) else None for k in KEYS},
                    'interpretation':'Descriptive best-of-six under this setting; not paired external-company evidence'})
            if resource=='Current':
                assert math.isclose(float(conventional[KEYS[0]]),scales[0],abs_tol=1e-9)
                assert math.isclose(float(conventional[KEYS[1]]),scales[1],abs_tol=1e-9)
                for w,k,s in zip(weights,KEYS,scales):
                    refs.append({'preference':preference,'measure':k,'baseline_value':float(conventional[k]),
                        'reference':s,'weight':w,'effective_coefficient':w/s,
                        'baseline_weighted_contribution':w*float(conventional[k])/s})
            for lateness_scale in L_SCALES:
                trial=[scales[0],scales[1],lateness_scale]
                costs=[sum(w*float(r[k])/s for w,k,s in zip(weights,KEYS,trial)) for r in rows]
                value=min(costs)
                tied=[r for r,c in zip(rows,costs) if abs(c-value)<=1e-9]
                if lateness_scale==240:
                    assert abs(value-float(winner['Objective_score']))<1e-12
                scale_rows.append({'resource':resource,'preference':preference,'lateness_reference_minutes':lateness_scale,
                    'selected_methods':' / '.join(r['Method'] for r in tied),'rescored_J':value,
                    'distance_km':float(tied[0][KEYS[0]]),'mean_fulfilment_minutes':float(tied[0][KEYS[1]]),
                    'mean_lateness_minutes':float(tied[0][KEYS[2]]),'original_240_method':winner['Method'],
                    'candidate_pool':'Six archived plans originally generated for this resource and preference',
                    'new_optimization_runs':0})
            for row in rows:
                if not row['Method'].startswith('Adaptive'):
                    continue
                execution=folder/row['Execution_folder']
                operators=read_csv(execution/'operator_log.csv')
                decision_log=read_csv(execution/'decision_log.csv')
                paths += [execution/'operator_log.csv',execution/'decision_log.csv']
                grouped={}
                for o in operators:
                    grouped.setdefault(float(o['Decision_minutes']),[]).append(o)
                for d in decision_log:
                    time=float(d['Decision_minutes'])
                    eligible=int(d['Eligible_jobs'])
                    ops=sorted(grouped.get(time,[]),key=lambda r:int(r['Iteration']))
                    if eligible==1:
                        assert not ops
                        continue
                    assert [int(o['Iteration']) for o in ops]==list(range(1,31))
                    start=float(d['Standard_forecast_score'])
                    final=float(d['Adaptive_forecast_score'])
                    assert abs(float(ops[-1]['Best_forecast_score'])-final)<1e-9
                    assert all(float(o['Best_forecast_score'])<=start+1e-9 for o in ops)
                    previous=start
                    for o in ops:
                        value=float(o['Best_forecast_score'])
                        assert value<=previous+1e-12
                        assert flag(o['New_best']) == (value<previous-1e-9)
                        previous=value
                    improvements=[int(o['Iteration']) for o in ops if flag(o['New_best'])]
                    record={'resource':resource,'preference':preference,'seed':int(float(row['Seed'])),
                        'decision_minutes':time,'eligible_jobs':eligible,'standard_initialization_J':start,
                        'best_at_10':float(ops[9]['Best_forecast_score']),
                        'best_at_20':float(ops[19]['Best_forecast_score']),
                        'best_at_30':final,'last_improving_iteration':max(improvements,default=0),
                        'improved_after_20':any(i>20 for i in improvements),
                        'improved_at_30':30 in improvements,'new_best_count':len(improvements),
                        'interpretation':'Prefixes on the recorded 30-iteration trajectory, not independently rerun 10/20-iteration policies'}
                    decisions.append(record)
            for p in paths:
                hashes[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
            sources.append({'resource':resource,'preference':preference,'run':run_id,
                            'generation_package_version':manifest['package_version'],
                            'calibration':manifest.get('calibration'),
                            'equal_search_budgets':manifest['equal_search_budgets']})
    save_csv('reference_contributions.csv',refs)
    save_csv('descriptive_benchmark_comparisons.csv',comparisons)
    save_csv('fixed_plan_lateness_rescoring.csv',scale_rows)
    save_csv('iteration_decision_diagnostics.csv',decisions)
    by_resource=[]
    for resource,_,_ in RUNS:
        subset=[d for d in decisions if d['resource']==resource]
        by_resource.append({'resource':resource,'multi_job_decisions':len(subset),
            'decisions_improved_after_20':sum(d['improved_after_20'] for d in subset),
            'decisions_improved_at_30':sum(d['improved_at_30'] for d in subset),
            'no_improvement_over_initialization':sum(d['last_improving_iteration']==0 for d in subset)})
    save_csv('iteration_summary.csv',by_resource)
    # Concise supplementary tables; the full 72 rescorings remain in the CSV.
    abbreviations={'Standard reversal':'SR','Conventional':'C',
                   'Same-pickup consolidation':'SP',**{f'Adaptive seed {s}':f'A{s}' for s in [11,29,47]}}
    lines=[r'\begin{table}[H]',r'\centering\small',
           r'\caption{Lowest rescored current-operation plan among the six saved plans per preference. SR: standard reversal; A11: adaptive seed 11. No search was rerun.}\label{tab:fixed-rescoring}',
           r'\begin{tabular}{@{}lrrrrrr@{}}\toprule',
           r'Preference & 30 & 60 & 120 & 240 & 480 & 960 \\',r'\midrule']
    for preference in PREFS.values():
        cells=[]
        for scale in L_SCALES:
            row=next(r for r in scale_rows if r['resource']=='Current' and r['preference']==preference and r['lateness_reference_minutes']==scale)
            cells.append('/'.join(abbreviations[m] for m in row['selected_methods'].split(' / ')))
        lines.append(preference+' & '+' & '.join(cells)+r' \\')
    lines += [r'\bottomrule\end{tabular}',r'\par\smallskip\footnotesize Column headings are lateness references in minutes.',r'\end{table}']
    (REV/'tables/fixed_plan_scale_review.tex').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    lines=[r'\begin{table}[H]',r'\centering\small',
           r'\caption{Decision counts from recorded 30-iteration adaptive searches.}\label{tab:iteration-review}',
           r'\begin{tabular}{@{}lrrrr@{}}\toprule',
           r'Resources & Decisions & No gain & Gain after 20 & Gain at 30 \\',r'\midrule']
    for row in by_resource:
        name={'Current':'Original fleet','Site71':'Site 71 addition','Site04':'Site 04 addition'}[row['resource']]
        lines.append(name+' & '+' & '.join(str(row[k]) for k in ['multi_job_decisions','no_improvement_over_initialization','decisions_improved_after_20','decisions_improved_at_30'])+r' \\')
    lines += [r'\bottomrule\end{tabular}',r'\par\smallskip\footnotesize No gain means no improvement over that decision\textquotesingle s own standard initialization.',r'\end{table}']
    (REV/'tables/iteration_budget_review.tex').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    summary={'research_executions_checked':72,'new_optimization_runs':0,
             'maximum_reconstructed_score_error':max(score_errors),
             'adaptive_runs_checked':36,'multi_job_decisions':len(decisions),
             'iterations_logged':len(decisions)*30,
             'decisions_improved_after_20':sum(d['improved_after_20'] for d in decisions),
             'decisions_improved_at_30':sum(d['improved_at_30'] for d in decisions),
             'decisions_with_no_improvement_over_initialization':sum(d['last_improving_iteration']==0 for d in decisions),
             'illustrative_lateness_scales':L_SCALES,
             'rescoring_scope':'Six fixed plans per original preference/resource; rankings only, no search sensitivity or elicitation',
             'sources':sources,'input_file_hashes':hashes,
             'analysis_script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             'pinned_evaluator_sha256':hashlib.sha256((ROOT.parent/'original/src/utils/evaluator.py').read_bytes()).hexdigest(),
             'pinned_readme_sha256':hashlib.sha256((ROOT.parent/'original/readme.md').read_bytes()).hexdigest()}
    (OUT/'evidence.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in {'sources','input_file_hashes'}},indent=2))
