"""Run prespecified functional release checks, separate from research trials."""
from pathlib import Path
import argparse
import json
import subprocess
import sys

REV=Path(__file__).resolve().parents[1]
WORK=REV.parents[2]
ROOT=REV.parent/'github_release/adaptive-logistics-planner'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--python',type=Path,required=True);args=p.parse_args()
    specs=[('current','equal','standard','11'),('site71','equal','adaptive','47'),
           ('site04','distance','adaptive','29')]
    records=[];log=[]
    for group,pref,method,seed in specs:
        name='_'.join([group,pref,method,seed])
        command=[str(args.python.resolve()),'tools/review_archive.py','replay','--group',group,
                 '--preference',pref,'--method',method,'--seed',seed,'--output','replay_outputs/'+name]
        run=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        log.append(run.stdout+run.stderr)
        (ROOT/'provenance/original_replay_checks.log').write_text('\n'.join(log),encoding='utf-8')
        if run.returncode:print(run.stdout+run.stderr);sys.exit(run.returncode)
        records.append(json.loads((ROOT/'replay_outputs'/name/'replay_record.json').read_text()))
        (ROOT/'provenance/original_replay_checks.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
        print(name,'PASS',flush=True)
    command=[str(args.python.resolve()),'experiments/budget/budget_replay_one.py',
             '--run-id','equal_conventional','--output','replay_outputs/budget_equal_conventional']
    run=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
    (ROOT/'provenance/budget_replay_check.log').write_text(run.stdout+run.stderr,encoding='utf-8')
    if run.returncode:print(run.stdout+run.stderr);sys.exit(run.returncode)
    record=json.loads((ROOT/'replay_outputs/budget_equal_conventional/replay_record.json').read_text())
    if not record['matches_within_1e_minus_8']:raise ValueError('Budget replay mismatch')
    (ROOT/'provenance/budget_replay_check.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    print('budget_equal_conventional PASS',flush=True)
