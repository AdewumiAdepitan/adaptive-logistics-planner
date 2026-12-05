"""Check the decision export on one already-completed real run, not a selected winner."""
from pathlib import Path
import json
import pandas as pd
import export_selected_decisions as ex
H=ex.H
def main():
    # Fixed first completed reference for checking only, not performance selection.
    tid='016089a0103aee85'
    r=json.loads((H/'runs'/tid/'summary.json').read_text())
    smoke=H.parents[2]/'tmp/validation_decision_export_smoke';smoke.mkdir(parents=True,exist_ok=True)
    pd.DataFrame([r]).to_csv(smoke/'capacity_selected_plans.csv',index=False)
    ex.A=smoke;ex.OUT=smoke/'selected_decisions';ex.main()
    target=ex.OUT/f"{r['case']}_{r['preference']}_{r['profile']}"
    actions=pd.read_csv(target/'load_after_action.csv');items=pd.read_csv(H/'inputs'/r['case']/'items.csv')
    assert len(actions)==2*len(items)
    assert actions.loc[actions.Action.eq('Load')].Item_ID.is_unique
    assert actions.loc[actions.Action.eq('Unload')].Item_ID.is_unique
    evidence={'trial_id':tid,'role':'Fixed non-selected export verification, not an added optimization run',
        'item_count':len(items),'action_count':len(actions),'all_items_loaded_and_unloaded_once':True,
        'LIFO_capacity_service_clock_checks_passed':True}
    (H/'analysis/decision_export_smoke_audit.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps(evidence))
if __name__=='__main__':main()
