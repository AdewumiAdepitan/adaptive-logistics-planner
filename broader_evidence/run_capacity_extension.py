"""Execute only the additional64 immutable requests; preserve original outputs."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import hashlib,json,os,subprocess,sys,time
H=Path(__file__).resolve().parent;E=H/'capacity_extension'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=json.loads((E/'protocol.json').read_text());assert sha(E/'protocol.json')==json.loads((E/'protocol_lock.json').read_text())['sha256']
    assert sha(E/'trial_requests.json')==p['request_sha256'];assert sha(E/'worker.py')==p['worker_sha256']
    for name,expected in p['frozen_original_files'].items():assert sha(H/name)==expected,name
    requests=json.loads((E/'trial_requests.json').read_text());logs=E/'logs';logs.mkdir(exist_ok=True)
    pending=[r for r in requests if not(E/'runs'/r['trial_id']/'complete.json').exists() and not(logs/(r['trial_id']+'.status.json')).exists()]
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONUTF8':'1'}
    def execute(r):
        tid=r['trial_id'];started=time.perf_counter();status='failed';code=None
        with (logs/(tid+'.log')).open('w',encoding='utf-8') as f:
            try:
                run=subprocess.run([sys.executable,str(E/'worker.py'),tid],cwd=H,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=p['timeout_seconds'])
                code=run.returncode;status='complete' if code==0 and(E/'runs'/tid/'complete.json').exists() else 'failed'
            except subprocess.TimeoutExpired:status='timeout'
        row={'trial_id':tid,'status':status,'returncode':code,'wall_seconds':time.perf_counter()-started,'utc':datetime.now(timezone.utc).isoformat()}
        (logs/(tid+'.status.json')).write_text(json.dumps(row,indent=2));return row
    print(json.dumps({'starting':len(pending),'workers':4}),flush=True);n=0;bad=0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for future in as_completed([pool.submit(execute,r) for r in pending]):
            row=future.result();n+=1;bad+=row['status']!='complete'
            (E/'progress.json').write_text(json.dumps({'processed':n,'requested':len(pending),'failures':bad,'latest':row},indent=2))
            if n%8==0 or row['status']!='complete':print(json.dumps({'processed':n,'requested':len(pending),'failures':bad,'latest':row}),flush=True)
    print(json.dumps({'finished':n,'failures':bad}),flush=True)
if __name__=='__main__':main()
