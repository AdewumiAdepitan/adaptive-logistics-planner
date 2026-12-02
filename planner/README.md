# Company Logistics Planner

Open **Reusable_Logistics_Planner.ipynb** in VS Code, select a Python 3.11 environment with the packages in `requirements.txt`, and run the cells in order (or Run All and answer the dialogs). Keep this entire folder together. On Windows, the normal Python installation includes the Tk dialogs; other desktop systems may require a Tk package. A remote/headless notebook can use the documented folder-path and proposal APIs instead of desktop dialogs.

## Baseline first, infrastructure only if requested

1. Choose one objective preference or **Compare all four** in the setup selector, then select the folder containing the company's **six CSV files**. See `DATA_FORMAT.md` and the blank headers in `csv_templates/`. `data/` is the Huawei example only; deliberately select it if you want that example.
2. Validate the tables and run the current operation using **conventional dispatch, same-pickup consolidation, standard reversal and adaptive search** (seeds 11, 29 and 47). All use the same data, objective settings and fixed driver policy. Save and show all results and the best feasible plan found within each selected preference. One preference has six baseline executions; all four have 24. Shared company reference scales are calibrated only once, then fixed for all preferences and infrastructure tests.
3. After the baseline finishes, answer **Would you like to test infrastructure additions?** No keeps the saved current-operation plan and runs no infrastructure optimization. Yes opens a site/quantity form. Enter only the extra docks/vehicles your company is considering. Cancelling keeps the baseline.
4. Re-optimize the entered proposal and compare it with the original baseline. The baseline executions and input snapshot are reused, not silently replaced by a new baseline. Original plans remain available if the fresh upgrade is worse. All inputs, schedules and measures are saved.

No infrastructure prices, budgets, random investment packages or synthetic congestion are used. Adding a depot/network site is outside this version; additions apply to existing sites. Vehicles have the existing common capacity. Further sites or quantities are not automatically searched, and financial return is not inferred.

## Objective

**Input units:** distances are kilometres. Releases, deadlines, handling and
vehicle availability use minutes. The raw `time` column in `travel.csv` uses
seconds and is divided by 60 by the evaluator: enter 1200 for a 20-minute trip.
Earlier instructions incorrectly described that raw column as minutes; the
conversion and historical research data have not changed.

`J = wD*D/sD + wW*W/sW + wL*L/sL`, with lower values preferred. D includes empty and loaded travel in kilometres. W is average completion minus release. L is average positive deadline overrun across **all** orders, including on-time zeros. Late-order count and driver headcount are additional reported measures, not separate objective terms.

| Preference | Distance | Fulfilment | Lateness |
|---|---:|---:|---:|
| equal | 1/3 | 1/3 | 1/3 |
| distance | .6 | .2 | .2 |
| fulfilment | .2 | .6 | .2 |
| lateness | .2 | .2 | .6 |

Default normalization is **company-specific**: conventional distance and mean fulfilment, each floored at 1, plus a fixed 240-minute lateness reference. Calibration is recorded separately from the six actual baseline executions. The resulting scales remain fixed during the optional upgrade. The article's matched 72-run matrix and separate 60-run budget experiment use **1019.4, 146.89933333333335 and 240**. The first two are simulated conventional outputs for the article's input snapshot and driver rules, not observed company history; 240 is an assumed scale, not a documented fine threshold. Earlier development experiments used 986.3 and 123.68333333333332; those values also remain in the descriptive `model_settings.json` but are not read as the workflow's normalization defaults. The workflow uses the request's explicit `normalization_scales`, or calibrates when that field is null. Use the saved request and input snapshot for the experiment being reproduced. Equal weights do not guarantee equal numerical contributions. Compare J only under the same data, scales, weights and policy.

## Fixed driver policy for every method

- Maximum **480 elapsed minutes (eight hours)** per shift, including breaks.
- Maximum duty block **240 minutes**; minimum qualifying off-duty break **30 minutes**, at facilities outside docks.
- **10-minute** incoming takeover/pretrip per shift.
- Reuse only at the same facility after at least **600 minutes off duty**.
- Drivers are initially rested. Fresh reserve drivers are assumed prepositioned at shift starts. Relocation, wages, weekly history and a staffing budget are not modeled.

These rules are enforced for conventional and consolidation as well as both search methods. The fixed-shift matching minimizes people for generated compatible shifts, not globally over every possible route and shift pattern. This is the model's company policy, not transport-law compliance certification. Editing a descriptive JSON file does not implement new driver rules.

## Dispatch policy and search scope

`optional_waiting` is v4: a job may wait for its assigned busy vehicle while another vehicle is idle. `non_idling` is v3: such waiting is excluded. Baseline and upgrade always share the selected policy. The conventional and same-pickup direct rules still follow their own dispatch mechanisms; optional waiting enables search choices, not a change of those rule definitions. Direct rules have no search forecast, so that check is labelled not applicable.

The simulator implements unique item assignment and complete delivery; fixed whole-item splits for oversized orders; connected routes; pickup precedence; carrying capacity and LIFO; release eligibility, travel and service times; dock reservations; vehicle availability and committed journeys; soft deadlines; and planning from currently known work. Decisions use a 10-minute grid and a 30-minute dock-approach allowance. Entire dispatched journeys remain committed. The search is restricted to nested pickup/delivery patterns and fixed oversized-order partitions.

Standard construction tests singleton and two-job loads and reverses fixed-membership route blocks. Adaptive insertions can change vehicle membership and group at most three jobs, removing at most two jobs per destroy move. Fifty reversal passes per start and thirty adaptive iterations per multi-job decision are the defaults; search effort is unequal. Three seeds assess variability on one demand stream, not demand robustness. None of these heuristics certifies a global optimum.

## Outputs

Every phase saves a new short-named folder in `runs/`, including:

- `request.json`, `resource_changes.csv`, `site_catalog.csv`, `effective_settings.json`: exact inputs and policy.
- `inputs/`, `upgraded_inputs/`: original and changed CSV snapshots.
- `normalization_reference.json`, when automatic calibration is used.
- `fresh_results.csv`: actual results, including whether a baseline execution was reused.
- `retained_results.csv`: complete measures for the selected original or fresh upgraded plan for each method/seed.
- `best_found_plan.json`: the lowest selected score among the evaluated runs, not a global-optimality certificate.
- `c/`, `p/`, `s/`, `a11/`, `a29/`, `a47/`: conventional, consolidation, standard and adaptive detail. `b` is baseline, `u` fresh upgrade, `k` retained plan. Each contains movements, schedule, delivery results, driver roster/activities/reuse links, journeys and available search logs.
- `manifest.json`: completion, package/model versions, original and snapshot data/source hashes, calibration effort, reused/new execution counts and forecast/execution check counts.
- `performance.png`, `.svg`, `.pdf`: figures after the notebook plot cell runs.

Fresh and retained outcomes are separate; do not combine the score of one with the distance or staffing of another. Under non-idling, the original-plan fallback with added resources unused is explicitly separate from the fresh dispatch restriction. A worse fresh result indicates a heuristic limitation, not that optional extra resources worsen a physical global optimum.

## Reproduction and programmatic use

To repeat a saved request from a new notebook session after setup:

```python
repeated = company.run_saved_request(r"FULL_PATH_TO_RUN/request.json")
```

Keep its `inputs` folder beside the JSON. Reproduction uses those data, explicit saved scales and the same requested methods. An upgrade can be repeated without the previous live baseline object; it will recompute its baseline and upgrade from the saved request. New output folders are created. Use the recorded source/dependency versions for numerical reproduction; runtime may vary with machine load.

A non-interactive company workflow:

```python
baseline = company.run_company_baseline(r"COMPANY_CSV_FOLDER")
# Stop here if no infrastructure is requested.
upgraded = company.evaluate_infrastructure(
    baseline, {"extra_docks": {1: 1}, "extra_vehicles": {2: 2}}
)
```

Both resource maps use **site: quantity**. Empty maps mean no additions. Exact factory IDs also work and are saved as stable identifiers. Headless code must deliberately call the upgrade API; there is no automatic infrastructure phase.

From this folder:

```text
python -m pip install -r requirements.txt
python planner.py --config examples/company_baseline.json --validate
python planner.py --config examples/company_baseline.json
python -m unittest discover -s tests -v
```

`--validate` checks data without optimization or calibration. The implementation uses simulation, search and fixed-shift matching, with no Gurobi license requirement. `VALIDATION.md` describes tested scenarios and validation limits.

## Comparing all four preferences

The setup selector offers Equal importance, Distance focused, Fulfilment focused, Lateness focused and Compare all four. A focused setting uses .6 for its measure and .2 for each other measure; equal uses one-third each. All four performs 24 fresh baseline executions, not just rescoring six equal-weight plans. The same data snapshot and fixed scales are shared. Changing weights may change search decisions.

The output has a separate best-plan recommendation for each preference. **Do not compare J across preferences to declare one global winner.** If infrastructure is requested, it is evaluated under all selected preferences, matched to each preference's own saved baseline. In all-four mode that means 24 new upgraded executions and 24 reused baseline records, with no recalibration. No keeps the saved recommendations for all four preferences.

Grouped runs save `best_by_preference.csv`, aggregate fresh/retained tables and a grouped request/manifest. Child folders `e`, `d`, `f`, `l` hold complete per-preference requests, schedules, checks and figures. `company.run_saved_request(...)` handles both grouped and single-preference requests. Replaying a grouped upgrade without live baseline objects rebuilds its original baselines before evaluating additions.

Programmatic all-four use: `company.run_company_baseline(data_folder, objective_preference="all")`. A headless notebook can replace the selector with `OBJECTIVE_PREFERENCE = "all"` or one supported preference key.

## Licence and research citation

The group's original software is MIT-licensed; see LICENSE and LICENSING.txt. Preserve its copyright and permission notice. For research use, please cite all three authors using CITATION.cff; academic citation is requested separately from the MIT conditions. The article and scholarly figures/text are separate works. Huawei benchmark material retains its own MIT notice in third_party/huawei/LICENSE.
