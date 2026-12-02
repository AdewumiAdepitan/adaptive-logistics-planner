"""Portable read-only verification of a completed frozen experiment archive."""
from pathlib import Path
import argparse
import hashlib
import json

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def member(root,name):
    path=(root/name.replace('\\','/')).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Archive record points outside the experiment directory')
    return path

def verify(root,outputs=True):
    protocol=json.loads((root/'protocol_frozen.json').read_text(encoding='utf-8'))
    for name,value in protocol['source_and_input_sha256'].items():
        if sha(member(root,name))!=value:
            raise ValueError(f'Changed frozen source/input: {name}')
    if sha(root/'runner_frozen.py')!=protocol['runner_sha256']:
        raise ValueError('Changed original runner')
    checked=0
    if outputs:
        for request in protocol['schedule']:
            folder=member(root,'executions/'+request['run_id'])
            record=json.loads((folder/'run_record.json').read_text(encoding='utf-8'))
            if not record['completed'] or record['request']!=request:
                raise ValueError('Missing or inconsistent run record')
            for name,value in record['output_sha256'].items():
                if sha(member(folder,name))!=value:
                    raise ValueError(f'Changed output in {request["run_id"]}: {name}')
            checked+=1
    return protocol,checked

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--experiment',type=Path,default=Path(__file__).resolve().parent)
    args=p.parse_args()
    protocol,n=verify(args.experiment.resolve())
    print(json.dumps({'verified':True,'frozen_files':len(protocol['source_and_input_sha256']),
                      'completed_runs_verified':n,'meaning':'Integrity checks; not a proof of optimality'},indent=2))
