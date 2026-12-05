from pathlib import Path
import hashlib,json,runpy,sys,time
H=Path(__file__).resolve().parent
tid=sys.argv[1];out=H/'runs'/tid
def finished():
    p=out/'complete.json'
    if not p.exists():return False
    try:r=json.loads(p.read_text())
    except json.JSONDecodeError:return False
    assert r['protocol_sha256']==json.loads((H/'protocol_lock.json').read_text())['protocol_sha256']
    for name,expected in r['files'].items():assert hashlib.sha256((out/name).read_bytes()).hexdigest()==expected
    return True
claims=H/'execution_amendment/claims';claims.mkdir(exist_ok=True)
deadline=time.monotonic()+1300
while True:
    if finished():
        print(json.dumps({'trial_id':tid,'status':'reused_completed_no_rerun'}));sys.exit(0)
    status=H/'logs'/(tid+'.status.json')
    if status.exists() and json.loads(status.read_text())['status'] in ['failed','timeout']:sys.exit(2)
    if not out.exists():
        try:
            with (claims/tid).open('x') as f:f.write(str(time.time()))
            break
        except FileExistsError:pass
    if time.monotonic()>deadline:raise TimeoutError('Waiting for existing execution; no duplicate trial started')
    time.sleep(.25)
original=H/'execution_amendment/trial_worker_original.py'
expected=json.loads((H/'protocol.json').read_text())['frozen_files']['trial_worker.py']
assert hashlib.sha256(original.read_bytes()).hexdigest()==expected
runpy.run_path(str(original),run_name='__main__')
