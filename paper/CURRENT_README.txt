CURRENT ARTICLE REVISION - 2 December 2026

Continue editing this folder. Earlier revisions are retained as backups under
../writing_history. The current downloadable project is ../Article_Revision_Current.zip.
Overleaf is a separate copy: upload the updated project/files to apply these edits.

Current completed work
1. Clarified decision variables, plan representation, fixed inputs, constructed
   schedule quantities and experimental settings.
2. Addressed the professor's clarification by reporting selected decision values:
   the main article's decision-combination table shows complete vehicle job queues for
   the original-fleet equal-coefficient selection; Supplement S5 gives all twelve
   selected preference/resource cases, job identifiers and facility keys.
3. data/selected_decisions contains complete job assignments, route/visit/action
   schedules and driver records, plus unchanged archived execution files.

Verification scope
The records were extracted from existing selected executions. There are 51 jobs
covering 50 orders and 95 items per selection, 612 nonzero job assignments across
the twelve selections, and 2,280 handling actions. Metric reconstruction agrees
with the original saved scores and physical measures to numerical precision.
These original decision records were extracted without rerunning routing. They
do not prove optimality. The subsequent equation review and fresh budget study
are separate steps, documented below.

Build main.tex for the article and supplement.tex for the separate supplement.
The packaged PDFs are the compiled versions. The numerical result tables from
the earlier article remain unchanged; Table 11 reports the corresponding plan.

Audit phase 1's original findings are retained in audit/phase1/REPORT.txt.
The job/item binding gap has now been corrected in the active Logistics Planner.
Additional schedule, input-travel, dock and driver-record checks were added.
See audit/phase1/FIX_REPORT.txt for current evidence and remaining audit scope.
Archived numerical outputs and their original source manifests remain unchanged.
The updated validation code deliberately has different source fingerprints.
The equation-to-code review is now indexed for all 41 distinct formulation labels
in audit/phase2/equation_traceability.csv. See audit/phase2/REPORT.txt for corrected
travel-unit instructions, strengthened order/shift report checks, restrictions,
54 passing permanent tests and 72/72 archived executions revalidated.
The existing experimental evidence is now reviewed in audit/phase3/REPORT.txt.
Supplement S6 adds fixed-plan lateness rescoring and iteration-log diagnostics.
All 72 scores reconstruct and all 45,360 multi-job iteration records were checked.
That phase3 analysis was read-only. Its prospective protocol is retained unchanged;
the budget portion was then executed as a separate experiment described below.

The fresh iteration-budget study is completed (protocol Part A).
audit/phase4/REPORT.txt and evidence.json record 60 new current-case runs,
revalidated saved plans, unchanged source/input hashes and matched controls.
Supplement S7 contains Table S17 and Figure S1. After the fixed-placement update,
the main article has16pages and the supplement22. Main Table5 and Figure3 now
present the budget results in Section7.3; main Table11 gives original selected queues.
The original30-budget results remain identified separately. Data summaries and
204 selected nonzero assignments are in data/budget_experiment. All raw60 plans,
frozen source/inputs and portable checks are in ../Budget_Experiment_20261201.zip.
Scale reruns, external benchmark/ablation and broader instance studies are still
proposed. The appendix/evidence reconciliation is now completed for the current
recorded claims; Section S8 and REPRODUCTION_GUIDE.txt provide the reviewer route.
The current main paper remains16pages; the expanded supplement is24pages.
audit/phase5 records72 original manuscript rows matched to saved records,
all original weighted scores reconstructed,612 original and204 fresh selected
assignments checked, and11 original generation files recovered with matching
hashes. The17 previously audited implementation/test files remain unchanged.
The planner README now distinguishes the article's1019.4/146.899333 references
from older development settings. No numerical routing source or result changed.
Next: complete historical-run packaging, clean-environment checks, third-party
data/reference/licence review and the public repository/release preparation.
See REVISION_CHECKLIST.txt for the remaining experimental and publication work.

LATEX ENTRY POINT: upload Article_Revision_Current.zip to Overleaf, choose main.tex
and compile. START_HERE_LATEX.txt explains the files and fixed [H] layout. The
separate Budget_Experiment_20261201.zip contains code/data, not the LaTeX project.
See audit/layout_20261202 for the latest placement and compiled-page checks.
