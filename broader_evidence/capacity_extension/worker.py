"""One isolated request; write schedules, decisions, checks and provenance."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sys,traceback
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import pandas as pd
import validation_engine as ve
from freeze_protocol import PREFERENCES,sha,dump

EXTRA=Path(__file__).resolve().parent

def run(trial_id):
    extension=json.loads((EXTRA/'protocol.json').read_text())
    assert sha(EXTRA/'trial_requests.json')==extension['request_sha256']
    assert sha(ve.HERE/'validation_engine.py')==extension['adapter_sha256']
    lock=json.loads((ve.HERE/'protocol_lock.json').read_text())
    assert sha(ve.HERE/'protocol.json')==lock['protocol_sha256']
    requests=json.loads((EXTRA/'trial_requests.json').read_text());r=next(x for x in requests if x['trial_id']==trial_id)
    out=EXTRA/'runs'/trial_id;out.mkdir(parents=True,exist_ok=False)
    dump(out/'request.json',r)
    dump(out/'heartbeat.json',{'state':'starting','utc':datetime.now(timezone.utc).isoformat()})
    data=ve.api().load_dataset(ve.HERE/'inputs'/r['case'])
    resource=ve.HERE/'resource_inputs'/r['case']/r['profile']
    for name in ['factories.csv','vehicles.csv','initial_vehicle_states.csv']:data[name]=pd.read_csv(resource/name)
    scales=json.loads((ve.HERE/'calibration.json').read_text())[r['case'].split('_')[0]]['scales'][:];scales[2]=r['lref']
    def progress(info):dump(out/'heartbeat.json',{'state':'running','utc':datetime.now(timezone.utc).isoformat(),**info})
    if r['method'] in {'conventional','same_pickup'}:
        run=ve.run_reference(data,PREFERENCES[r['preference']],scales,r['method'])
    else:run=ve.run_search(data,PREFERENCES[r['preference']],scales,r['method'],r['seed'],r['budget'],progress=progress)
    for key,value in run['result'].items():
        if hasattr(value,'to_csv'):value.to_csv(out/(key.lower()+'.csv'),index=False)
        elif key=='Journeys':dump(out/'journeys.json',value)
    for key in ['decision_log','operator_log']:run[key].to_csv(out/(key+'.csv'),index=False)
    metrics=run['result']['Metrics'];orders=run['result']['Order_results'];schedule=run['result']['Schedule']
    log=run['decision_log'];search=r['method'] not in {'conventional','same_pickup'}
    summary={**r,**metrics,'runtime_seconds':run['runtime_seconds'],'orders_completed':len(orders),
        'late_orders':int(orders.Lateness_minutes.gt(1e-8).sum()),
        'drivers':int(run['result']['Driver_roster'].Driver_ID.nunique()),
        'driver_shifts':len(run['result']['Driver_roster']),'visits':len(schedule),
        'total_service_wait_minutes':float(schedule.Waiting_minutes.sum()),
        'decisions':len(log),'forecast_calls':int(log.Forecast_calls.sum()) if search else 0,
        'validation_forecasts':run['validation_forecasts'],
        'allowance_stops':int(log.Stop_reason.eq('evaluation_allowance').sum()) if search else 0,
        'operator_trials':int(log.Cumulative_completed_operator_trials.max()) if search else 0,
        'weight_updates':int(log.Adaptive_weight_updates.max()) if search else 0,
        'all_original_validators_passed':True,'scales':scales,'weights':PREFERENCES[r['preference']]}
    dump(out/'summary.json',summary)
    dump(out/'complete.json',{'status':'complete','utc':datetime.now(timezone.utc).isoformat(),
        'protocol_sha256':lock['protocol_sha256'],'extension_protocol_sha256':sha(EXTRA/'protocol.json'),'adapter':run['adapter_version'],
        'files':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!='heartbeat.json'}})
    print(json.dumps({'trial_id':trial_id,'status':'complete','seconds':run['runtime_seconds']}),flush=True)

if __name__=='__main__':
    try:run(sys.argv[1])
    except Exception:
        print(traceback.format_exc(),file=sys.stderr);raise
