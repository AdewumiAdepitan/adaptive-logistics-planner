"""Recover exactly the 11 generation files identified by historical manifests."""
from pathlib import Path
import hashlib
import json
import zipfile

REV=Path(__file__).resolve().parents[1]
ROOT=REV.parents[2]/'Project Data Verification/huawei_review/Logistics Planner'
OUT=REV/'audit/phase5'
BACKUP=REV.parent/'writing_history/code_before_service_validation_20261201.zip'
if __name__=='__main__':
    manifests=[ROOT/'runs'/group/'e/manifest.json' for group in
               ['g_175107_470230','g_180334_989917','g_212102_920882']]
    maps=[json.loads(p.read_text())['source_hashes'] for p in manifests]
    if not all(m==maps[0] for m in maps): raise ValueError('Generation versions differ')
    OUT.mkdir(exist_ok=True)
    with zipfile.ZipFile(BACKUP) as z:
        for name,digest in maps[0].items():
            relative=Path(name.replace('\\','/')); data=z.read(relative.as_posix())
            if hashlib.sha256(data).hexdigest()!=digest: raise ValueError(name)
            target=OUT/'original_generation_source'/relative
            target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(data)
    current=json.loads((REV/'audit/phase2/traceability_summary.json').read_text())['source_hashes']
    if not all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in current.items()):
        raise ValueError('Audited implementation/tests changed')
    result={'status':'PASS','generation_files_recovered':len(maps[0]),
            'all_three_original_group_source_maps_match':True,'recovered_sha256':maps[0],
            'unchanged_current_implementation_and_test_files':len(current),
            'backup_filename':BACKUP.name,
            'scope':'Generation source preserved separately from corrected current validation; no original output or manifest overwritten.'}
    (OUT/'source_recovery.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='recovered_sha256'},indent=2))
