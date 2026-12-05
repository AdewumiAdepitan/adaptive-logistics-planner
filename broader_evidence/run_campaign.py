"""Resumable four-process campaign; never hide failures or overwrite a trial."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import hashlib,json,os,subprocess,sys,time

H=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    protocol=json.loads((H/'protocol.json').read_text());lock=json.loads((H/'protocol_lock.json').read_text())
    assert sha(H/'protocol.json')==lock['protocol_sha256']
    assert sha(H/'trial_requests.json')==lock['request_sha256']
    for name,expected in protocol['frozen_files'].items():assert sha(H/name)==expected,name
    requests=json.loads((H/'trial_requests.json').read_text());logs=H/'logs';logs.mkdir(exist_ok=True)
    pending=[r for r in requests if not (H/'runs'/r['trial_id']/'complete.json').exists() and not (logs/(r['trial_id']+'.status.json')).exists()]
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONUTF8':'1'}
    def execute(r):
        tid=r['trial_id'];started=time.perf_counter();status='failed';code=None
        with (logs/(tid+'.log')).open('w',encoding='utf-8') as stream:
            try:
                p=subprocess.run([sys.executable,str(H/'trial_worker.py'),tid],cwd=H,env=env,stdout=stream,stderr=subprocess.STDOUT,
                    timeout=protocol['runner']['trial_timeout_seconds'])
                code=p.returncode;status='complete' if code==0 and (H/'runs'/tid/'complete.json').exists() else 'failed'
            except subprocess.TimeoutExpired:status='timeout'
        item={'trial_id':tid,'status':status,'returncode':code,'wall_seconds':time.perf_counter()-started,
              'utc':datetime.now(timezone.utc).isoformat(),'case':r['case'],'method':r['method']}
        (logs/(tid+'.status.json')).write_text(json.dumps(item,indent=2))
        return item
    completed=0;failures=0;started=time.perf_counter()
    print(json.dumps({'starting':len(pending),'already_finished':len(requests)-len(pending),'workers':protocol['runner']['workers']}),flush=True)
    with ThreadPoolExecutor(max_workers=protocol['runner']['workers']) as pool:
        for future in as_completed([pool.submit(execute,r) for r in pending]):
            item=future.result();completed+=1;failures+=item['status']!='complete'
            state={'completed_this_session':completed,'requested_this_session':len(pending),'failures':failures,
                   'elapsed_seconds':time.perf_counter()-started,'latest':item}
            (H/'campaign_progress.json').write_text(json.dumps(state,indent=2))
            if completed%10==0 or item['status']!='complete':print(json.dumps(state),flush=True)
    print(json.dumps({'finished':completed,'failures':failures,'seconds':time.perf_counter()-started}),flush=True)

if __name__=='__main__':main()
