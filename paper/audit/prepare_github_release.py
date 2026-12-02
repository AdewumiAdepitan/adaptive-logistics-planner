"""Build an inspectable local research release without publishing or altering runs."""
from pathlib import Path
import csv
import hashlib
import json
import shutil
import zipfile

REV=Path(__file__).resolve().parents[1]
WORK=REV.parents[2]
STUDY=WORK/'Project Data Verification/huawei_review'
PLANNER=STUDY/'Logistics Planner'
DEST=REV.parent/'github_release/adaptive-logistics-planner'
SKIP={'__pycache__','.git','.pytest_cache','.ipynb_checkpoints'}
GROUPS=['g_175107_470230','g_180334_989917','g_210345_124343','g_212102_920882']

def copytree(src,dst,excluded=()):
    for p in src.rglob('*'):
        rel=p.relative_to(src)
        if not p.is_file() or any(x in SKIP or x in excluded for x in rel.parts) or p.suffix=='.pyc':continue
        target=dst/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)

def put(name,text):
    p=DEST/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text,encoding='utf-8')

def refresh_manifest():
    files={p.relative_to(DEST).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
           for p in sorted(DEST.rglob('*')) if p.is_file() and p.name!='RELEASE_MANIFEST.json'
           and not any(x in SKIP or x in {'replay_outputs','validation'} for x in p.relative_to(DEST).parts)
           and p.suffix!='.pyc'}
    put('RELEASE_MANIFEST.json',json.dumps({'release_stage':'local review candidate; not published',
        'files':files,'note':'Checksums preserve recorded file bytes; not a proof of correctness.'},indent=2))
    return len(files)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--refresh-manifest',action='store_true');args=parser.parse_args()
    if args.refresh_manifest:
        print(json.dumps({'release_files':refresh_manifest()}));raise SystemExit
    if DEST.exists():raise FileExistsError('Release candidate already exists; inspect before rebuilding')
    DEST.mkdir(parents=True)
    copytree(PLANNER,DEST/'planner',excluded={'runs','validation'})
    manifest=DEST/'planner/FILE_MANIFEST.json'
    (DEST/'provenance').mkdir(exist_ok=True)
    shutil.move(str(manifest),str(DEST/'provenance/current_package_manifest.json'))
    notebook=DEST/'planner/Reusable_Logistics_Planner.ipynb';nb=json.loads(notebook.read_text(encoding='utf-8'))
    blocks=sum(len(c.get('outputs',[])) for c in nb['cells'])
    for cell in nb['cells']:
        if cell['cell_type']=='code':cell['outputs']=[];cell['execution_count']=None
    nb['metadata']['kernelspec']={'display_name':'Python 3','language':'python','name':'python3'}
    notebook.write_text(json.dumps(nb,indent=1,ensure_ascii=False)+'\n',encoding='utf-8')
    put('provenance/release_modifications.json',json.dumps({'numerical_code_changed':False,
        'notebook_outputs_removed':blocks,'notebook_kernel_name':'python3',
        'source_package_manifest':'current_package_manifest.json',
        'note':'Notebook code/markdown cells preserved; only outputs, execution counts and kernel metadata cleaned.'},indent=2))
    copytree(REV,DEST/'paper')
    for p in list((DEST/'paper').rglob('*')):
        if p.is_file() and p.suffix in {'.aux','.out','.log','.blg'}:p.unlink()
    copytree(REV/'audit/phase5/original_generation_source',DEST/'source_versions/original_generation')
    shutil.copy2(REV/'audit/phase5/source_recovery.json',DEST/'provenance/original_source_recovery.json')
    for group in GROUPS:copytree(PLANNER/'runs'/group,DEST/'experiments/original/runs'/group)
    rows=[]
    for group in GROUPS:
        for pref in ['e','d','f','l']:
            base=DEST/'experiments/original/runs'/group/pref
            with (base/'fresh_results.csv').open(encoding='utf-8-sig',newline='') as f:records=list(csv.DictReader(f))
            stage='Before' if group in {GROUPS[0],GROUPS[2]} else 'After'
            for r in records:
                if r['Scenario']==stage:rows.append({'source_group':group,'preference':pref,
                    'role':'baseline_repeat' if group==GROUPS[2] else 'main_matrix',**r})
    out=DEST/'experiments/original/INDEX.csv'
    with out.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    with zipfile.ZipFile(REV.parent/'Budget_Experiment_20261201.zip') as z:
        if z.testzip() is not None:raise ValueError('Budget archive CRC')
        for name in z.namelist():
            relative=Path(name).parts[1:]
            if not relative:continue
            if '..' in relative:raise ValueError('Unexpected archive path')
            p=DEST/'experiments/budget'/Path(*relative)
            p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(name))
    downloads=json.loads((STUDY/'download_manifest.json').read_text())
    subset=['LICENSE','readme.md','benchmark/factory_info.csv','benchmark/route_info.csv',
            'benchmark/instance_1/50_1.csv','benchmark/instance_1/vehicle_info_5.csv']
    for name in subset:
        p=DEST/'third_party/huawei'/name;p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(STUDY/'original'/name,p)
    selected=[r for r in downloads['files'] if r['file'] in subset]
    put('third_party/huawei/download_manifest_subset.json',json.dumps({
        **{k:downloads[k] for k in ['repository','commit','downloaded_utc']},'files':selected},indent=2))
    for path in (REV/'audit/release_templates').glob('*.py'):
        target=DEST/'tools'/path.name;target.parent.mkdir(exist_ok=True);shutil.copy2(path,target)
    put('requirements.txt','pandas==3.0.1\nnumpy==2.3.5\n')
    put('requirements-notebook.txt','-r requirements.txt\nmatplotlib==3.11.2\nipykernel==6.30.1\nnbformat==5.10.4\nnbclient==0.10.2\n')
    put('.gitignore','__pycache__/\n*.py[cod]\n.venv/\nvenv/\n.ipynb_checkpoints/\n/planner/runs/\n/planner/validation/\n/replay_outputs/\n*.synctex.gz\n.DS_Store\nThumbs.db\n')
    put('.gitattributes','* -text\n# Preserve archived bytes and checksums across platforms.\n')
    put('LICENSING.txt','''LICENSING STATUS

No open-source licence has yet been selected for the group's original code.
Public visibility is not an additional reuse licence. Do not describe this whole
repository as MIT-licensed until the authors select that licence.
The article and presentation are separate scholarly works; no additional licence
for them is granted by this file. Authors should confirm publication terms.

Third-party benchmark material retains the upstream MIT notice verbatim in
third_party/huawei/LICENSE. This does not assign ownership of the group's code
to Huawei or extend that notice to original scholarly text.
''')
    put('THIRD_PARTY_NOTICES.txt','''HUAWEI XINGTIAN BENCHMARK
Source: https://github.com/huawei-noah/xingtian
Pinned revision: e4ef3a1c92d19d1d08c3ef0e2156b6fecefdbe04
Path: simulator/dpdp_competition
Upstream copyright and MIT permission notice: third_party/huawei/LICENSE
The pinned readme also marks the simulator as MIT. Both notices are retained.

The included raw subset contains the 50_1 order instance, five-vehicle file,
factory table and directed routes. Prepared six-table inputs are derived from
these records: clock/handling units are converted, orders expanded into whole
items, and starting sites generated using the recorded Random(0) rule.
tools/prepare_example_data.py reproduces the prepared values for this instance.
Preserve the upstream notice with redistribution of that material.

The group's framework uses this benchmark as input; it is not the official
Huawei simulator and its policy/objective differs from the upstream challenge.
No external best-known solution or official challenge score is claimed.
No third-party Python distributions are vendored; install them separately.
''')
    put('README.md','''# Adaptive Logistics Planner

Research code and evidence for **Development of an Adaptive Optimization Framework for Delivery Routing and Capacity Planning**. This is a local release candidate; no public URL or publication acceptance is asserted.

The planner compares conventional dispatch, same-pickup consolidation, standard reversal and adaptive search. It minimizes a weighted normalized combination of distance, mean order fulfilment and mean lateness under the stated loading, dock and driver rules. Optional additions are entered scenarios at existing facilities; the code does not optimize purchase budgets or investment locations.

## Start here

Use Python 3.12 for the tested numerical environment. From this repository folder:

```text
python -m venv .venv
# Activate .venv using your operating system's normal command.
python -m pip install -r requirements.txt
python tools/verify_release.py --records
python -m unittest discover -s planner/tests -v
python planner/planner.py --config planner/examples/company_baseline.json --validate
```

The root requirements file is the release's tested numerical environment. Requirements files inside preserved planner/experiment snapshots are historical records and can specify different versions. See `provenance/` for the actual clean-install record. Do not use Python `-O` or `-OO`.

For the interactive notebook and plots, install `requirements-notebook.txt`, register/select the environment's kernel, and open `planner/Reusable_Logistics_Planner.ipynb`. Desktop dialogs need Tk; a headless system uses the documented folder-path API. The example is deliberately selected from `planner/data`. The numerical checks and replay tools do not require Gurobi or notebook/plotting dependencies.

## What is included

| Folder | Purpose |
|---|---|
| `planner/` | Current implementation, clean notebook, six prepared example tables, templates and permanent tests |
| `paper/` | Editable LaTeX, compiled main paper/supplement, figures, tables, decision records and equation-to-code map |
| `experiments/original/` | Four original comparison groups: 72 main executions and 24 baseline repeats; requests, inputs, plans, logs and calibration metadata |
| `source_versions/original_generation/` | Exact 11 generation-source files matched to archived manifests, separate from later validation corrections |
| `experiments/budget/` | Frozen 60-run budget study, exact numerical source/inputs, all schedules, protocol and portable checks |
| `third_party/huawei/` | Pinned raw input subset, upstream README, MIT notice and download hashes |
| `tools/` | Portable verification, original saved-plan validation/replay and prepared-input regeneration |
| `provenance/` | Version, checksum, installation, test and release-check records |

`paper/audit/phase2/equation_traceability.csv` maps 41 labelled formulation relations. `paper/data/evidence_index.csv` links all main tables/figures to evidence. `paper/data/selected_decisions` contains 612 original selected assignments and full associated schedules; the fresh budget selection has 204 assignments. Unlisted assignment/handling indicators are zero. Means across three seeds are not executable plans.

## Verify and replay

```text
# Integrity/record checks, no routing optimization:
python tools/verify_release.py --records
# Full current validator on all 96 original saved method executions:
python tools/review_archive.py validate
# Re-run one original trial using the exact generation source:
python tools/review_archive.py replay --group current --preference equal --method conventional --output replay_outputs/current_equal_conventional
# Re-run a fresh budget trial:
python experiments/budget/budget_replay_one.py --run-id equal_conventional --output replay_outputs/budget_equal_conventional
# Regenerate and compare the six example tables:
python tools/prepare_example_data.py --output replay_outputs/prepared_inputs
```

For an adaptive original replay, add `--method adaptive --seed 47`; select `--group site71` or `site04` for an addition, `repeat` for the recorded baseline repetition, and choose one of the four preferences. `--source current` uses corrected current validation. Every replay writes a new folder and compares all four original metrics to tolerance1e-8; an original-generation replay also passes the corrected current validator. Runtime is not expected to match. Original calibration durations/scales are preserved as metadata; complete calibration execution traces were not saved.

## Read and build the paper

Open `paper/main.pdf` and `paper/supplement.pdf`. For Overleaf, upload the separate `Article_Revision_Current.zip`, or use the files inside `paper/`, and select `main.tex`. `supplement.tex` is a separate document. The manuscript currently describes local review materials; a real repository URL and immutable release/commit will replace that statement after publication of this repository. Remaining reference/claims review is recorded in the paper checklist.

## Interpretation and limits

The original matrix uses adaptive limit30, reversal limit50, seeds11/29/47 and references1019.4km,146.89933333333335min,240min. Distance/fulfilment references are simulated conventional outputs, not historical company observations;240 is an assumed lateness scale. Both one-vehicle additions start from the original five vehicles, at Site71 only or Site04 only, available minute1; they are independent, not cumulative. No dock addition was used in these reported tests.

The budget study independently reruns10/30/60/120 limits on the same current-resource stream. All findings are conditional on this instance, restricted nested journeys and the declared policies. Internal baselines are not verified industry practice. These heuristics supply best-found feasible plans, not certified optima, external state-of-the-art superiority or financial returns. External/exact comparisons, independent demand streams, scale reruns and learning ablation remain future work.

## Authorship and licensing

Authorship is recorded in the manuscript. The group's original-code licence is undecided; see `LICENSING.txt`. Huawei benchmark material retains its MIT notice and attribution in `THIRD_PARTY_NOTICES.txt`. The upstream licence does not transfer ownership of your original framework to Huawei or license the article itself.
''')
    put('provenance/ENVIRONMENTS.txt','''NUMERICAL ENVIRONMENTS
Original manifests record Python3.11.13 and pandas3.1.0. They are preserved.
Fresh budget study used Python3.12.14/pandas3.0.1/NumPy2.3.5; full protocol is
experiments/budget/protocol_frozen.json. Original and fresh runtimes are not pooled.
The root requirements file targets the fresh numerical stack for portable replay.
Clean-install and replay results will be recorded here after executing checks.
Notebook/plotting dependencies are optional and separate; the clean numerical
check does not imply every interactive UI/plotting environment was tested.
''')
    print(json.dumps({'destination':str(DEST),'release_files':refresh_manifest(),
        'original_method_executions':len(rows),'notebook_output_blocks_cleared':blocks,
        'public_repository_created':False},indent=2))
