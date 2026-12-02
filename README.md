# Adaptive Logistics Planner

Research code and evidence for **Development of an Adaptive Optimization Framework for Delivery Routing and Capacity Planning**. This repository contains the research review snapshot; publication acceptance is not asserted.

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

Open `paper/main.pdf` and `paper/supplement.pdf`. For Overleaf, upload the separate `Article_Revision_Current.zip`, or use the files inside `paper/`, and select `main.tex`. `supplement.tex` is a separate document. Main Section8 and Supplement S8 link to this repository and its reviewed [computational snapshot](https://github.com/AdewumiAdepitan/adaptive-logistics-planner/tree/2c19d3d226346e549b55d02f180e7cd52ba83ecd) (commit `2c19d3d`). Later manuscript/documentation commits preserve that fixed numerical reference. The bibliography/editorial review is recorded in `paper/audit/phase6`; journal-specific requirements and stronger comparative experiments remain separate.

## Interpretation and limits

The original matrix uses adaptive limit30, reversal limit50, seeds11/29/47 and references1019.4km,146.89933333333335min,240min. Distance/fulfilment references are simulated conventional outputs, not historical company observations;240 is an assumed lateness scale. Both one-vehicle additions start from the original five vehicles, at Site71 only or Site04 only, available minute1; they are independent, not cumulative. No dock addition was used in these reported tests.

The budget study independently reruns10/30/60/120 limits on the same current-resource stream. All findings are conditional on this instance, restricted nested journeys and the declared policies. Internal baselines are not verified industry practice. These heuristics supply best-found feasible plans, not certified optima, external state-of-the-art superiority or financial returns. External/exact comparisons, independent demand streams, scale reruns and learning ablation remain future work.

## Authorship and licensing

The group's original software is released under the [MIT licence](LICENSE), with copyright credited to **Adewumi Augustine Adepitan, Mohammad Tashin, and Sumitro Barua**. Copies and substantial portions must retain the copyright and permission notice. MIT allows modification, redistribution and commercial use; academic citation is requested separately rather than imposed as an additional licence condition.

If you use the software in research, please cite this repository using [CITATION.cff](CITATION.cff), and cite the associated article when it is published. GitHub's “Cite this repository” feature provides citation formats from that file.

See [LICENSING.txt](LICENSING.txt) for scope. The software licence does not cover the separate article, presentation or scholarly figures/text. Huawei benchmark material retains its own MIT notice and attribution in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) and `third_party/huawei/LICENSE`.
