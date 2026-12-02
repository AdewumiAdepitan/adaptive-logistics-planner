"""Export original result provenance and check manuscript evidence; no optimization.

Default mode runs from the course checkout and exports original records.
--check-only works from an extracted article project using only the standard library.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter

REV = Path(__file__).resolve().parents[1]
PLANNER = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
OUT = REV / 'audit/phase5'
DATA = REV / 'data/original_experiments'
GROUPS = [('Current', 'g_175107_470230', 'Before'),
          ('Site71', 'g_180334_989917', 'After'),
          ('Site04', 'g_212102_920882', 'After')]
PREFS = {'e': 'Equal', 'd': 'Distance', 'f': 'Fulfilment', 'l': 'Lateness'}
KEYS = ['Total_distance_km', 'Mean_fulfilment_minutes', 'Mean_lateness_minutes']

def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def write(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def require(ok, message):
    if not ok:
        raise ValueError(message)

def near(a, b, message, tolerance=1e-8):
    require(math.isclose(float(a), float(b), rel_tol=0, abs_tol=tolerance), message)

def export_original():
    DATA.mkdir(parents=True, exist_ok=True)
    rows, settings, hashes = [], [], []
    for resource, run, stage in GROUPS:
        for pref, name in PREFS.items():
            folder = PLANNER / 'runs' / run / pref
            cfg = json.loads((folder/'effective_settings.json').read_text())
            req = json.loads((folder/'request.json').read_text())
            selected = [r for r in read(folder/'fresh_results.csv') if r['Scenario'] == stage]
            require(len(selected) == 6, 'Expected six original executions')
            for r in selected:
                rows.append({'resource':resource, 'preference':name, 'source_run':run,
                             'source_preference':pref, **r})
            settings.append({'resource':resource, 'preference':name,
                'wD':cfg['weights'][0], 'wW':cfg['weights'][1], 'wL':cfg['weights'][2],
                'Dref':cfg['normalization_scales'][0], 'Wref':cfg['normalization_scales'][1],
                'Lref':cfg['normalization_scales'][2], 'dispatch_policy':req['dispatch_policy'],
                'standard_passes':req['search']['standard_passes'],
                'adaptive_iterations':req['search']['adaptive_iterations'],
                'extra_docks':json.dumps(req.get('extra_docks', {}), sort_keys=True),
                'extra_vehicles':json.dumps(req.get('extra_vehicles', {}), sort_keys=True),
                'new_vehicle_available_minutes':req['new_vehicle_available_minutes']})
            for name in ['fresh_results.csv','request.json','effective_settings.json','manifest.json']:
                path = folder/name
                hashes.append({'source_path':path.relative_to(PLANNER).as_posix(),
                               'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    write(DATA/'all_72_runs.csv', rows)
    write(DATA/'settings_by_case.csv', settings)
    write(DATA/'source_records_sha256.csv', hashes)

def verify():
    original = read(DATA/'all_72_runs.csv')
    settings = {(r['resource'],r['preference']):r for r in read(DATA/'settings_by_case.csv')}
    require(len(original)==72 and len(settings)==12, 'Original matrix size')
    score_errors=[]
    for r in original:
        c=settings[(r['resource'],r['preference'])]
        score=sum(float(c[w])*float(r[k])/float(c[s]) for w,k,s in zip(
            ['wD','wW','wL'],KEYS,['Dref','Wref','Lref']))
        near(score,r['Objective_score'],'Original score mismatch')
        score_errors.append(abs(score-float(r['Objective_score'])))
        require(c['dispatch_policy']=='optional_waiting' and c['adaptive_iterations']=='30'
                and c['standard_passes']=='50', 'Original search settings')
        require([float(c[s]) for s in ['Dref','Wref','Lref']]==[1019.4,146.89933333333335,240.],
                'Original reference values')
    # Match all 72 rounded manuscript rows to full-precision original outputs.
    tex=(REV/'sections/07_results_and_tradeoffs.tex').read_text(encoding='utf-8')
    supplement=(REV/'supplement/S3_execution_records.tex').read_text(encoding='utf-8')
    offsets={'Current':tex.index('label{tab:current-results}'),
             'Site71':tex.index('label{tab:site71-fresh}'),
             'Site04':tex.index('label{tab:site04-fresh}')}
    methods={'Conventional':'Conventional','Same-pickup consolidation':'Same-pickup',
             'Standard reversal':'Standard reversal'}
    checked_rows=0
    for resource,_,_ in GROUPS:
        block=tex[offsets[resource]:].split('\\end{table}',1)[0]
        lines=[s.strip() for s in block.splitlines() if re.match(r'^(Conventional|Same-pickup|Standard reversal|Adaptive)',s.strip())]
        require(len(lines)==24, f'{resource}: expected 24 main rows')
        expected=[r for r in original if r['resource']==resource]
        for line,r in zip(lines,expected):
            cells=[s.strip().replace('\\\\','').strip() for s in line.split('&')]
            method=methods.get(r['Method']) or f"Adaptive ({int(float(r['Seed']))})"
            require(cells[0]==method,'Method/order mismatch')
            fields=[KEYS[0],KEYS[1],KEYS[2],'Late_orders','Objective_score','Distinct_drivers','Driver_shifts','Runtime_seconds']
            digits=[1,2,3,0,6,0,0,2]
            require(len(cells)==9,'Main results column count')
            for cell,key,d in zip(cells[1:],fields,digits):
                near(cell,round(float(r[key]),d),f'{resource}/{method}/{key}',1e-9)
            # Supplement omits shift counts; require its matching complete result line too.
            subcells=[cells[i] for i in [0,1,2,3,4,5,6,8]]
            pattern=r'\s*&\s*'.join(re.escape(c) for c in subcells)+r'\s*\\\\'
            require(re.search(pattern,supplement) is not None,'Supplement original row mismatch')
            checked_rows+=1
    # Reconstruct actual selected assignments/handling order from the supplied CSVs.
    selected=REV/'data/selected_decisions'
    plans=read(selected/'plan_index.csv'); assignments=read(selected/'job_assignments.csv')
    actions=read(selected/'handling_actions.csv'); jobs=read(selected/'job_key.csv')
    require(len(plans)==12 and len(assignments)==612 and len(actions)==2280,'Selected record sizes')
    for plan in plans:
        pid=plan['Plan_ID']; aa=[r for r in assignments if r['Plan_ID']==pid]
        require(Counter(r['Job_ID'] for r in aa)==Counter(r['Job_ID'] for r in jobs),'Each job exactly once')
        owner={r['Job_ID']:r['Vehicle_ID'] for r in aa}
        acts=[r for r in actions if r['Plan_ID']==pid]
        require(len(acts)==190,'Expected 95 loads and 95 unloads')
        for vehicle in {r['Vehicle_ID'] for r in aa}:
            stack=[]
            for a in sorted([r for r in acts if r['Vehicle_ID']==vehicle],key=lambda r:int(r['e'])):
                require(owner[a['Job_ID']]==vehicle,'Assignment/action binding')
                require(-1e-8<=float(a['z_ve'])<=15+1e-8,'Recorded load capacity')
                if a['Action']=='load': stack.append(a['Item_ID'])
                else:
                    require(bool(stack) and stack.pop()==a['Item_ID'],'LIFO access')
            require(not stack,'All vehicle loads delivered')
        loads=Counter(r['Item_ID'] for r in acts if r['Action']=='load')
        unloads=Counter(r['Item_ID'] for r in acts if r['Action']=='unload')
        require(loads==unloads and len(loads)==95 and set(loads.values())=={1},'Complete unique item service')
        raw=selected/'raw'/pid
        orders=read(raw/'order_results.csv')
        require(len(orders)==50,'Selected order count')
        near(sum(float(r['Fulfilment_minutes']) for r in orders)/50,plan['Mean_fulfilment_minutes'],'Selected fulfilment')
        near(sum(float(r['Lateness_minutes']) for r in orders)/50,plan['Mean_lateness_minutes'],'Selected lateness')
    fresh=read(REV/'data/budget_experiment/all_fresh_runs.csv')
    require(len(fresh)==60 and all(r['Feasible']=='True' for r in fresh),'Budget experiment records')
    weights={'equal':[1/3]*3,'distance':[.6,.2,.2],'fulfilment':[.2,.6,.2],'lateness':[.2,.2,.6]}
    for r in fresh:
        score=sum(w*float(r[k])/s for w,k,s in zip(weights[r['preference']],KEYS,[1019.4,146.89933333333335,240]))
        near(score,r['Objective_score'],'Fresh score mismatch')
    for r in read(REV/'data/budget_experiment/best_evaluated_trials.csv'):
        pool=[x for x in fresh if x['preference']==r['preference']]
        near(r['Objective_score'],min(float(x['Objective_score']) for x in pool),'Fresh actual selection')
    budget_table=(REV/'tables/budget_main_summary.tex').read_text()
    for preference in ['equal','distance','fulfilment','lateness']:
        line=next(x for x in budget_table.splitlines() if x.startswith(preference.capitalize()+' &'))
        cells=line.split('&')[1:]
        for budget,cell in zip([10,30,60,120],cells):
            values=[float(r['Objective_score']) for r in fresh if r['preference']==preference
                    and r['method']=='adaptive' and int(r['adaptive_iterations'])==budget]
            require(len(values)==3,'Budget three-seed mean')
            shown=re.search(r'0\.\d+',cell).group()
            near(shown,round(sum(values)/3,6),'Budget summary table',1e-9)
    fresh_assignments=read(REV/'data/budget_experiment/selected_job_assignments.csv')
    require(len(fresh_assignments)==204,'Four complete fresh selected assignment sets')
    for r in read(REV/'data/budget_experiment/best_evaluated_trials.csv'):
        rows=[a for a in fresh_assignments if a['preference']==r['preference']]
        require(len(rows)==51 and all(a['run_id']==r['selected_run'] and a['x_gv']=='1' for a in rows),
                'Fresh assignments refer to selected actual run')
        require(Counter(a['Job_ID'] for a in rows)==Counter(j['Job_ID'] for j in jobs),
                'Fresh selection assigns each fixed job exactly once')
    recovery=json.loads((REV/'audit/phase5/source_recovery.json').read_text())
    for name,digest in recovery['recovered_sha256'].items():
        path=REV/'audit/phase5/original_generation_source'/name.replace('\\','/')
        require(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'Recovered generation source integrity')
    trace=read(REV/'audit/phase2/equation_traceability.csv')
    labels=set()
    for f in ['sections/04_mathematical_formulation.tex','supplement/S1_expanded_formulation.tex']:
        labels.update(re.findall(r'\\label\{(eq:[^}]+)\}',(REV/f).read_text(encoding='utf-8')))
    require(labels=={r['label'] for r in trace},'Equation traceability coverage')
    def expand(path):
        text=path.read_text(encoding='utf-8')
        return re.sub(r'\\input\{([^}]+)\}',lambda m:expand(REV/(m[1]+'.tex')),text)
    main_text=expand(REV/'main.tex')
    main_objects=set(re.findall(r'\\label\{((?:tab|fig):[^}]+)\}',main_text))
    index=read(REV/'data/evidence_index.csv')
    require(main_objects=={r['label'] for r in index},'Every main table/figure has evidence index entry')
    for row in index:
        for path in row['evidence'].split('; '):
            require((REV/path).is_file(),'Missing indexed evidence file: '+path)
    result={'original_executions':72,'main_result_rows_matched':checked_rows,
            'supplement_result_rows_matched':checked_rows,'original_score_max_error':max(score_errors),
            'selected_original_plans':12,'nonzero_assignments':612,'handling_actions':2280,
            'budget_runs':60,'actual_budget_selections_checked':4,'formulation_labels_mapped':len(labels),
            'budget_mean_table_cells_checked':16,'fresh_selected_assignments':204,
            'recovered_generation_source_files_verified':len(recovery['recovered_sha256']),
            'main_tables_and_figures_indexed':len(index),
            'new_optimization_runs':0,'status':'PASS',
            'scope':'Record, score, table and selected assignment/stack reconciliation; not a full schedule-validator rerun or optimality proof.'}
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--check-only',action='store_true'); args=p.parse_args()
    if not args.check_only: export_original()
    result=verify()
    if not args.check_only:
        OUT.mkdir(exist_ok=True); (OUT/'evidence_checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
