"""Prospectively specify the missing matched comparator/resource executions.

This extension is motivated by the original outcomes; it is not represented as
part of the original pre-evaluation408-request protocol. No old run is removed.
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
H=Path(__file__).resolve().parent;E=H/'capacity_extension'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2),encoding='utf-8')
def main():
    E.mkdir(exist_ok=True)
    if (E/'protocol.json').exists():raise RuntimeError('Extension already frozen; do not replace')
    original=json.loads((H/'protocol.json').read_text());old_requests=json.loads((H/'trial_requests.json').read_text())
    old_ids={r['trial_id'] for r in old_requests};rows=[]
    for case in ['50_2','50_3','100_3','300_2']:
        for pref in ['equal','lateness']:
            for profile in ['vehicle_A','vehicle_B']:
                for method in ['relocate_swap','lns_uniform']:
                    for seed in [0] if method=='relocate_swap' else [11,29,47]:
                        r={'case':case,'profile':profile,'preference':pref,'method':method,'seed':seed,'budget':64,'lref':240.}
                        key=json.dumps(r,sort_keys=True,separators=(',',':'))
                        tid=hashlib.sha256(key.encode()).hexdigest()[:16];assert tid not in old_ids
                        rows.append({'trial_id':tid,**r,'cohorts':['extended_capacity']})
    rows.sort(key=lambda r:r['trial_id']);assert len(rows)==64
    dump(E/'trial_requests.json',rows)
    frozen_worker=H/'trial_worker.py'
    assert sha(frozen_worker)==original['frozen_files']['trial_worker.py']
    source=frozen_worker.read_text()
    assert source.count("ve.HERE/'trial_requests.json'")==1 and source.count("out=ve.HERE/'runs'/trial_id")==1
    source=source.replace('import pandas as pd',"sys.path.insert(0,str(Path(__file__).resolve().parent.parent))\nimport pandas as pd",1)
    source=source.replace('def run(trial_id):',"EXTRA=Path(__file__).resolve().parent\n\ndef run(trial_id):\n    extension=json.loads((EXTRA/'protocol.json').read_text())\n    assert sha(EXTRA/'trial_requests.json')==extension['request_sha256']\n    assert sha(ve.HERE/'validation_engine.py')==extension['adapter_sha256']",1)
    source=source.replace("ve.HERE/'trial_requests.json'","EXTRA/'trial_requests.json'",1)
    source=source.replace("out=ve.HERE/'runs'/trial_id","out=EXTRA/'runs'/trial_id",1)
    source=source.replace("'protocol_sha256':lock['protocol_sha256'],'adapter':", "'protocol_sha256':lock['protocol_sha256'],'extension_protocol_sha256':sha(EXTRA/'protocol.json'),'adapter':",1)
    (E/'worker.py').write_text(source,encoding='utf-8')
    protocol={'frozen_utc':datetime.now(timezone.utc).isoformat(),'kind':'Post-initial-analysis matched-comparator extension',
        'reason':'The initial capacity pool omitted relocate/swap and uniform LNS. Extend it so every resource arm includes the stronger comparator and the learning control.',
        'original_protocol_sha256':sha(H/'protocol.json'),'original_runs_preserved':408,
        'new_requests':64,'request_sha256':sha(E/'trial_requests.json'),'worker_sha256':sha(E/'worker.py'),
        'adapter_sha256':sha(H/'validation_engine.py'),'adapter_version':'publication-bounded-search-0.2',
        'candidate_set':'For each case/priority/profile: reversal, relocate/swap, uniform seeds11/29/47, adaptive seeds11/29/47 (8 candidates). Reuse identical old requests; total192 resource candidates.',
        'unchanged':'Demand, resource inputs, training-selected sites, weights, reference scales, numerical engine, search operations, seed schedules,64 forecasts/decision and30 LNS iterations.',
        'workers':4,'timeout_seconds':1200,'numerical_threads':1,
        'failures':'Retain every failure/timeout; no favorable seed replacements.',
        'selection':'Best evaluated feasible plan within1e-9; deterministic method then seed breaks ties. Current option retained unless an upgrade improves it.',
        'frozen_original_files':original['frozen_files']}
    dump(E/'protocol.json',protocol);dump(E/'protocol_lock.json',{'sha256':sha(E/'protocol.json')})
    print(json.dumps({'new_requests':64,'combined_unique_executions':472,'capacity_candidate_runs':192,'frozen_utc':protocol['frozen_utc']}))
if __name__=='__main__':main()
