"""Paired descriptive analyses, independent arithmetic and occupancy audits."""
from pathlib import Path
from collections import Counter
import hashlib,json,math,sys
import pandas as pd
import numpy as np

H=Path(__file__).resolve().parent
OUT=H/'analysis'
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def save(frame,name):frame.to_csv(OUT/(name+'.csv'),index=False)
def capacity_pool(df):return df.loc[df.method.eq('reversal')|(df.method.eq('lns_adaptive')&df.seed.isin([11,29,47]))]
def standard(df):
    reference=df.method.isin(['conventional','same_pickup'])
    return df.loc[(df.budget.eq(64)|reference)&df.lref.eq(240.)]
def selected_rows(frame,group_columns):
    # Numerical ties follow the same1e-9 tolerance as the search; prefer the
    # simpler deterministic method and then the smaller predeclared seed.
    rank={'reversal':0,'relocate_swap':1,'lns_uniform':2,'lns_adaptive':3}
    selected=[]
    for _,group in frame.groupby(group_columns):
        best=float(group.Objective_score.min());ties=group.loc[group.Objective_score.le(best+1e-9)]
        index=min(ties.index,key=lambda i:(rank[frame.loc[i,'method']],int(frame.loc[i,'seed']),frame.loc[i,'trial_id']))
        selected.append(index)
    return frame.loc[selected].copy()

def dock_diagnostics(folder,resource):
    s=pd.read_csv(folder/'schedule.csv');ports=pd.read_csv(resource/'factories.csv').set_index('factory_id').port_num.to_dict()
    blocked=0;initial_block=0.;max_wait=0.;saturated=0.;max_occupancy=0
    for fid,g in s.groupby('Factory_ID'):
        a=g.Arrival_minutes.to_numpy();b=g.Dock_start_minutes.to_numpy();e=g.Dock_free_minutes.to_numpy();m=int(ports[fid])
        for i,t in enumerate(a):
            active=(b<=t+1e-8)&(e>t+1e-8);active[i]=False
            if int(active.sum())>=m:
                blocked+=1;initial_block+=max(0.,float(e[active].min()-t))
        events=sorted([(float(t),1) for t in b]+[(float(t),-1) for t in e])
        level=0;previous=events[0][0]
        for t,change in events:
            if level==m:saturated+=t-previous
            level+=change;assert level<=m,(fid,level,m)
            max_occupancy=max(max_occupancy,level);previous=t
        assert max_occupancy<=max(ports.values())
    return {'arrival_blocked_visits':blocked,'initial_arrival_block_minutes':initial_block,
            'sum_site_saturation_minutes':saturated,'max_service_wait_minutes':float(s.Waiting_minutes.max()),
            'max_occupied_docks_at_a_site':max_occupancy}

def main():
    OUT.mkdir(exist_ok=True);requests=load(H/'trial_requests.json');protocol=load(H/'protocol.json')
    assert len(requests)==protocol['n_trials']
    rows=[];failures=[];checks=[]
    for r in requests:
        tid=r['trial_id'];folder=H/'runs'/tid;complete=folder/'complete.json'
        if not complete.exists():
            status=H/'logs'/(tid+'.status.json')
            failures.append({**r,'status':load(status)['status'] if status.exists() else 'unfinished'})
            continue
        record=load(complete)
        assert record['protocol_sha256']==load(H/'protocol_lock.json')['protocol_sha256']
        for name,expected in record['files'].items():assert sha(folder/name)==expected,(tid,name)
        row=load(folder/'summary.json');o=pd.read_csv(folder/'order_results.csv');m=pd.read_csv(folder/'movements.csv')
        assert row['runtime_seconds']<protocol['runner']['trial_timeout_seconds'],(tid,'numerical timeout deviation')
        n=int(r['case'].split('_')[0]);assert len(o)==n and row['orders_completed']==n
        distance=float(m.Distance_km.sum());fulfilment=float(o.Fulfilment_minutes.mean());lateness=float(o.Lateness_minutes.mean())
        J=sum(w*v/s for w,v,s in zip(row['weights'],[distance,fulfilment,lateness],row['scales']))
        for name,value in [('Total_distance_km',distance),('Mean_fulfilment_minutes',fulfilment),
                           ('Mean_lateness_minutes',lateness),('Objective_score',J)]:
            assert abs(row[name]-value)<1e-7,(tid,name)
        search=r['method'] not in {'conventional','same_pickup'}
        if search:
            d=pd.read_csv(folder/'decision_log.csv');assert d.Forecast_calls.le(r['budget']).all()
            assert (d.Forecast_calls==d.Construction_calls+d.Search_calls).all()
            consistency=pd.read_csv(folder/'dispatch_consistency.csv');assert consistency.Absolute_error.le(1e-7).all()
            assert len(consistency)==len(d)==row['decisions']
            if r['method']=='lns_uniform':assert d.Adaptive_weight_updates.eq(0).all()
            if r['method'].startswith('lns'):
                op=pd.read_csv(folder/'operator_log.csv') if (folder/'operator_log.csv').stat().st_size>2 else pd.DataFrame()
                assert len(op)==row['operator_trials']
                if r['method']=='lns_uniform':
                    for col in ['Destroy_weights','Repair_weights']:
                        if len(op):assert all(all(v==1. for v in json.loads(text).values()) for text in op[col])
        row.update(dock_diagnostics(folder,H/'resource_inputs'/r['case']/r['profile']))
        row['cohorts']=';'.join(row['cohorts']);row.pop('scales');row.pop('weights');rows.append(row)
        checks.append({'trial_id':tid,'output_hashes_passed':True,'order_count_passed':True,
                       'objective_arithmetic_passed':True,'evaluation_allowance_passed':True,
                       'execution_consistency_passed':True,'original_validators_passed':True})
    df=pd.DataFrame(rows);save(df,'all_runs');save(pd.DataFrame(checks),'independent_audit')
    save(pd.DataFrame(failures,columns=list(requests[0])+['status']),'failures')
    if failures:
        if '--partial' in sys.argv:
            state={'audited_complete_runs':len(checks),'not_complete':len(failures),'all_completed_audits_passed':True}
            dump(OUT/'partial_audit.json',state);print(json.dumps(state));return
        raise RuntimeError(f'{len(failures)} incomplete/failed requests; retain and inspect before complete-case summaries')
    primary=standard(df.loc[df.profile.eq('current')&df.case.isin(protocol['evaluation_cases'])])
    activation=[]
    for (case,pref,seed),g in primary.loc[primary.method.str.startswith('lns')].groupby(['case','preference','seed']):
        assert len(g)==2
        by=g.set_index('method');parts=[]
        for method in ['lns_adaptive','lns_uniform']:
            path=H/'runs'/by.loc[method,'trial_id']/'operator_log.csv'
            parts.append(pd.read_csv(path) if path.stat().st_size>2 else pd.DataFrame())
        count=min(5,len(parts[0]),len(parts[1]))
        if count:
            cols=['Decision_minutes','Iteration','Destroy','Repair','Candidate_score','Accepted','Reward','Evaluations_so_far']
            pd.testing.assert_frame_equal(parts[0][cols].head(count),parts[1][cols].head(count),check_dtype=False,rtol=1e-10,atol=1e-8)
        activation.append({'case':case,'preference':pref,'seed':int(seed),'identical_completed_trials_before_learning':count,
                           'adaptive_weight_updates':int(by.loc['lns_adaptive','weight_updates']),'uniform_weights_all_one':True})
    save(pd.DataFrame(activation),'paired_ablation_activation_audit')
    summary=primary.groupby(['case','preference','method'],as_index=False).agg(n=('Objective_score','size'),
        mean_J=('Objective_score','mean'),median_J=('Objective_score','median'),best_J=('Objective_score','min'),
        worst_J=('Objective_score','max'),mean_distance=('Total_distance_km','mean'),mean_fulfilment=('Mean_fulfilment_minutes','mean'),
        mean_lateness=('Mean_lateness_minutes','mean'),mean_forecasts=('forecast_calls','mean'),mean_seconds=('runtime_seconds','mean'))
    baseline=summary.loc[summary.method.eq('conventional'),['case','preference','mean_J']].rename(columns={'mean_J':'conventional_J'})
    summary=summary.merge(baseline,on=['case','preference']);summary['gain_vs_conventional_pct']=100*(summary.conventional_J-summary.mean_J)/summary.conventional_J
    assert len(summary)==8*2*6 and len(baseline)==8*2
    save(summary,'primary_case_summary')
    pairs=[]
    for pref in protocol['priorities']:
        p=primary.loc[primary.preference.eq(pref)]
        a=p.loc[p.method.eq('lns_adaptive'),['case','seed','Objective_score','forecast_calls','weight_updates']]
        for method in ['lns_uniform','relocate_swap','reversal','same_pickup','conventional']:
            b=p.loc[p.method.eq(method),['case','seed','Objective_score']]
            if method.startswith('lns'):
                match=a.merge(b,on=['case','seed'],suffixes=('_adaptive','_other'))
            else:match=a.merge(b.drop(columns='seed'),on='case',suffixes=('_adaptive','_other'))
            match['adaptive_gain_pct']=100*(match.Objective_score_other-match.Objective_score_adaptive)/match.Objective_score_other
            for c,g in match.groupby('case'):
                pairs.append({'preference':pref,'comparator':method,'case':c,'paired_seeds':len(g),
                    'mean_adaptive_gain_pct':float(g.adaptive_gain_pct.mean()),'min_seed_gain_pct':float(g.adaptive_gain_pct.min()),
                    'max_seed_gain_pct':float(g.adaptive_gain_pct.max()),'adaptive_run_wins':int(g.adaptive_gain_pct.gt(1e-8).sum()),
                    'adaptive_run_ties':int(g.adaptive_gain_pct.abs().le(1e-8).sum())})
    paired=pd.DataFrame(pairs);save(paired,'paired_algorithm_effects')
    aggregate=paired.groupby(['preference','comparator'],as_index=False).agg(cases=('case','size'),
        mean_case_gain_pct=('mean_adaptive_gain_pct','mean'),median_case_gain_pct=('mean_adaptive_gain_pct','median'),
        minimum_case_gain_pct=('mean_adaptive_gain_pct','min'),maximum_case_gain_pct=('mean_adaptive_gain_pct','max'),
        positive_cases=('mean_adaptive_gain_pct',lambda x:int(x.gt(1e-8).sum())))
    save(aggregate,'algorithm_overview')
    cap=capacity_pool(standard(df.loc[df.cohorts.str.contains('capacity')]))
    selected=selected_rows(cap,['case','preference','profile'])
    save(selected,'capacity_selected_plans')
    caprows=[]
    for (case,pref),g in selected.groupby(['case','preference']):
        by=g.set_index('profile');base=by.loc['current'];a=by.loc['vehicle_A'];b=by.loc['vehicle_B']
        caprows.append({'case':case,'preference':pref,'current_J':base.Objective_score,
            'vehicle_A_J':a.Objective_score,'vehicle_B_J':b.Objective_score,
            'vehicle_A_gain_pct':100*(base.Objective_score-a.Objective_score)/base.Objective_score,
            'vehicle_B_gain_pct':100*(base.Objective_score-b.Objective_score)/base.Objective_score,
            'best_entered_site':'A' if a.Objective_score<=b.Objective_score else 'B',
            'recommendation_including_current':('retain_current' if min(a.Objective_score,b.Objective_score)>=base.Objective_score-1e-9
                 else 'vehicle_A' if a.Objective_score<=b.Objective_score+1e-9 else 'vehicle_B'),
            'current_trial':base.trial_id,'vehicle_A_trial':a.trial_id,'vehicle_B_trial':b.trial_id})
    captable=pd.DataFrame(caprows);save(captable,'capacity_effects')
    matched=[]
    for profile in ['vehicle_A','vehicle_B']:
        current=cap.loc[cap.profile.eq('current')];upgrade=cap.loc[cap.profile.eq(profile)]
        p=current.merge(upgrade,on=['case','preference','method','seed'],suffixes=('_current','_upgrade'))
        for _,r in p.iterrows():matched.append({'case':r['case'],'preference':r.preference,'method':r.method,'seed':r.seed,
            'profile':profile,'current_J':r.Objective_score_current,'upgrade_J':r.Objective_score_upgrade,
            'gain_pct':100*(r.Objective_score_current-r.Objective_score_upgrade)/r.Objective_score_current})
    save(pd.DataFrame(matched),'method_matched_capacity_effects')
    stress=df.loc[df.cohorts.str.contains('dock_stress')]
    stressselected=selected_rows(stress,['case','preference','profile'])
    save(stressselected,'dock_stress_selected_plans')
    stressrows=[]
    for (c,pref),g in stressselected.groupby(['case','preference']):
        z=g.set_index('profile');b=z.loc['one_dock']
        for profile in ['one_dock_vehicle_A','one_dock_dock_A']:
            u=z.loc[profile]
            stressrows.append({'case':c,'preference':pref,'profile':profile,'baseline_J':b.Objective_score,'upgrade_J':u.Objective_score,
                'gain_pct':100*(b.Objective_score-u.Objective_score)/b.Objective_score,
                'base_blocked_visits':int(b.arrival_blocked_visits),'upgrade_blocked_visits':int(u.arrival_blocked_visits),
                'base_total_wait':b.total_service_wait_minutes,'upgrade_total_wait':u.total_service_wait_minutes})
    save(pd.DataFrame(stressrows),'dock_stress_effects')
    for dimension,values,cohort in [('budget',[32,64,128],'budget_sensitivity'),('lref',[60.,240.,480.],'scale_sensitivity')]:
        target=df.loc[df.cohorts.str.contains(cohort)];cases=target.case.unique()
        base=capacity_pool(df.loc[df.case.isin(cases)&df.preference.eq('equal')&df.profile.isin(['current','vehicle_A'])])
        base=base.loc[base.lref.eq(240.)] if dimension=='budget' else base.loc[base.budget.eq(64)]
        base=base.loc[base[dimension].isin(values)]
        pick=selected_rows(base,['case','profile',dimension])
        save(pick,cohort+'_selected')
        effects=[]
        for (c,x),g in pick.groupby(['case',dimension]):
            z=g.set_index('profile');b=z.loc['current'];u=z.loc['vehicle_A']
            effects.append({'case':c,dimension:x,'current_J':b.Objective_score,'vehicle_A_J':u.Objective_score,
                'vehicle_A_gain_pct':100*(b.Objective_score-u.Objective_score)/b.Objective_score,
                'current_trial':b.trial_id,'upgrade_trial':u.trial_id,'current_forecasts':int(b.forecast_calls),
                'upgrade_forecasts':int(u.forecast_calls)})
        save(pd.DataFrame(effects),cohort+'_effects')
    control=df.loc[df.cohorts.str.contains('dock_negative_control')]
    base=primary.loc[primary.case.eq('50_2')&((primary.seed.eq(11)&primary.method.str.startswith('lns'))|primary.method.isin(['reversal','relocate_swap']))]
    ctrl=base.merge(control,on=['case','preference','method','seed'],suffixes=('_current','_dock'))
    ctrl['J_difference']=ctrl.Objective_score_dock-ctrl.Objective_score_current
    save(ctrl[['case','preference','method','seed','J_difference','arrival_blocked_visits_current','arrival_blocked_visits_dock']],'dock_negative_control')
    dataset=[]
    for c in protocol['evaluation_cases']:
        o=pd.read_csv(H/'inputs'/c/'orders.csv');i=pd.read_csv(H/'inputs'/c/'items.csv');v=pd.read_csv(H/'inputs'/c/'vehicles.csv')
        dataset.append({'case':c,'orders':len(o),'items':len(i),'vehicles':len(v),'demand_units':float(i.Demand.sum()),
            'endpoint_facilities':len(set(o.pickup_id)|set(o.delivery_id)),
            'release_horizon_minutes':float(o.Release_minutes.max()-o.Release_minutes.min()),
            'total_demand_per_vehicle':float(i.Demand.sum()/len(v))})
    save(pd.DataFrame(dataset),'dataset_summary')
    preserved=[]
    old=H.parent/'Logistics Planner'
    for name,expected in load(H/'source_manifest.json')['files'].items():preserved.append({'file':name,'matches_original_snapshot':sha(old/name)==expected})
    assert all(r['matches_original_snapshot'] for r in preserved);save(pd.DataFrame(preserved),'production_preservation')
    findings={'complete_runs':len(df),'planned_runs':len(requests),'failures':0,'held_out_streams':len(protocol['evaluation_cases']),
        'independent_arithmetic_audits_passed':len(checks),'production_files_unchanged':len(preserved),
        'aggregate_algorithm_effects':aggregate.to_dict('records'),'capacity_effects':captable.to_dict('records'),
        'adaptive_learning_updates_min':int(df.loc[df.method.eq('lns_adaptive')].weight_updates.min()),
        'adaptive_runs_without_learning_updates':int(df.loc[df.method.eq('lns_adaptive')].weight_updates.eq(0).sum()),
        'negative_dock_control_max_abs_J_difference':float(ctrl.J_difference.abs().max()),
        'total_search_forecasts':int(df.forecast_calls.sum()),'max_trial_runtime_seconds':float(df.runtime_seconds.max()),
        'protocol_sha256':load(H/'protocol_lock.json')['protocol_sha256']}
    dump(OUT/'findings.json',findings)
    print(json.dumps({k:findings[k] for k in ['complete_runs','held_out_streams','total_search_forecasts','failures']},indent=2))

if __name__=='__main__':main()
