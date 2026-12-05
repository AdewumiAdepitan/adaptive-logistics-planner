"""Audit the64 additional runs and compare the same eight-candidate portfolio."""
from pathlib import Path
import hashlib,json
import pandas as pd
import analyze_campaign as original_analysis
H=Path(__file__).resolve().parent;E=H/'capacity_extension';A=E/'analysis'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def case_key(c):return tuple(map(int,c.split('_')))
def run_directory(tid):
    old=H/'runs'/tid;new=E/'runs'/tid
    assert old.exists()!=new.exists(),tid
    return old if old.exists() else new
def main():
    A.mkdir(exist_ok=True);p=load(E/'protocol.json');assert sha(E/'protocol.json')==load(E/'protocol_lock.json')['sha256']
    assert sha(E/'trial_requests.json')==p['request_sha256'] and sha(E/'worker.py')==p['worker_sha256']
    for name,expected in p['frozen_original_files'].items():assert sha(H/name)==expected,name
    rows=[];audits=[];requests=load(E/'trial_requests.json')
    for r in requests:
        folder=E/'runs'/r['trial_id'];completed=load(folder/'complete.json')
        assert completed['extension_protocol_sha256']==sha(E/'protocol.json')
        for name,expected in completed['files'].items():assert sha(folder/name)==expected,(r['trial_id'],name)
        s=load(folder/'summary.json');o=pd.read_csv(folder/'order_results.csv');moves=pd.read_csv(folder/'movements.csv')
        d=pd.read_csv(folder/'decision_log.csv');consistency=pd.read_csv(folder/'dispatch_consistency.csv')
        assert len(o)==int(r['case'].split('_')[0])==s['orders_completed']
        physical=[float(moves.Distance_km.sum()),float(o.Fulfilment_minutes.mean()),float(o.Lateness_minutes.mean())]
        J=sum(w*v/scale for w,v,scale in zip(s['weights'],physical,s['scales']))
        for key,value in zip(['Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes','Objective_score'],physical+[J]):assert abs(s[key]-value)<1e-7
        assert d.Forecast_calls.le(64).all() and (d.Forecast_calls==d.Construction_calls+d.Search_calls).all()
        assert len(d)==len(consistency)==s['decisions'] and consistency.Absolute_error.le(1e-7).all()
        assert s['runtime_seconds']<1200 and s['all_original_validators_passed']
        if r['method']=='lns_uniform':
            assert d.Adaptive_weight_updates.eq(0).all()
            opfile=folder/'operator_log.csv'
            op=pd.read_csv(opfile) if opfile.stat().st_size>2 else pd.DataFrame()
            assert len(op)==s['operator_trials']
            for col in ['Destroy_weights','Repair_weights']:
                if len(op):assert all(all(v==1. for v in json.loads(t).values()) for t in op[col])
        s.update(original_analysis.dock_diagnostics(folder,H/'resource_inputs'/r['case']/r['profile']))
        s['cohorts']=';'.join(s['cohorts']);s.pop('scales');s.pop('weights');rows.append(s)
        audits.append({'trial_id':r['trial_id'],'hashes_objective_service_allowance_consistency_passed':True})
    assert len(rows)==64
    new=pd.DataFrame(rows);new.to_csv(A/'additional_runs.csv',index=False);pd.DataFrame(audits).to_csv(A/'independent_audit.csv',index=False)
    old=pd.read_csv(H/'analysis/all_runs.csv',dtype={'trial_id':str});assert len(old)==408
    allruns=pd.concat([old,new],ignore_index=True);assert allruns.trial_id.is_unique and len(allruns)==472
    cases=['50_2','50_3','100_3','300_2']
    pool=allruns.loc[allruns.case.isin(cases)&allruns.profile.isin(['current','vehicle_A','vehicle_B'])&allruns.budget.eq(64)&allruns.lref.eq(240.)]
    pool=pool.loc[pool.method.isin(['reversal','relocate_swap'])|(pool.method.isin(['lns_uniform','lns_adaptive'])&pool.seed.isin([11,29,47]))]
    assert len(pool)==192 and pool.groupby(['case','preference','profile']).size().eq(8).all()
    assert not pool.duplicated(['case','preference','profile','method','seed']).any()
    pool.to_csv(A/'all_matched_capacity_runs.csv',index=False)
    picked=original_analysis.selected_rows(pool,['case','preference','profile'])
    picked['result_directory']=[run_directory(t).relative_to(H).as_posix() for t in picked.trial_id]
    picked.to_csv(A/'capacity_selected_plans.csv',index=False)
    effects=[]
    for (case,pref),g in picked.groupby(['case','preference']):
        z=g.set_index('profile');b=z.loc['current'];a=z.loc['vehicle_A'];v=z.loc['vehicle_B']
        effects.append({'case':case,'preference':pref,'current_J':b.Objective_score,'vehicle_A_J':a.Objective_score,
            'vehicle_B_J':v.Objective_score,'vehicle_A_gain_pct':100*(b.Objective_score-a.Objective_score)/b.Objective_score,
            'vehicle_B_gain_pct':100*(b.Objective_score-v.Objective_score)/b.Objective_score,
            'current_method':b.method,'vehicle_A_method':a.method,'vehicle_B_method':v.method,
            'recommendation_including_current':('retain_current' if min(a.Objective_score,v.Objective_score)>=b.Objective_score-1e-9
                else 'vehicle_A' if a.Objective_score<=v.Objective_score+1e-9 else 'vehicle_B'),
            'current_trial':b.trial_id,'vehicle_A_trial':a.trial_id,'vehicle_B_trial':v.trial_id})
    effects.sort(key=lambda r:(case_key(r['case']),r['preference']));effects=pd.DataFrame(effects)
    effects.to_csv(A/'capacity_effects.csv',index=False)
    previous=pd.read_csv(H/'analysis/capacity_effects.csv');comparison=effects.merge(previous,on=['case','preference'],suffixes=('_full','_initial'))
    for profile in ['current','vehicle_A','vehicle_B']:
        assert comparison[profile+'_J_full'].le(comparison[profile+'_J_initial']+1e-9).all()
    comparison.to_csv(A/'comparison_with_initial_candidate_set.csv',index=False)
    matched=[]
    for profile in ['vehicle_A','vehicle_B']:
        b=pool.loc[pool.profile.eq('current')];u=pool.loc[pool.profile.eq(profile)]
        pairs=b.merge(u,on=['case','preference','method','seed'],suffixes=('_current','_upgrade'))
        for r in pairs.itertuples():matched.append({'case':r.case,'preference':r.preference,'method':r.method,'seed':r.seed,
            'profile':profile,'current_J':r.Objective_score_current,'upgrade_J':r.Objective_score_upgrade,
            'gain_pct':100*(r.Objective_score_current-r.Objective_score_upgrade)/r.Objective_score_current})
    assert len(matched)==128;pd.DataFrame(matched).to_csv(A/'method_matched_capacity_effects.csv',index=False)
    gain=list(effects.vehicle_A_gain_pct)+list(effects.vehicle_B_gain_pct)
    finding={'new_runs':64,'all_unique_runs':472,'matched_capacity_candidate_runs':192,'all_new_runs_audited':True,
        'positive_vehicle_comparisons':sum(v>1e-8 for v in gain),'vehicle_comparisons':16,
        'gain_range_pct':[min(gain),max(gain)],'selected_method_counts':picked.method.value_counts().to_dict(),
        'original_candidate_set_results_preserved':True,'new_pool_superset_check_passed':True,
        'total_counted_forecasts':int(allruns.forecast_calls.sum()),'extension_protocol_sha256':sha(E/'protocol.json'),
        'outcome_interpretation':'Additional moves/control are established comparators, not new algorithms. This is a post-initial-analysis matched-resource extension, not independent confirmation or a claim of globally optimal investment.'}
    dump(A/'findings.json',finding);print(json.dumps(finding,indent=2))
if __name__=='__main__':main()
