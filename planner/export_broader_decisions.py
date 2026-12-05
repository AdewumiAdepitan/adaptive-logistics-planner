from pathlib import Path
import sys,json,shutil
import pandas as pd
L=Path(__file__).resolve().parent
sys.path.insert(0,str(L))
import analyze_paper as export
import reproduce_paper as rp
S=L/'paper_study'
E=L.parent/'broader_evidence'
if not E.exists():E=L.parent/'publication_validation_20261204'
A=S/'broader_completion/analysis'

def main():
    picks=pd.read_csv(A/'selected_plans.csv',dtype={'trial_id':str});cache={};rows=[]
    for r in picks.itertuples():
        resource=r.case+'_'+r.profile
        if resource not in cache:
            api=rp.engine()._api('optional_waiting')[0];data=api.load_dataset(E/'inputs'/r.case)
            for name in ['factories.csv','vehicles.csv','initial_vehicle_states.csv']:
                data[name]=pd.read_csv(E/'resource_inputs'/r.case/r.profile/name,dtype={'factory_id':str,'car_num':str,'Vehicle_ID':str,'Initial_factory_ID':str})
            cache[resource]=data
        new=S/'broader_completion/results'/r.trial_id
        if new.exists():
            record=rp.load(new/'complete.json');raw=new/record['summary']['Execution_folder']
        else:
            raw=E/'runs'/r.trial_id
            if not raw.exists():raw=E/'capacity_extension/runs'/r.trial_id
        rows.append({'resource':resource,'preference':r.preference,'Method':r.method+(' ('+str(r.seed)+')' if r.seed else ''),
            'trial_id':r.trial_id,'Objective_score':r.Objective_score,'raw_directory':str(raw)})
    export.A=A;export.H=S
    export.export_decisions(pd.DataFrame(rows),cache)
    print(json.dumps({'complete_broader_selected_plans_exported':len(rows),'including_new_reference_method_winners':True}))
if __name__=='__main__':main()
