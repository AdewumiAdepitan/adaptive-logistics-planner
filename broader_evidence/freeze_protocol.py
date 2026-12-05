"""Freeze inputs, comparisons and run requests before evaluation outcomes exist."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
import csv,hashlib,json,os,platform,sys
import pandas as pd
import numpy as np
import validation_engine as ve

H=ve.HERE
CASES=['50_2','50_3','50_4','100_3','100_4','100_5','300_2','300_5']
CAPACITY=['50_2','50_3','100_3','300_2']
SENSITIVITY=['50_2','100_3']
SEEDS=[11,29,47,71,101]
PREFERENCES={'equal':[1/3]*3,'lateness':[.2,.2,.6]}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,value):p.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')

def scenario(data,case,profile):
    """Entered resource treatments, never optimized infrastructure variables."""
    d={k:v.copy(deep=True) for k,v in data.items()}
    sites=json.loads((H/'candidate_sites.json').read_text())[case.split('_')[0]]
    if profile.startswith('one_dock'):d['factories.csv']['port_num']=1
    if profile in {'vehicle_A','vehicle_B','one_dock_vehicle_A'}:
        site=sites['site_B' if profile=='vehicle_B' else 'site_A']
        vehicle=d['vehicles.csv'].iloc[0].to_dict();vehicle['car_num']='V_upgrade'
        d['vehicles.csv']=pd.concat([d['vehicles.csv'],pd.DataFrame([vehicle])],ignore_index=True)
        state={'Vehicle_ID':'V_upgrade','Initial_factory_ID':site,'Available_minutes':1.}
        d['initial_vehicle_states.csv']=pd.concat([d['initial_vehicle_states.csv'],pd.DataFrame([state])],ignore_index=True)
    if profile in {'dock_A','one_dock_dock_A'}:
        mask=d['factories.csv'].factory_id.eq(sites['site_A'])
        d['factories.csv'].loc[mask,'port_num']+=1
    return d

def main():
    if (H/'protocol.json').exists():raise SystemExit('Protocol already frozen; do not overwrite')
    if list((H/'runs').glob('*/complete.json')):raise SystemExit('Evaluation already started')
    trials={}
    def add(cohort,case,profile,pref,method,seed=0,budget=64,lref=240.):
        item={'case':case,'profile':profile,'preference':pref,'method':method,'seed':seed,
              'budget':budget if method not in {'conventional','same_pickup'} else 0,'lref':float(lref)}
        key=json.dumps(item,sort_keys=True,separators=(',',':'))
        if key not in trials:trials[key]={'trial_id':hashlib.sha256(key.encode()).hexdigest()[:16],**item,'cohorts':[]}
        trials[key]['cohorts'].append(cohort)
    def searches(cohort,c,p,pref,seeds,methods=None,budget=64,lref=240.):
        methods=methods or list(ve.METHODS)
        for m in methods:
            for seed in seeds if m.startswith('lns') else [0]:add(cohort,c,p,pref,m,seed,budget,lref)
    for c in CASES:
        for pref in PREFERENCES:
            searches('primary',c,'current',pref,SEEDS)
            for m in ['conventional','same_pickup']:add('primary',c,'current',pref,m)
    for c in CAPACITY:
        for pref in PREFERENCES:
            for profile in ['current','vehicle_A','vehicle_B']:
                searches('capacity',c,profile,pref,SEEDS[:3],['reversal','lns_adaptive'])
    for c in SENSITIVITY:
        for pref in PREFERENCES:
            for profile in ['one_dock','one_dock_vehicle_A','one_dock_dock_A']:
                searches('dock_stress',c,profile,pref,SEEDS[:3],['reversal','lns_adaptive'])
        for profile in ['current','vehicle_A']:
            for lref in [60.,480.]:
                searches('scale_sensitivity',c,profile,'equal',SEEDS[:3],['reversal','lns_adaptive'],lref=lref)
            for budget in [32,128]:
                searches('budget_sensitivity',c,profile,'equal',SEEDS[:3],['reversal','lns_adaptive'],budget=budget)
    for pref in PREFERENCES:
        searches('dock_negative_control','50_2','dock_A',pref,[11])
    requests=list(trials.values())
    # Outcomes cannot influence this ordering. Interleave large/small jobs by a
    # stable input hash rather than running all replicates of one arm first.
    requests.sort(key=lambda r:r['trial_id'])
    for c in CASES:
        base=ve.api().load_dataset(H/'inputs'/c)
        profiles=sorted({r['profile'] for r in requests if r['case']==c})
        for profile in profiles:
            d=scenario(base,c,profile);folder=H/'resource_inputs'/c/profile;folder.mkdir(parents=True)
            for name in ['factories.csv','vehicles.csv','initial_vehicle_states.csv']:d[name].to_csv(folder/name,index=False)
            dump(folder/'manifest.json',{'case':c,'profile':profile,'base_manifest_sha256':sha(H/'inputs'/c/'manifest.json'),
                 'files':{p.name:sha(p) for p in folder.glob('*.csv')}})
    dump(H/'trial_requests.json',requests)
    with (H/'trial_requests.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(requests[0]));w.writeheader()
        w.writerows({**r,'cohorts':';'.join(r['cohorts'])} for r in requests)
    frozen={}
    for p in H.rglob('*'):
        if not p.is_file():continue
        rel=p.relative_to(H)
        if '__pycache__' in rel.parts or 'pilot' in rel.parts:continue
        if p.suffix in {'.py','.json','.csv','.txt'} and rel.parts[0] not in {'runs','logs'}:
            frozen[rel.as_posix()]=sha(p)
    protocol={'frozen_utc':datetime.now(timezone.utc).isoformat(),'adapter':ve.VERSION,
        'calibration_cases':['50_1','100_1','300_1'],'evaluation_cases':CASES,
        'selection_rule':'First 3/3/2 distinct full-request-record-disjoint streams after training, within 50/100/300 groups; selected from raw metadata before evaluation. Shared network, not independent companies.',
        'priorities':PREFERENCES,'seeds':SEEDS,'capacity_seeds':SEEDS[:3],
        'primary_allowance':64,'lns_iteration_cap':30,'deterministic_pass_cap':50,
        'allowance_definition':'Maximum complete simulator forecasts per decision, including initialization and search; cache hits free. Two execution consistency forecasts excluded and logged. Actual total calls and decisions may differ; this is NOT equal total work or equal wall time.',
        'ablation':'Identical LNS initialization, neighborhoods, rewards, acceptance and RNG API; only operator probabilities adaptive versus permanently uniform. Interim complete feasible plans retained by both.',
        'resources':'Four preselected held-out streams, two50/one100/one300. Independent one-vehicle additions at training-selected A/B; identical capacity15; available minute1. All resource comparisons use the same candidate set: reversal and three adaptive seeds. Stress tests on50_2/100_3 set all docks to1, then compare vehicleA and dockA. DockA in original50_2 is a negative control. Poorer bounded-search outcomes do not imply that more capacity worsens an exact optimum; retain the current option when no improvement is found.',
        'scales':'D/W calibrated once on separate size-matched training conventional run; fixed across held-out resource arms. Lref240 assumed numerical scale; sensitivity60/480. Not a measured penalty or legal rule.',
        'search_sensitivity':'Budgets32/64/128; first three seeds, equal priority, current/vehicleA on50_2/100_3. Internal iteration cap remains30, so this is evaluation-allowance sensitivity, not proof of iteration convergence. Size300 sensitivity deferred because training pilot runtime was276.8sec at128 before copy optimization; scope fixed before held-out evaluation.',
        'estimands':'Paired cases first, seed variability within case. Report adaptive vs uniform and relocation/swap; report both method-matched capacity effects and best-evaluated executable selections using identical candidate sets. No global-optimum claim.',
        'failures':'Each request attempted once. Timeout1200sec, failures and exceptions retained; no replacement with favorable seeds. Explicit versioned amendment required for algorithm corrections.',
        'runner':{'workers':4,'trial_timeout_seconds':1200,'numerical_threads':1,'logical_cpus':os.cpu_count(),
                  'python':sys.version,'pandas':pd.__version__,'numpy':np.__version__,'platform':platform.platform()},
        'n_trials':len(requests),'cohort_memberships':dict(Counter(x for r in requests for x in set(r['cohorts']))),
        'frozen_files':frozen}
    dump(H/'protocol.json',protocol)
    dump(H/'protocol_lock.json',{'protocol_sha256':sha(H/'protocol.json'),'request_sha256':sha(H/'trial_requests.json')})
    print(json.dumps({k:protocol[k] for k in ['frozen_utc','n_trials','cohort_memberships','runner']},indent=2))

if __name__=='__main__':main()
