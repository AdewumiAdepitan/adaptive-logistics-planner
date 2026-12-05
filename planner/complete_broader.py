"""Complete direct-dispatch upgrade controls in the broader benchmark study."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import argparse,hashlib,json,os,shutil,subprocess,sys
import pandas as pd
import reproduce_paper as rp
H=rp.STUDY/'broader_completion'
def prepare(old):
    old=Path(old).resolve();H.mkdir(exist_ok=True)
    if (H/'protocol.json').exists():return
    protocol=rp.validate_source();cal=rp.load(old/'calibration.json');requests=[]
    for case in ['50_2','50_3','100_3','300_2']:
        for resource in ['vehicle_A','vehicle_B']:
            out=H/'inputs'/case/resource;out.mkdir(parents=True)
            for path in (old/'inputs'/case).glob('*.csv'):shutil.copy2(path,out/path.name)
            for name in ['factories.csv','vehicles.csv','initial_vehicle_states.csv']:
                shutil.copy2(old/'resource_inputs'/case/resource/name,out/name)
            for pref in ['equal','lateness']:
                for method in ['conventional','same_pickup']:
                    requests.append({'trial_id':f'{case}_{resource}_{pref}_{method}','case':case,'profile':resource,
                        'preference':pref,'method':method,'seed':0,'scales':cal[case.split('_')[0]]['scales']})
    (H/'requests.json').write_text(json.dumps(requests,indent=2),encoding='utf-8')
    frozen={str(p.relative_to(H)):rp.sha(p) for p in (H/'inputs').rglob('*') if p.is_file()}
    metadata={'frozen_utc':datetime.now(timezone.utc).isoformat(),'trials':32,'why':'Complete all six method families in every broader vehicle-resource arm; preserve previously completed matching search trials.',
        'post_analysis_extension':True,'old_protocol_sha256':rp.sha(old/'protocol.json'),'main_protocol_sha256':rp.sha(rp.STUDY/'protocol.json'),
        'frozen_inputs':frozen,'requests_sha256':rp.sha(H/'requests.json'),'old_experiment_directory':str(old),
        'comparison':'Three paired seeds in the common six-method portfolio; the fourth/fifth LNS seeds remain additional variability evidence.',
        'search_implementation':'Same 0.2 bounded numerical adapter as the unified main study; direct controls use unchanged reference rules.'}
    (H/'protocol.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
def worker(tid):
    protocol=rp.load(H/'protocol.json');assert rp.sha(H/'requests.json')==protocol['requests_sha256']
    r=next(r for r in rp.load(H/'requests.json') if r['trial_id']==tid)
    planner=rp.engine();cfg={'scenario_name':'Broader direct control '+tid,'data_directory':str(H/'inputs'/r['case']/r['profile']),
        'method':r['method'],'objective_preference':r['preference'],'search_variant':'matched_v2','normalization_scales':r['scales']}
    run=planner.run_plan(cfg,output=H/'results'/tid,progress=lambda _:None)
    (run['folder']/'complete.json').write_text(json.dumps({'request':r,'summary':run['fresh'].iloc[0].to_dict()},indent=2),encoding='utf-8')
def run(old):
    prepare(old);requests=rp.load(H/'requests.json');(H/'results').mkdir(exist_ok=True)
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONUTF8':'1'}
    def execute(r):
        path=H/'results'/r['trial_id']
        if (path/'complete.json').exists():return
        with (H/'results'/(r['trial_id']+'.log')).open('w',encoding='utf-8') as log:
            p=subprocess.run([sys.executable,__file__,'--worker',r['trial_id']],stdout=log,stderr=subprocess.STDOUT,env=env,timeout=1200)
        if p.returncode:raise RuntimeError('Failed '+r['trial_id'])
    with ThreadPoolExecutor(max_workers=4) as pool:
        for n,future in enumerate(as_completed([pool.submit(execute,r) for r in requests]),1):
            future.result()
            if n%8==0:print(f'Broader controls {n}/32',flush=True)
    analyze()
def analyze():
    metadata=rp.load(H/'protocol.json')
    bundled=rp.ROOT.parent/'broader_evidence'
    old=bundled if bundled.exists() else Path(metadata['old_experiment_directory'])
    base=pd.read_csv(old/'analysis/all_runs.csv',dtype={'trial_id':str})
    full=pd.read_csv(old/'capacity_extension/analysis/all_matched_capacity_runs.csv',dtype={'trial_id':str})
    simple=base.loc[base['case'].isin(['50_2','50_3','100_3','300_2']) & base.profile.eq('current') & base.method.isin(['conventional','same_pickup']) & base.lref.eq(240)]
    extra=[]
    for r in rp.load(H/'requests.json'):
        folder=H/'results'/r['trial_id'];record=rp.load(folder/'complete.json');v=record['summary']
        raw=folder/v['Execution_folder']
        orders=pd.read_csv(raw/'order_results.csv',dtype={'Order_ID':str})
        items=pd.read_csv(raw/'item_completions.csv',dtype={'Order_ID':str,'Item_ID':str})
        moves=pd.read_csv(raw/'movements.csv')
        assert items.Item_ID.is_unique and orders.Order_ID.is_unique
        completion=items.groupby('Order_ID').Completion_minutes.max()
        assert (orders.set_index('Order_ID').Completion_minutes-completion).abs().max()<1e-7
        physical=[moves.Distance_km.sum(),orders.Fulfilment_minutes.mean(),orders.Lateness_minutes.mean()]
        for key,value in zip(rp.METRICS[:3],physical):assert abs(v[key]-value)<1e-7
        weights=rp.load(rp.STUDY/'protocol.json')['priorities'][r['preference']]
        assert abs(sum(w*value/s for w,value,s in zip(weights,physical,r['scales']))-v['Objective_score'])<1e-8
        extra.append({**r,'budget':64,'lref':240,**{k:v[k] for k in rp.METRICS},
            'late_orders':v['Late_orders'],'drivers':v['Distinct_drivers'],'driver_shifts':v['Driver_shifts'],
            'runtime_seconds':v['Runtime_seconds'],'source':'broader_completion'})
    allrows=pd.concat([full,simple,pd.DataFrame(extra)],ignore_index=True)
    assert len(allrows)==240 and not allrows.duplicated(['case','profile','preference','method','seed']).any()
    picks=[]
    for key,group in allrows.groupby(['case','profile','preference']):
        assert len(group)==10
        tied=group.loc[group.Objective_score.le(group.Objective_score.min()+1e-9)].copy()
        tied['randomized']=tied.method.isin(['lns_uniform','lns_adaptive'])
        tied['order']=tied.method.map({m:i for i,m in enumerate(['conventional','same_pickup','reversal','relocate_swap','lns_uniform','lns_adaptive'])})
        picks.append(tied.sort_values(['randomized','order','seed']).iloc[0].to_dict())
    picks=pd.DataFrame(picks);effects=[]
    picks['_case_order']=picks['case'].map({c:i for i,c in enumerate(['50_2','50_3','100_3','300_2'])})
    picks['_profile_order']=picks.profile.map({'current':0,'vehicle_A':1,'vehicle_B':2})
    picks=picks.sort_values(['_case_order','preference','_profile_order']).drop(columns=['_case_order','_profile_order'])
    for (case,pref),group in picks.groupby(['case','preference'],sort=False):
        current=group.loc[group.profile.eq('current')].iloc[0]
        row={'case':case,'preference':pref,'current_J':current.Objective_score}
        for profile in ['vehicle_A','vehicle_B']:
            u=group.loc[group.profile.eq(profile)].iloc[0]
            row[profile+'_gain_percent']=100*(current.Objective_score-u.Objective_score)/current.Objective_score
        effects.append(row)
    out=H/'analysis';out.mkdir(exist_ok=True)
    allrows.to_csv(out/'all_240_resource_candidates.csv',index=False);picks.to_csv(out/'selected_plans.csv',index=False)
    pd.DataFrame(effects).to_csv(out/'capacity_effects.csv',index=False)
    primary=base.loc[base.budget.isin([0,64])&base.lref.eq(240)&base.profile.eq('current')&base.cohorts.str.contains('primary')&base.seed.isin([0,11,29,47])]
    assert len(primary)==160
    primary.to_csv(out/'primary_160_candidates.csv',index=False)
    gains=[]
    for (case,pref),group in primary.groupby(['case','preference']):
        for comparator in ['conventional','same_pickup','reversal','relocate_swap','lns_uniform']:
            vals=[]
            for seed in [11,29,47]:
                adaptive=group.loc[group.method.eq('lns_adaptive')&group.seed.eq(seed)].iloc[0]
                control=group.loc[group.method.eq(comparator)&group.seed.eq(seed if comparator=='lns_uniform' else 0)].iloc[0]
                vals.append(100*(control.Objective_score-adaptive.Objective_score)/control.Objective_score)
            gains.append({'case':case,'preference':pref,'comparator':comparator,'gain_percent':sum(vals)/3})
    gains=pd.DataFrame(gains);gains.to_csv(out/'paired_method_effects.csv',index=False)
    gains.groupby(['preference','comparator']).agg(mean_percent=('gain_percent','mean'),positive_cases=('gain_percent',lambda x:int((x>1e-9).sum()))).to_csv(out/'method_overview.csv')
    print(json.dumps({'new_runs':32,'broader_resource_candidates':len(allrows),'primary_candidates':len(primary)}),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path);p.add_argument('--worker');p.add_argument('--analyze',action='store_true');a=p.parse_args()
    if a.worker:worker(a.worker)
    elif a.run:run(a.run)
    elif a.analyze:analyze()
