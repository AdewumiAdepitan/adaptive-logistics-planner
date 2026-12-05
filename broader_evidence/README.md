# Additional publication validation, 4 December 2026

## Updated resource comparison

A subsequent, explicitly separate 64-run extension completes the missing
relocation/swap and uniform-LNS upgrade arms. There are now 472 unique
executions. The full matched resource comparison uses the same eight candidates
in every arm; see `capacity_extension/README.txt` and its analysis directory.
Use that full-portfolio comparison for the updated article. The original
408-request protocol, first report and all outcomes remain preserved below.

This is a separate experiment, not an overwrite of the article's original
30-iteration runs or its later 60-iteration check. Do not combine their numerical
tables without explaining the different search construction and allowance.

## Questions tested

1. Do the comparisons persist on distinct demand streams and three case sizes?
2. Does adaptive operator weighting help beyond the same moves with permanently
   uniform probabilities, and how does it compare with relocate/swap search?
3. Do entered vehicle/dock additions help under different priorities, reference
   scales and search allowances? Is dock capacity actually active?

## Initial 408-request design

`protocol.json`, `protocol_lock.json` and `trial_requests.json` were written
before any held-out optimization result. They specify 408 unique requests.
Calibration streams are 50_1, 100_1 and 300_1. Evaluation streams are 50_2,
50_3, 50_4, 100_3, 100_4, 100_5, 300_2 and 300_5. The metadata-only selection
rule excludes identical complete request records across selected streams.
These cases share one benchmark network; they are not eight independent
companies and do not establish population-wide effectiveness.
The frozen selection criterion compares full raw records, including order_ID.
A stricter subsequent audit found physical shipment details repeated under
different IDs. `analysis/input_audit.json` reports all such overlaps, including
each stream's overlap with its size-matched calibration stream. The cases were
not replaced after evaluation started. Do not call them fully independent,
shipment-disjoint samples; algorithm summaries are descriptive case comparisons.

The main comparison uses conventional dispatch, same-pickup consolidation,
bounded reversal, bounded relocate/swap, uniform LNS and adaptive LNS. The two
LNS arms have five paired seeds (11, 29, 47, 71, 101). Both use the same starting
candidates, moves, acceptance rule and random-draw API. Only selection
probabilities adapt in one arm. Construction and search forecasts count
toward the same maximum of 64 forecasts per decision. Deterministic methods
can finish earlier. Different online trajectories cause different decision
counts, so the design does **not** equate total calls or wall time. Those are
reported separately. Two execution consistency forecasts per decision are
logged outside the optimization allowance and cannot select candidates.

Four streams test separate one-vehicle additions at two sites chosen only
from training endpoint frequencies. A/B are size-specific training ranks, so
their exact physical IDs can differ between size groups; see candidate_sites.json.
Each extra vehicle has capacity 15 and is available at minute 1. All three resource arms use the same candidate set:
one reversal run and three adaptive seeds. Existing resource arms are reused
when identical; they are never counted twice as independent evidence.

Two streams also test a counterfactual one-dock-per-facility profile, followed
by either a vehicle addition or a dock addition at training site A. These are
resource treatments of the same demand, not new demand samples. An extra dock
in the original five-vehicle/six-dock 50_2 configuration is a negative control.
Search allowance 32/64/128 and lateness scale 60/240/480 sensitivity use 50_2
and 100_3, equal priority, current and vehicle-A resources, and the same
reversal/three-adaptive-seed candidate set. They do not cover all case sizes.

D/W scales come from the separate training conventional run of the same size.
They remain fixed across all resource arms. Lateness scale 240 is a numerical
assumption, not an observed company penalty or a legal threshold. Changing
that scale changes effective preferences, so scores across scales must not be
ranked directly. The LNS iteration ceiling remains 30. The new experiment
examines forecast allowance, not convergence to an optimal iteration count.

## Implementation and checks

`source/Logistics Planner` is a hash-recorded copy of the validated original
simulator. `validation_engine.py` contains the new bounded search variants;
they are not renamed historical algorithms with identical trajectories.
All methods share the same feasibility simulator and validators. A structured
copy optimization copies mutable state while reusing append-only historical
records. Training-only trajectory checks against default deepcopy pilots
compare every saved schedule, movement, driver record, decision and operator
log, as well as all objective components (`pilot/clone_equivalence.json`).
Ten tests include analytically known completion times, a genuinely binding
dock example, a required driver break, no exposure of unreleased jobs,
interruption with complete service, ablation activation and private forecast
state. Passing tests is not a proof of large-instance optimality.
The unchanged production source's 54 existing tests also pass. Its original
six-table example is included under source/Logistics Planner/data as a test
fixture; the new experiments load their own explicitly recorded inputs.

Every completed run saves actual journey assignments, routes, timed service,
item/order completions, driver shifts/reuse and selected decision queues.
For the selected capacity plans, `export_selected_decisions.py` also creates
`analysis/selected_decisions/` and an index. Each job/vehicle row is a nonzero
binary assignment x=1 (unlisted pairs are zero), with the actual journey and
pickup/delivery visit order. `load_after_action.csv` reconstructs the onboard
stack and load after each item action and checks LIFO, capacity and service
duration. Exported visit numbers start at 1; raw schedule Visit_position starts
at 0. Loads and completion times are derived states of the chosen plan, not
additional independently optimized choices. These are best-evaluated feasible
decisions, not certified globally optimal decision combinations.
`analyze_campaign.py` independently recomputes physical metrics and the score,
checks request counts, output hashes and allowances, and checks committed-plan
forecast consistency. Original production source hashes are checked too.

Dock diagnostics count arrivals when all docks already have overlapping
service reservations. Total service waiting also includes driver readiness;
it must not be described as pure dock-queue time. An active physical constraint
is not by itself proof of a positive marginal benefit from a particular dock.

More capacity enlarges the exact feasible set, but bounded heuristics can find
a worse plan after a resource change. Keep the current option if no tested
upgrade improves it. Comparisons are operational what-if assessments, without
investment prices, budgets, global location optimization, or an optimality
certificate. No claim is made that real companies use these dispatch rules.

## Reproduction

Tested numerical environment: Python 3.12.14, pandas 3.0.1, NumPy 2.3.5, Windows 11.
Install the two numerical packages using `requirements-validation.txt` in an
isolated environment; keep assertions enabled (do not use Python -O).

```
python -m unittest test_validation_engine test_independent_controls -v
python -m unittest discover -s "source/Logistics Planner/tests" -v
python run_campaign.py
python analyze_campaign.py
python export_selected_decisions.py
```

The frozen runner uses four isolated worker processes, one numerical thread
each, and a 1,200-second timeout per request. A recorded execution-only amendment
added four workers during the measured campaign using an idempotent wrapper;
all 408 numerical requests remained unchanged. The extra queue's outer wrapper
watchdog is 1,350 seconds to allow waits for a request already being executed.
The independent audit still requires every actual numerical run to finish
under 1,200 seconds. Timings span the four/eight-worker phases and are descriptive.
The original worker is restored after both queues finish. See
`execution_amendment/amendment.json` and `finished.json`.
Completed trials are not rerun or overwritten. Failed/timed-out trials remain recorded in logs. To repeat the
whole study, copy this directory to a new location and move its `runs/` and
`logs/` outputs aside before running; retain the frozen protocol and inputs.
`freeze_protocol.py` is the preparation record, not a command to overwrite the
frozen protocol. Rebuilding inputs also needs the pinned raw benchmark tree.
The package includes selected prepared inputs, the complete pinned raw benchmark
tree and recorded raw hashes. Source revision: Huawei Xingtian e4ef3a1c92d19d1d08c3ef0e2156b6fecefdbe04.

After arithmetic audits, `plot_campaign.py` makes PNG/PDF figures from the CSVs
(Matplotlib 3.11.2 used in a separate local plotting environment). The concise
report distinguishes measured findings from limitations. Retain all outcomes,
including unfavorable comparisons. No automatic publication-acceptance claim
follows from this study.
