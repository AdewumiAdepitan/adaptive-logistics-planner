# Adaptive Logistics Planner

Software, benchmark data, execution results and instructions for the six-method
logistics planning workflow. Unpublished manuscripts and submission documents
are intentionally excluded from this repository.

## Run

Use Python 3.12 and keep assertions enabled.

~~~text
python -m pip install -r requirements.txt
cd planner
python reproduce_paper.py
python reproduce_paper.py --run
python analyze_paper.py
~~~

The first command in planner/ checks the saved records. The --run command
performs all 120 benchmark combinations in a new directory and compares results
and actual plans against the saved executions. Runtime can differ by machine.

For notebooks and plots, install requirements-notebook.txt from the repository
root. Open planner/Reproduce_Article.ipynb for the experiment-reproduction guide,
or planner/Reusable_Logistics_Planner.ipynb for the interactive company workflow.
These notebooks contain running instructions and code, not the manuscript.
Select the installed environment as the kernel. Gurobi is not required.

## Methods and records

The workflow compares conventional dispatch, same-pickup consolidation, matched
reversal, relocation/swap, uniform LNS and adaptive LNS. Each LNS variant uses
seeds 11,29,47: ten executions per preference and forty for all four preferences.
See planner/README.md for the model assumptions, input schemas and constraints.

planner/paper_study/ holds frozen numerical source, inputs, requests, all 120
benchmark outputs and selected decision records. The folder name is historical;
it contains computational records rather than a written report.
broader_evidence/ and planner/paper_study/broader_completion/ preserve 504 broader
executions and the matched resource comparisons. original/benchmark/ contains
the pinned raw inputs. experiments/ and source_versions/ hold earlier numerical
experiments and source snapshots.

Selected outputs expose job assignments, ordered journeys, timed service,
loads/LIFO stacks and driver schedules. The software returns best-evaluated
feasible plans, not certified global optima or financial purchase decisions.

~~~text
python tools/verify_release.py --records
python -m unittest discover -s planner/tests -v
cd planner
python -m unittest test_matched_search test_matched_controls -v
~~~

## Repository privacy

The public branch contains code, data, results and running guides only.
Manuscript PDFs, LaTeX, drafts, supplements and report-building files are excluded.
The public branch history was replaced to remove earlier manuscript versions.
If you cloned an older version, download a fresh copy rather than merging it
back into this branch.

## Authorship and licensing

The group's original software is released under the [MIT licence](LICENSE), with copyright credited to **Adewumi Augustine Adepitan, Mohammad Tashin, and Sumitro Barua**. Copies and substantial portions must retain the copyright and permission notice. MIT allows modification, redistribution and commercial use; academic citation is requested separately rather than imposed as an additional licence condition.

If you use the software in research, please cite this repository using [CITATION.cff](CITATION.cff), and cite the associated article when it is published. GitHub's “Cite this repository” feature provides citation formats from that file.

See [LICENSING.txt](LICENSING.txt) for scope. The software licence does not cover the separate article, presentation or scholarly figures/text. Huawei benchmark material retains its own MIT notice and attribution in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) and `third_party/huawei/LICENSE`.
