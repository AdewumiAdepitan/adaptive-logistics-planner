"""Deliver original raw runs with frozen source, inputs and portable checks."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile

REV=Path(__file__).resolve().parents[1]
EXP=REV.parents[2]/'Project Data Verification/huawei_review/budget_review_20261201'

if __name__=='__main__':
    status=json.loads((EXP/'status.json').read_text())
    evidence=json.loads((REV/'audit/phase4/evidence.json').read_text())
    assert status['completed'] and evidence['all_60_saved_plans_revalidated_with_frozen_source']
    for name in ['budget_verify.py','budget_replay_one.py']:
        shutil.copy2(REV/'audit'/name,EXP/name)
    (EXP/'analysis').mkdir(exist_ok=True)
    for p in (REV/'data/budget_experiment').glob('*'):
        if p.is_file():shutil.copy2(p,EXP/'analysis'/p.name)
    shutil.copy2(REV/'audit/phase4/evidence.json',EXP/'analysis/evidence.json')
    for p in (REV/'audit/phase4').glob('*'):
        if p.is_file() and p.suffix in {'.txt','.json'}:
            shutil.copy2(p,EXP/'analysis'/p.name)
    for name in ['budget_sensitivity.pdf','budget_sensitivity.png']:
        shutil.copy2(REV/'figures'/name,EXP/'analysis'/name)
    (EXP/'README.txt').write_text('''FRESH ITERATION-BUDGET EXPERIMENT - 1 December 2026

60 original research executions: 48 adaptive (four budgets, three seeds, four
preferences) and 12 deterministic controls, on one current-resource demand stream.
All original plans, schedules and logs are in executions/. Frozen source and
the exact six input CSVs are in source/ and inputs/. protocol_frozen.json records
the prespecified schedule, hardware, environment, settings and checksums.

Numerical experiment environment: Python 3.12.14, pandas 3.0.1, NumPy 2.3.5.
analysis/requirements_experiment.txt records those numerical dependencies.
The frozen package's earlier general requirements.txt is retained unchanged and
must not be mistaken for the actual environment recorded in protocol_frozen.json.

From this extracted directory:
  python budget_verify.py
verifies frozen file bytes and all 60 completed run records without running the
optimizer. Hashes establish integrity against these records, not global optimality.

To replay one trial using the frozen source, in a NEW output directory:
  python budget_replay_one.py --run-id equal_conventional --output replay_check
or choose any run_id from results.csv, e.g. equal_adaptive_29_i60. Adaptive runs
can take longer. The replay saves a complete plan and compares physical metrics
with the original. These functional replays are separate from the 60 measured
research runs; their runtimes omit forecast-counter instrumentation and must not
be pooled with the experiment's timings.

runner_frozen.py preserves the exact original driver/counter for provenance.
It used the original paper/project folder layout; use the portable replay utility
for a single trial after extraction. Sequential run order and counted effort are
recorded in the protocol and results; budgets are not equal-computation budgets.

analysis/ contains every trial, paired comparisons, seed summaries, selected
actual job assignments, controls and verification evidence. Means summarize
different plans and are not executable averaged decisions. Results are limited
to one stream and three seeds. This is an experimental archive, not yet the
complete project-wide GitHub release or a claim of universal performance.
''',encoding='utf-8')
    files=sorted(p for p in EXP.rglob('*') if p.is_file() and '__pycache__' not in p.parts and '.ipynb_checkpoints' not in p.parts)
    manifest={str(p.relative_to(EXP)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    destination=REV.parent/'Budget_Experiment_20261201.zip'
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,Path(EXP.name)/p.relative_to(EXP))
        z.writestr(EXP.name+'/BUNDLE_MANIFEST.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(destination) as z:
        assert z.testzip() is None
        for name,digest in manifest.items():
            assert hashlib.sha256(z.read(EXP.name+'/'+name)).hexdigest()==digest
    print(json.dumps({'archive':str(destination),'verified_files':len(files),
                      'zip_bytes':destination.stat().st_size},indent=2))
