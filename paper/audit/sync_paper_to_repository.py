"""Copy the reviewed manuscript/evidence to the existing repository; no solver edits."""
from pathlib import Path
import hashlib
import json
import shutil

REV=Path(__file__).resolve().parents[1]
ROOT=REV.parent/'github_release/adaptive-logistics-planner'
SHA='2c19d3d226346e549b55d02f180e7cd52ba83ecd'
URL='https://github.com/AdewumiAdepitan/adaptive-logistics-planner'
if __name__=='__main__':
    if not (ROOT/'.git').is_dir():raise ValueError('Expected existing research repository')
    trace=json.loads((REV/'audit/phase2/traceability_summary.json').read_text())
    if not all(hashlib.sha256((ROOT/'planner'/n).read_bytes()).hexdigest()==v for n,v in trace['source_hashes'].items()):
        raise ValueError('Numerical source or permanent tests changed')
    copied=0
    for p in REV.rglob('*'):
        rel=p.relative_to(REV)
        if not p.is_file() or '__pycache__' in rel.parts or p.suffix=='.pyc':continue
        if len(rel.parts)==1 and p.suffix in {'.aux','.out','.log','.blg'}:continue
        target=ROOT/'paper'/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,target);copied+=1
    readme=ROOT/'README.md';text=readme.read_text(encoding='utf-8')
    old='The manuscript currently describes local review materials; a real repository URL and immutable release/commit will replace that statement after publication of this repository. Remaining reference/claims review is recorded in the paper checklist.'
    new=('Main Section8 and Supplement S8 link to this repository and its reviewed '
         f'[computational snapshot]({URL}/tree/{SHA}) (commit `{SHA[:7]}`). '
         'Later manuscript/documentation commits preserve that fixed numerical reference. '
         'The bibliography/editorial review is recorded in `paper/audit/phase6`; '
         'journal-specific requirements and stronger comparative experiments remain separate.')
    if old in text:text=text.replace(old,new)
    elif new not in text:raise ValueError('Unexpected README availability paragraph; inspect before editing')
    readme.write_text(text,encoding='utf-8')
    env=ROOT/'provenance/ENVIRONMENTS.txt'
    env.write_text('''NUMERICAL ENVIRONMENTS AND RELEASE CHECKS
Original manifests record Python3.11.13 and pandas3.1.0; they are preserved.
Fresh budget study: Python3.12.14/pandas3.0.1/NumPy2.3.5; see frozen protocol.
Clean Windows Python3.12 environment: same numerical versions,54 tests passing,
96 original saved plans validated, three representative original replays plus
one budget control matching all four metrics within4e-13. JSON/logs and an exact
transitive lock accompany these checks. These are functional checks, not new
research replicates or recreated historical timings. No original hardware claim.
A fresh public clone passed the reviewed4460-file snapshot and record checks.
The original Python3.11 environment was not reinstalled. Notebook/plotting
dependencies are optional and separate from the tested numerical environment.
''',encoding='utf-8')
    record={'computational_snapshot':SHA,'repository':URL,'article_files_copied':copied,
            'numerical_source_and_test_files_unchanged':len(trace['source_hashes']),
            'main_pdf_sha256':hashlib.sha256((REV/'main.pdf').read_bytes()).hexdigest(),
            'supplement_pdf_sha256':hashlib.sha256((REV/'supplement.pdf').read_bytes()).hexdigest(),
            'note':'Manuscript/evidence update only; original research records and frozen experiment manifests unchanged.'}
    (ROOT/'provenance/paper_update_20261202.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps(record,indent=2))
