CURRENT ARTICLE REVISION - 2 December 2026

Continue editing this folder. Prior versions are backed up in ../writing_history.
The current Overleaf project is ../Article_Revision_Current.zip. Upload it and
select main.tex. supplement.tex builds the separate supplement. Local edits do
not automatically update Overleaf. Main16pages; supplement24pages.

PUBLIC COMPUTATIONAL MATERIALS
https://github.com/AdewumiAdepitan/adaptive-logistics-planner
Reviewed source commit:2c19d3d226346e549b55d02f180e7cd52ba83ecd
Main Section8/Supplement S8 now link to that repository and immutable snapshot.
A fresh GitHub clone passed4460 file hashes, original article-record checks and
the60-run frozen budget-record checks. The linked computational snapshot is not
a DOI, journal acceptance or claim that the latest manuscript is stored at the
same historical commit. Later manuscript-only commits preserve that reference.

COMPLETED REVIEW
- Decisions and constructed schedule quantities are distinguished. MainTable11
  shows actual original C-E queues; S5 and data/selected_decisions provide all12
  original selections,612 nonzero assignments and2280 handling actions.
- All41 distinct labelled formulation relations have code/evidence mapping.
  Corrected validators check item/job binding, inputs, schedules and driver records.
- All54 permanent tests and96 original saved-plan validations pass in the clean
  release environment. Three representative original-generation replays and one
  budget control reproduce all four metrics within4e-13; no timing match claimed.
- The original72-run matrix and separate60-run budget study remain distinct.
  No original optimization result or source manifest was overwritten. Wider-budget
  selections and204 assignments are in data/budget_experiment, not substituted
  for original resource-scenario decisions.
- Fixed scale/weight assumptions, internal comparator scope, restricted search,
  driver reserves and the partly answered investment question remain explicit.
- All23 bibliography identities/metadata checked against primary sources. The
  undated Huawei entry uses n.d.; no publication year or DOI was invented.
- Tables/figures retain fixed placement. BudgetTable5/Figure3 are in the main
  results. Both PDFs compile with no overfull boxes, undefined references or
  BibTeX warnings. See audit/layout_20261202 and audit/phase6 for current evidence.

PACKAGES AND LICENSING
Article_Revision_Current.zip is LaTeX plus article evidence, not the full solver.
Logistics_Planner_Current.zip is the current reusable planner package.
Budget_Experiment_20261201.zip is the unchanged frozen60-run archive.
The GitHub repository additionally contains all96 original method executions,
generation/current source separation, pinned raw data and portable entry points.
Two original calibrations retain settings/duration metadata, not full traces.
Original software is MIT-licensed; CITATION.cff separately requests research
citation. Huawei attribution/MIT notice are preserved. Article/presentation and
scholarly figures/text are not covered by the software licence.

SCOPE STILL OPEN
External/small-instance exact comparisons, independent demand streams,
lateness-scale reruns and adaptive-learning ablation remain proposed. The original
Python3.11 environment and timing hardware were not recreated. Interactive/plotting
setup is separate from the tested numerical environment. Journal-specific format
and author/submission requirements depend on the chosen destination. Completion
of these editorial checks is not a guarantee of publication readiness/acceptance.

Read REPRODUCTION_GUIDE.txt for commands/layout differences and
REVISION_CHECKLIST.txt for the dated audit stages and remaining research scope.
