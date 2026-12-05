# Company Logistics Planner — six-method edition

Open this entire folder in VS Code. The ordinary company notebook is
`Reusable_Logistics_Planner.ipynb`; the exact article check is
`Reproduce_Article.ipynb`. Python 3.12 is recommended to match the recorded runs.
No Gurobi licence is needed.

## Install and reproduce the article

Use an isolated Python environment and select that environment as the notebook
kernel. From this folder:

```
python -m pip install -r requirements.txt
python reproduce_paper.py
python reproduce_paper.py --run
python analyze_paper.py
```

The first check is read-only: it verifies the saved 120 executions, input/source
hashes and objective arithmetic. `--run` actually reruns all 120 combinations in
a new timestamped folder. It compares physical measures, objective, staffing and
the actual schedule/route/driver files against the saved results. Wall-clock
time can differ. A failed comparison raises an error. Keep assertions enabled;
do not use Python -O. The numerical-only dependency file is requirements-core.txt.
The full rerun can take several minutes, depending on the computer.

`paper_study/analysis` holds full-precision tables and all 12 selected decision
combinations. `paper_study/results` holds every method/seed execution, not only
winners. `paper_study/source` is the numerical source frozen for these runs.
The verifier also checks that the ordinary notebook's numerical source matches
that frozen source. Later UI documentation corrections do not change this source.

## Use your own company data

Run `Reusable_Logistics_Planner.ipynb` in order. Select one priority or all four,
then choose the folder containing the six CSV files in DATA_FORMAT.md. `data/`
is the Huawei example only; csv_templates contains blank headers.

The baseline compares six method variants: conventional dispatch, same-pickup
consolidation, matched reversal, relocation/swap, uniform LNS and adaptive LNS.
Each LNS variant uses seeds 11, 29 and 47. That is ten executions per preference,
or forty for all four. The program then asks whether to test proposed dock or
vehicle additions at existing sites. No keeps the baseline; Yes evaluates only
the additions you enter. Original results remain available if the new search
does worse. Separate proposals start from the original baseline.

All four search methods use the same initial candidates and at most 64 complete
known-work forecasts per decision, including construction. Cached scores are
reused. Both LNS variants have a 30-iteration ceiling; deterministic search has
at most 50 passes. These are limits, not proofs of convergence. Different online
states can cause different total calls and runtime. The two direct reference
rules do not perform this search. `matched_search.py` contains the added methods;
`company_workflow.py` selects them through planner.py. Historical saved requests
without search_variant retain the old algorithm explicitly for compatibility.

## Objective, data and assumptions

J = wD*D/Dref + wW*W/Wref + wL*L/Lref; smaller is preferred within one preference.
D is total kilometres, W is mean order completion minus release in minutes,
and L is mean positive deadline overrun across every order, including zeros.
Equal coefficients are 1/3 each; each focused preference uses .6 for its measure
and .2 for the others. Scores from different preferences are not ranked together.

New company scales are calibrated from its simulated conventional baseline,
with D/W floored at 1 and an assumed lateness scale of 240 minutes. They stay
fixed across preferences and upgrades. The article's original case gives
Dref=1019.4 km and Wref=146.89933333333332 minutes; these are simulated outputs,
not historical company observations. Lref=240 is not a verified fine threshold.
Raw travel.csv time uses seconds, divided by 60 on import; other times use minutes.

All methods share capacity, complete service, release, LIFO, connected nested
journeys, shared docks, fleet commitments and driver checks. The driver policy
is an assumed company policy: 480-minute elapsed shifts, at most 240 duty minutes
before a qualifying 30-minute break, a 10-minute incoming takeover, and 600-minute
same-site rest before driver reuse. Initial/rested reserve drivers are assumed.
Headcount is minimized only for the generated fixed shifts. The software returns
best-evaluated feasible plans, not certified global optima or financial returns.
No claim is made that real companies use our reference dispatch rules.

## Main study and broader evidence

The main study reruns all methods under all four preferences for the original
50-order case and two separate one-vehicle additions: Site71 or Site04, available
at minute 1. All 120 runs use the same bounded-search implementation and settings.
Earlier four-method experiments remain preserved outside this live folder.
Broader benchmark studies use the same numerical search adapter, but have their
own recorded cases, calibrated scales and seed schedules. They are additional
case evidence, not independent companies. Do not pool their objective values.

## Checks and attribution

```
python -m unittest discover -s tests -v
python -m unittest test_matched_search test_matched_controls -v
```

Tests cover driver boundaries, forecast continuation, private forecast state,
binding docks, breaks, full item service, unit conversion, saved-request replay,
uniform probabilities and adaptive activation. Passing tests is not a proof of
large-instance optimality. AI assisted development and writing; the authors are
responsible for the submitted code, results and interpretation.

Original group software is MIT-licensed. Preserve LICENSE and LICENSING.txt.
Research citation is requested through CITATION.cff, separately from the MIT
conditions. Huawei material retains third_party/huawei/LICENSE. Article text
and scholarly figures are separately licensed. Public GitHub updates must be
released explicitly; a local edit does not automatically update the website.

To regenerate the four main scientific figures from the saved CSVs, run python plot_paper.py with Matplotlib installed.

The model_settings.json normalization annotation is a retained legacy development value; actual current scales are in each request/effective-settings file and paper_study/protocol.json.
The broader six-family tables can be rebuilt with python complete_broader.py --analyze; python export_broader_decisions.py regenerates all 24 selected broader decision records.
