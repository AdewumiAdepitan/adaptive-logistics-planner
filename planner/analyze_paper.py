"""Rebuild the unified paper tables and expose the selected decision variables."""
from pathlib import Path
import json, shutil
import pandas as pd
import reproduce_paper as rp

PREFS=['equal','distance','fulfilment','lateness']
METHODS=['conventional','same_pickup','standard','relocate_swap','uniform','adaptive']
H=rp.STUDY;A=H/'analysis'
def read(path):return pd.read_csv(path,dtype={'Order_ID':str,'Item_ID':str,'Job_ID':str})
def main():
    rp.verify(H/'results');protocol=rp.load(H/'protocol.json');planner=rp.engine();A.mkdir(exist_ok=True)
    rows=[];cache={}
    for resource in ['current','Site71','Site04']:
        data=planner._api('optional_waiting')[0].load_dataset(H/'inputs'/resource)
        cache[resource]=data
    for r in rp.load(H/'requests.json'):
        folder=H/'results'/r['trial_id'];record=rp.load(folder/'complete.json');s=record['summary']
        raw=folder/s['Execution_folder'];orders=read(raw/'order_results.csv');items=read(raw/'item_completions.csv')
        movements=read(raw/'movements.csv');data=cache[r['resource']]
        assert len(orders)==len(data['orders.csv']) and orders.Order_ID.is_unique
        assert len(items)==len(data['items.csv']) and items.Item_ID.is_unique
        complete=items.groupby('Order_ID').Completion_minutes.max().sort_index()
        reported=orders.set_index('Order_ID').Completion_minutes.sort_index()
        assert list(complete.index)==list(reported.index) and (complete-reported).abs().max()<1e-7
        assert (orders.Fulfilment_minutes-(orders.Completion_minutes-orders.Release_minutes)).abs().max()<1e-7
        assert (orders.Lateness_minutes-(orders.Completion_minutes-orders.Deadline_minutes).clip(lower=0)).abs().max()<1e-7
        values=[movements.Distance_km.sum(),orders.Fulfilment_minutes.mean(),orders.Lateness_minutes.mean()]
        for name,value in zip(rp.METRICS[:3],values):assert abs(value-s[name])<1e-7
        row={**r,**s,'optimization_forecasts':record['optimization_forecasts'],'raw_directory':str(raw.relative_to(H))}
        rows.append(row)
    runs=pd.DataFrame(rows);runs.to_csv(A/'all_120_runs.csv',index=False)
    picked=[]
    for resource in ['current','Site71','Site04']:
        for pref in PREFS:
            group=runs.loc[runs.resource.eq(resource)&runs.preference.eq(pref)].copy()
            tied=group.loc[group.Objective_score.le(group.Objective_score.min()+1e-9)].copy()
            tied['stochastic']=tied.method.isin(['uniform','adaptive'])
            tied['method_order']=tied.method.map({m:i for i,m in enumerate(METHODS)})
            row=tied.sort_values(['stochastic','method_order','seed']).iloc[0]
            picked.append(row.to_dict())
    picked=pd.DataFrame(picked).drop(columns=['stochastic','method_order'])
    picked.to_csv(A/'selected_plans.csv',index=False)
    effects=[];paired=[]
    for pref in PREFS:
        base=picked.loc[picked.resource.eq('current')&picked.preference.eq(pref)].iloc[0]
        for resource in ['Site71','Site04']:
            chosen=picked.loc[picked.resource.eq(resource)&picked.preference.eq(pref)].iloc[0]
            effects.append({'preference':pref,'resource':resource,'current_trial':base.trial_id,'fresh_trial':chosen.trial_id,
                'current_method':base.Method,'fresh_method':chosen.Method,'current_J':base.Objective_score,'fresh_J':chosen.Objective_score,
                'fresh_score_reduction_percent':100*(base.Objective_score-chosen.Objective_score)/base.Objective_score,
                'retained_trial':chosen.trial_id if chosen.Objective_score<base.Objective_score-1e-9 else base.trial_id})
            current=runs.loc[runs.resource.eq('current')&runs.preference.eq(pref)]
            for b in current.itertuples():
                u=runs.loc[runs.resource.eq(resource)&runs.preference.eq(pref)&runs.method.eq(b.method)&runs.seed.eq(b.seed)].iloc[0]
                paired.append({'preference':pref,'resource':resource,'method':b.method,'seed':b.seed,
                    'score_reduction_percent':100*(b.Objective_score-u.Objective_score)/b.Objective_score})
    pd.DataFrame(effects).to_csv(A/'proposal_effects.csv',index=False)
    pd.DataFrame(paired).to_csv(A/'method_matched_effects.csv',index=False)
    export_decisions(picked,cache)
    findings={'runs':len(runs),'all_independent_metric_checks':'PASS','selected_plans':len(picked),
        'selection_by_resource':{resource:dict(zip(picked.loc[picked.resource.eq(resource)].preference,picked.loc[picked.resource.eq(resource)].Method)) for resource in ['current','Site71','Site04']},
        'proposal_effects':effects,'total_optimization_forecasts':int(runs.optimization_forecasts.sum())}
    (A/'findings.json').write_text(json.dumps(findings,indent=2),encoding='utf-8')
    print(json.dumps(findings,indent=2))
def export_decisions(picks,cache):
    indices=[]
    for r in picks.itertuples():
        data=cache[r.resource];api=rp.engine()._api('optional_waiting')[0]
        ns,_=api.make_engine(data,[1/3]*3,[1019.4,146.89933333333332,240])
        jobs=ns['baseline_job_lookup'];items=data['items.csv'].set_index('Item_ID').to_dict('index')
        raw=H/Path(r.raw_directory.replace('\\','/'));out=A/'selected_decisions'/f'{r.resource}_{r.preference}';out.mkdir(parents=True,exist_ok=True)
        journeys=rp.load(raw/'journeys.json');schedule=read(raw/'schedule.csv').set_index(['Journey_ID','Visit_position'])
        assignments=[];actions=[];routes=[];vseq={}
        for jid,j in sorted(journeys.items(),key=lambda x:(x[1]['Dispatch_minutes'],x[0])):
            vehicle=j['Vehicle_ID'];vseq[vehicle]=vseq.get(vehicle,0)+1;stack=[];load=0
            routes.append({'Vehicle_ID':vehicle,'Vehicle_journey_sequence':vseq[vehicle],'Journey_ID':jid,
                'Ordered_pickup_job_blocks':json.dumps(j['Job_IDs']),'Ordered_facilities':' -> '.join(v['Factory_ID'] for v in j['Visits'])})
            for position,v in enumerate(j['Visits']):
                service=schedule.loc[jid,position];clock=float(service.Dock_start_minutes)+30
                for kind,key,duration in [('Unload','Unload_items','Unloading_minutes'),('Load','Load_items','Loading_minutes')]:
                    for item in v[key]:
                        start=clock;clock+=items[item][duration]
                        if kind=='Load':stack.append(item);load+=items[item]['Demand']
                        else:assert stack.pop()==item;load-=items[item]['Demand']
                        assert -1e-8<=load<=15+1e-8
                        actions.append({'Vehicle_ID':vehicle,'Journey_ID':jid,'Visit_number':position+1,'Factory_ID':v['Factory_ID'],
                            'Dock_number':int(service.Dock_number),'Action':kind,'Item_ID':item,'Action_start_minutes':start,
                            'Action_end_minutes':clock,'Load_after_action':load,'Stack_bottom_to_top':json.dumps(stack)})
                assert abs(clock-service.Dock_free_minutes)<1e-7
            assert not stack and abs(load)<1e-8
            for order,job_id in enumerate(j['Job_IDs'],1):
                job=jobs[job_id]
                assignments.append({'Job_ID':job_id,'Order_ID':job['Order_ID'],'Vehicle_ID':vehicle,'x_job_vehicle':1,
                    'Journey_ID':jid,'Vehicle_journey_sequence':vseq[vehicle],'Pickup_block_order':order,
                    'Pickup_factory_ID':job['Pickup_ID'],'Delivery_factory_ID':job['Delivery_ID'],'Items':json.dumps(job['Items'])})
        frame=pd.DataFrame(assignments);assert frame.Job_ID.is_unique and set(frame.Job_ID)==set(jobs)
        frame.to_csv(out/'job_vehicle_assignment.csv',index=False);pd.DataFrame(actions).to_csv(out/'load_after_action.csv',index=False)
        pd.DataFrame(routes).to_csv(out/'ordered_journeys.csv',index=False)
        for name in ['schedule.csv','movements.csv','order_results.csv','item_completions.csv','driver_roster.csv','driver_activity.csv','driver_reuse_links.csv','journeys.json','metrics.json','decision_log.csv']:
            if name=='metrics.json' and not (raw/name).exists():
                summary=rp.load(raw/'summary.json')
                (out/name).write_text(json.dumps({key:summary[key] for key in rp.METRICS},indent=2),encoding='utf-8')
            else:
                shutil.copy2(raw/name,out/name)
        indices.append({'resource':r.resource,'preference':r.preference,'method':r.Method,'trial_id':r.trial_id,
            'objective_score':r.Objective_score,'assignments':len(frame),'handling_actions':len(actions),
            'extra_vehicle_used':'RESOURCE_V_001' in vseq or 'V_upgrade' in vseq,'directory':str(out.relative_to(A))})
    pd.DataFrame(indices).to_csv(A/'selected_decision_index.csv',index=False)
if __name__=='__main__':main()
