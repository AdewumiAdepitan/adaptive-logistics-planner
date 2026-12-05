"""Recorded scheduling-only amendment; no numerical algorithm/input changes.

Temporarily installs an idempotent worker wrapper so two disjoint-end queues
can safely meet. Restores the exact frozen worker after the canonical runner
has drained all requests. Failed trials are never rerun or substituted.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import hashlib,json,os,shutil,subprocess,sys,time
H=Path(__file__).resolve().parent;A=H/'execution_amendment';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2),encoding='utf-8')
WRAPPER='''from pathlib import Path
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
'''

def main():
    protocol=json.loads((H/'protocol.json').read_text());worker=H/'trial_worker.py';original=A/'trial_worker_original.py'
    expected=protocol['frozen_files']['trial_worker.py']
    if (A/'amendment.json').exists():raise RuntimeError('Amendment already exists; inspect state instead of reapplying')
    assert sha(worker)==expected
    shutil.copyfile(worker,original);(A/'trial_worker_parallel_wrapper.py').write_text(WRAPPER,encoding='utf-8')
    completed=list((H/'runs').glob('*/complete.json'))
    amendment={'utc':datetime.now(timezone.utc).isoformat(),'type':'execution concurrency only',
        'reason':'Training and early execution runtime: large cases dominate a long batch. No comparative outcomes inspected for this change.',
        'original_workers':4,'extra_workers':4,'maximum_concurrent_workers':8,
        'unchanged':'All408 requests, numerical source, prepared inputs, seed schedules, candidate sets, priorities, scales and per-decision allowances.',
        'outer_wrapper_watchdog_seconds':1350,
        'timeout_interpretation':'The extra queue has a1350sec outer watchdog to allow idempotent waits. Every actual numerical run must still finish within the frozen1200sec limit, checked during analysis; otherwise record a protocol deviation and do not include it as a successful primary trial.',
        'interpretation':'Actual elapsed times span four/eight-worker phases and are descriptive only. Forecast counts are the optimization-effort measure.',
        'already_complete':len(completed),'frozen_worker_sha256':expected,
        'wrapper_sha256':sha(A/'trial_worker_parallel_wrapper.py'),'protocol_sha256':sha(H/'protocol.json')}
    dump(A/'amendment.json',amendment)
    shutil.copyfile(A/'trial_worker_parallel_wrapper.py',worker)
    requests=json.loads((H/'trial_requests.json').read_text())
    pending=[r for r in reversed(requests) if not (H/'runs'/r['trial_id']).exists() and not (H/'logs'/(r['trial_id']+'.status.json')).exists()]
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONUTF8':'1'}
    logs=A/'logs';logs.mkdir(exist_ok=True)
    def execute(r):
        tid=r['trial_id'];started=time.perf_counter()
        with (logs/(tid+'.log')).open('w',encoding='utf-8') as stream:
            try:
                run=subprocess.run([sys.executable,str(worker),tid],cwd=H,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=1350)
                status='complete' if run.returncode==0 else 'failed'
            except subprocess.TimeoutExpired:status='timeout'
        state={'trial_id':tid,'status':status,'wall_seconds':time.perf_counter()-started,'utc':datetime.now(timezone.utc).isoformat()}
        dump(logs/(tid+'.status.json'),state);return state
    n=0
    print(json.dumps({'amendment':'four extra isolated workers; no numerical change','queued_from_opposite_end':len(pending)}),flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for future in as_completed([pool.submit(execute,r) for r in pending]):
            state=future.result();n+=1
            if n%20==0 or state['status']!='complete':print(json.dumps({'extra_queue_processed':n,'latest':state}),flush=True)
    while True:
        p=H/'campaign_progress.json'
        if p.exists() and json.loads(p.read_text())['completed_this_session']==len(requests):break
        time.sleep(1)
    shutil.copyfile(original,worker);assert sha(worker)==expected
    dump(A/'finished.json',{'utc':datetime.now(timezone.utc).isoformat(),'frozen_worker_restored':True,
                          'completed_outputs':len(list((H/'runs').glob('*/complete.json')))})
    print(json.dumps({'scheduling_amendment_finished':True,'frozen_worker_restored':True}),flush=True)

if __name__=='__main__':main()
