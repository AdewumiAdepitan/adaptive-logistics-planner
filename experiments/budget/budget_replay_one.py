"""Replay one preregistered trial using frozen source and input files."""
from pathlib import Path
import argparse
import importlib.util
import json
import os
import platform
import sys
from budget_verify import verify

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--experiment',type=Path,default=Path(__file__).resolve().parent)
    p.add_argument('--run-id',required=True)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    root=args.experiment.resolve();out=args.output.resolve()
    protocol,_=verify(root,outputs=False)
    request=next((r for r in protocol['schedule'] if r['run_id']==args.run_id),None)
    if request is None:raise ValueError('Unknown run ID; use a run_id from results.csv')
    if out.exists():raise FileExistsError('Use a new output directory; original outputs are never overwritten')
    if any(out.is_relative_to(root/name) for name in ['source','inputs','executions']):
        raise ValueError('Replay output must be outside frozen source, inputs and original executions')
    os.environ.update(protocol['environment']['thread_environment'])
    path=root/'source/Logistics Planner/planner.py'
    spec=importlib.util.spec_from_file_location('_budget_portable_replay',path)
    planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)
    api,_=planner._api(protocol['policy'])
    data=api.load_dataset(root/'inputs')
    run=api.optimize(data,request['weights'],protocol['normalization_scales'],method=request['method'],
                     seeds=[request['seed']] if request['seed'] is not None else [11],
                     search={'standard_passes':protocol['standard_passes'],
                             'adaptive_iterations':request['adaptive_iterations']})[0]
    api.save_execution(run,out)
    original=json.loads((root/'executions'/request['run_id']/'metrics.json').read_text())
    delta={k:run['result']['Metrics'][k]-value for k,value in original.items()}
    record={'run_id':request['run_id'],'python':sys.version,'os':platform.platform(),
            'metrics':run['result']['Metrics'],'metric_differences':delta,
            'matches_within_1e_minus_8':all(abs(v)<1e-8 for v in delta.values()),
            'role':'Functional replay; separate from the original 60-run research matrix',
            'timing_note':'No forecast-counter wrapper; do not pool this runtime with measured research runs'}
    (out/'replay_record.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps(record,indent=2))
