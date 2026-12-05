"""Check release bytes without importing the numerical engine or changing files."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--records',action='store_true');args=p.parse_args()
    manifest=json.loads((ROOT/'RELEASE_MANIFEST.json').read_text())
    failures=[]
    for name,digest in manifest['files'].items():
        path=ROOT/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:failures.append(name)
    if failures:raise ValueError('Missing/changed release files: '+repr(failures))
    if args.records:
        subprocess.run([sys.executable,str(ROOT/'planner/reproduce_paper.py')],check=True)
        subprocess.run([sys.executable,str(ROOT/'experiments/budget/budget_verify.py')],check=True,
                       cwd=ROOT/'experiments/budget')
    print(json.dumps({'status':'PASS','release_files_verified':len(manifest['files']),
                     'records_checked':args.records,'new_optimization_runs':0},indent=2))
