"""Training-only trajectory equivalence against saved default-deepcopy pilots."""
import json
import time
import pandas as pd
import validation_engine as ve

rows=[]
cal=json.loads((ve.HERE/'calibration.json').read_text())
for case,budget in [('50_1',64),('100_1',128),('300_1',128)]:
    data=ve.api().load_dataset(ve.HERE/'inputs'/case)
    run=ve.run_search(data,[1/3]*3,cal[case.split('_')[0]]['scales'],'lns_adaptive',11,budget)
    target=ve.HERE/'pilot'/f'{case}_adaptive_b{budget}'
    expected=json.loads((target/'metrics.json').read_text())
    for key,value in expected.items():assert abs(run['result']['Metrics'][key]-value)<1e-8,(case,key)
    frames={k.lower():v for k,v in run['result'].items() if hasattr(v,'to_csv')}
    frames.update(decision_log=run['decision_log'],operator_log=run['operator_log'])
    for key,frame in frames.items():
        old=pd.read_csv(target/(key+'.csv'),dtype={c:str for c in frame if pd.api.types.is_string_dtype(frame[c])})
        pd.testing.assert_frame_equal(frame.reset_index(drop=True),old,check_dtype=False,check_exact=False,rtol=1e-10,atol=1e-8)
    row={'case':case,'allowance':budget,'seconds':run['runtime_seconds'],'all_saved_frames_equal':True,
         'metrics':run['result']['Metrics']}
    rows.append(row)
    (ve.HERE/'pilot/clone_equivalence.json').write_text(json.dumps(rows,indent=2))
    print(json.dumps(row),flush=True)
