"""Expose actual decision combinations for each selected resource plan."""
from pathlib import Path
import json,shutil
import pandas as pd
import validation_engine as ve
H=ve.HERE;A=H/'analysis';OUT=A/'selected_decisions'
def run_directory(trial_id):
    original=H/'runs'/trial_id
    return original if original.exists() else H/'capacity_extension/runs'/trial_id
def main():
    OUT.mkdir(exist_ok=True)
    picks=pd.read_csv(A/'capacity_selected_plans.csv',dtype={'trial_id':str});cache={};summaries=[]
    cal=json.loads((H/'calibration.json').read_text())
    for case in picks.case.unique():
        routing=ve.api();data=routing.load_dataset(H/'inputs'/case)
        ns,e=routing.make_engine(data,[1/3]*3,cal[case.split('_')[0]]['scales'])
        cache[case]=(ns['baseline_job_lookup'],data)
    for r in picks.itertuples():
        folder=run_directory(r.trial_id);target=OUT/f'{r.case}_{r.preference}_{r.profile}';target.mkdir(exist_ok=True)
        journeys=json.loads((folder/'journeys.json').read_text());jobs,data=cache[r.case]
        per_vehicle={};rows=[];routes=[];actions=[]
        items=data['items.csv'].set_index('Item_ID').to_dict('index')
        schedule=pd.read_csv(folder/'schedule.csv').set_index(['Journey_ID','Visit_position'])
        for jid,j in sorted(journeys.items(),key=lambda pair:(pair[1]['Dispatch_minutes'],pair[0])):
            v=j['Vehicle_ID'];per_vehicle[v]=per_vehicle.get(v,0)+1
            visits=j['Visits'];route=[x['Factory_ID'] for x in visits]
            routes.append({'Journey_ID':jid,'Vehicle_ID':v,'Vehicle_journey_sequence':per_vehicle[v],
                'Dispatch_minutes':j['Dispatch_minutes'],'Ordered_facility_IDs':' -> '.join(route),
                'Ordered_pickup_job_blocks':json.dumps(j['Job_IDs'])})
            stack=[];load=0.;action_number=0
            for visit_number,visit in enumerate(visits):
                service=schedule.loc[(jid,visit_number)];clock=float(service.Dock_start_minutes)+30.
                for kind,key,duration in [('Unload','Unload_items','Unloading_minutes'),('Load','Load_items','Loading_minutes')]:
                    for item_id in visit[key]:
                        action_number+=1;start=clock;clock+=float(items[item_id][duration])
                        if kind=='Unload':
                            assert stack.pop()==item_id;load-=float(items[item_id]['Demand'])
                        else:stack.append(item_id);load+=float(items[item_id]['Demand'])
                        assert -1e-8<=load<=15.+1e-8
                        actions.append({'Vehicle_ID':v,'Journey_ID':jid,'Visit_number':visit_number+1,'Action_number':action_number,
                            'Factory_ID':visit['Factory_ID'],'Dock_number':int(service.Dock_number),'Action':kind,'Item_ID':item_id,
                            'Action_start_minutes':start,'Action_end_minutes':clock,'Load_after_action':load,
                            'Stack_bottom_to_top':json.dumps(stack)})
                assert abs(clock-float(service.Dock_free_minutes))<1e-7
            assert not stack and abs(load)<1e-8
            for position,job_id in enumerate(j['Job_IDs'],1):
                job=jobs[job_id];ids=set(job['Items'])
                pickup=[i for i,x in enumerate(visits,1) if ids.intersection(x['Load_items'])]
                delivery=[i for i,x in enumerate(visits,1) if ids.intersection(x['Unload_items'])]
                assert len(pickup)==len(delivery)==1 and pickup[0]<delivery[0]
                rows.append({'Job_ID':job_id,'Order_ID':job['Order_ID'],'Vehicle_ID':v,'x_job_vehicle':1,
                    'Journey_ID':jid,'Vehicle_journey_sequence':per_vehicle[v],'Pickup_block_order':position,
                    'Dispatch_minutes':j['Dispatch_minutes'],'Pickup_factory_ID':job['Pickup_ID'],
                    'Delivery_factory_ID':job['Delivery_ID'],'Demand_units':job['Demand'],
                    'Items':json.dumps(job['Items']),'Pickup_visit_number':pickup[0],'Delivery_visit_number':delivery[0]})
        assignments=pd.DataFrame(rows);assert assignments.Job_ID.is_unique and set(assignments.Job_ID)==set(jobs)
        assignments.to_csv(target/'job_vehicle_assignment.csv',index=False);pd.DataFrame(routes).to_csv(target/'ordered_journeys.csv',index=False)
        pd.DataFrame(actions).to_csv(target/'load_after_action.csv',index=False)
        for name in ['schedule.csv','movements.csv','order_results.csv','item_completions.csv','driver_roster.csv','driver_activity.csv','driver_reuse_links.csv','summary.json','request.json']:
            shutil.copyfile(folder/name,target/name)
        summaries.append({'case':r.case,'preference':r.preference,'profile':r.profile,'selected_trial':r.trial_id,
            'method':r.method,'seed':r.seed,'J':r.Objective_score,'jobs_assigned':len(assignments),
            'vehicles_used':len(per_vehicle),'upgrade_vehicle_used':'V_upgrade' in per_vehicle,'journeys':len(journeys),
            'decision_directory':target.relative_to(A).as_posix()})
    pd.DataFrame(summaries).to_csv(A/'selected_decision_index.csv',index=False)
    print(json.dumps({'selected_plans_exported':len(summaries),'all_jobs_assigned_once':True}))
if __name__=='__main__':main()
