"""Runtime/activation pilot on calibration streams only, never evaluation cases."""
from pathlib import Path
import csv
import json
import platform
import time
import validation_engine as ve

HERE=Path(__file__).resolve().parent
OUT=HERE/'pilot'
OUT.mkdir(exist_ok=True)

def save(run,label):
    folder=OUT/label;folder.mkdir(exist_ok=False)
    for key,value in run['result'].items():
        if hasattr(value,'to_csv'):value.to_csv(folder/(key.lower()+'.csv'),index=False)
    run['decision_log'].to_csv(folder/'decision_log.csv',index=False)
    run['operator_log'].to_csv(folder/'operator_log.csv',index=False)
    (folder/'metrics.json').write_text(json.dumps(run['result']['Metrics'],indent=2),encoding='utf-8')
    return folder

if __name__=='__main__':
    routing=ve.api();calibration={};timings=[]
    for case in ['50_1','100_1','300_1']:
        target=OUT/(case+'_conventional')
        if target.exists():
            metrics=json.loads((target/'metrics.json').read_text())
            elapsed=None
        else:
            data=routing.load_dataset(HERE/'inputs'/case)
            run=ve.run_reference(data,[1/3]*3,[1.,1.,240.],'conventional')
            save(run,case+'_conventional')
            metrics=run['result']['Metrics'];elapsed=run['runtime_seconds']
        if case=='50_1':
            for key,expected in [('Total_distance_km',1019.4),('Mean_fulfilment_minutes',146.89933333333335),('Mean_lateness_minutes',4.12166666666667)]:
                assert abs(metrics[key]-expected)<1e-8,(key,metrics[key],expected)
        calibration[case.split('_')[0]]={'training_case':case,
            'scales':[max(metrics['Total_distance_km'],1.),max(metrics['Mean_fulfilment_minutes'],1.),240.],
            'source':'Separate first-replicate stream, unchanged conventional rule; never a held-out test outcome.'}
        (HERE/'calibration.json').write_text(json.dumps(calibration,indent=2),encoding='utf-8')
        print(json.dumps({'stage':'calibration','case':case,'seconds':elapsed,'metrics':metrics}),flush=True)
    for case,limit in [('50_1',64),('50_1',128),('100_1',128),('300_1',128)]:
        label=f'{case}_adaptive_b{limit}'
        if (OUT/label).exists():continue
        data=routing.load_dataset(HERE/'inputs'/case)
        run=ve.run_search(data,[1/3]*3,calibration[case.split('_')[0]]['scales'],'lns_adaptive',11,limit)
        save(run,label)
        log=run['decision_log']
        row={'case':case,'allowance':limit,'seconds':run['runtime_seconds'],
            'decisions':len(log),'forecast_calls':int(log.Forecast_calls.sum()),
            'completed_trials':int(log.Cumulative_completed_operator_trials.max()),
            'weight_updates':int(log.Adaptive_weight_updates.max()),
            'allowance_stops':int(log.Stop_reason.eq('evaluation_allowance').sum()),
            'metrics':run['result']['Metrics']}
        timings.append(row)
        (OUT/'runtime_activation.json').write_text(json.dumps({'role':'Training pilot only, excluded from evaluation evidence','runs':timings},indent=2),encoding='utf-8')
        print(json.dumps({'stage':'runtime_activation',**row}),flush=True)
