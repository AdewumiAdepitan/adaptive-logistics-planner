FULL MATCHED RESOURCE COMPARISON

Why this extension exists
The initial study compared relocation/swap and uniform LNS under current
resources but used reversal and three adaptive seeds in its resource arms.
This extension adds the missing comparator runs for the two vehicle proposals,
so the stronger benchmark is present in every resource arm.

The extension was specified after the initial analysis and before its own
outcomes. It is not represented as independent confirmation or as part of the
original prospectively frozen408 requests. No original result was removed.

Design
Four streams:50_2,50_3,100_3,300_2; equal and lateness priorities; current fleet
and independent additions at training ranks1/2. Each resource arm has reversal,
relocation/swap, uniform LNS seeds11/29/47 and adaptive LNS seeds11/29/47: eight
candidates per arm,192 candidates overall.128 identical earlier executions
are reused and64 new executions complete the comparison. Total unique runs
across the original validation and this extension:472.

Demand, sites, capacities, availability, scores, references, numerical engine,
search operations, per-decision limit64 and LNS ceiling30 remain unchanged.
The frozen protocol and requests are in this directory. Each new request is
attempted once with four workers, one numerical thread each and a1200-second
timeout. All64 new requests completed and passed independent audits.

Results
15 of16 entered vehicle comparisons improve the best-evaluated score. The
full-pool score changes range from -2.23% to26.78%. Among24 selections there
are11 adaptive,9 relocation/swap and4 uniform-LNS choices. Some methods tie;
deterministic method/seed rules resolve numerical ties within1e-9.

For100_3/equal, the earlier reversal/adaptive pool favors rank2 (J0.363706)
over rank1 (0.364696). The complete matched pool favors rank1 (0.352769)
over rank2 (0.355815). The input proposals and objective are unchanged. This
is a conditional ordering of two entered proposals, not a globally optimal
facility choice or a financial investment recommendation.

Reproduction, from the parent experiment directory
python run_capacity_extension.py
python analyze_capacity_extension.py
python plot_capacity_extension.py
python export_capacity_extension.py

The runner preserves completed requests. analysis/all_matched_capacity_runs.csv
contains all192 candidates; capacity_effects.csv contains the eight paired
stream/priority summaries. selected_decision_index.csv locates the24 actual
selections. Their folders contain nonzero job/vehicle assignments, ordered
journeys, action loads/stacks, dock schedules, movements, item/order outcomes,
driver shifts and reuse links. Unlisted job/vehicle assignments are zero.

The source adapter and validated simulator are the same versions as in the
original408-run study. Analysis/export/manuscript utilities added later do not
change its numerical source. The original public GitHub snapshot predates this
extension; this accompanying archive supplies the later code and records.
The manuscript-integration utility assumes the original local article layout;
it is not needed to reproduce the numerical experiments.

Shared-network/recurring-shipment, fixed-position, deterministic-policy,
assumed-score and no-economic-cost limitations continue to apply. Broader
publication claims require those limitations to be retained.
