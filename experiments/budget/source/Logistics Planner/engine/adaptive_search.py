"""Online adaptive destroy/repair search using the verified v2 fleet engine.

Run with %run -i adaptive_search.py from the existing notebook.
Three fixed random seeds are reported separately, rather than hiding variability.
"""
from pathlib import Path
import ast
import random
import math
import time
import json
from copy import deepcopy
import pandas as pd

# Load reusable definitions only; do not rerun or overwrite v2 experiments.
_engine_path = Path(__file__).resolve().with_name("standard_reversal_search_v2.py")
_tree = ast.parse(_engine_path.read_text(encoding="utf-8"))
_definitions = []
for _node in _tree.body:
    if (isinstance(_node, ast.Expr) and isinstance(_node.value, ast.Call)
            and isinstance(_node.value.func, ast.Name)
            and _node.value.func.id == "print"):
        break
    _definitions.append(_node)
exec(compile(ast.Module(body=_definitions, type_ignores=[]),
             str(_engine_path), "exec"), globals())

ADAPTIVE_SEEDS = [11, 29, 47]
ADAPTIVE_ITERATIONS = 30
ADAPTIVE_MAX_GROUP = 3
ADAPTIVE_REACTION = 0.2
ADAPTIVE_SEGMENT = 5
ADAPTIVE_TEMPERATURE = 0.002
ADAPTIVE_COOLING = 0.95


def adaptive_flat(plan):
    return [j for route in plan.values() for group in route for j in group]


def adaptive_remove(plan, ids):
    return {vid: [tuple(j for j in group if j not in ids)
                   for group in route if any(j not in ids for j in group)]
            for vid, route in plan.items()}


def adaptive_insertions(plan, jid):
    # Move a complete transport job, preserving its original indivisible items.
    # Try every vehicle, every journey position, and every loading position
    # inside feasible existing groups. Deliveries are rebuilt in LIFO order.
    demand = V2_JOBS[jid]["Demand"]
    for vid in sorted(plan):
        if demand > V2_CAPACITY[vid] + 1e-8:
            continue
        route = plan[vid]
        for position in range(len(route) + 1):
            alternative = {v: list(q) for v, q in plan.items()}
            alternative[vid].insert(position, (jid,))
            yield alternative
        for position, group in enumerate(route):
            if len(group) >= ADAPTIVE_MAX_GROUP:
                continue
            if demand + sum(V2_JOBS[j]["Demand"] for j in group) > V2_CAPACITY[vid] + 1e-8:
                continue
            for loading_position in range(len(group) + 1):
                alternative = {v: list(q) for v, q in plan.items()}
                alternative[vid][position] = (
                    group[:loading_position] + (jid,) + group[loading_position:])
                yield alternative


class AdaptivePlanner:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.seed = seed
        self.destroy_weights = {o: 1.0 for o in ("random", "related", "removal_gain")}
        self.repair_weights = {o: 1.0 for o in ("greedy", "regret")}
        self.rewards, self.uses = {}, {}
        self.log, self.decisions = [], []
        self.evaluations = 0
        self.trials = 0

    def select(self, weights):
        names = list(weights)
        return self.rng.choices(names, weights=[weights[n] for n in names], k=1)[0]

    def update(self, destroy, repair, reward):
        for label in ("destroy:" + destroy, "repair:" + repair):
            self.rewards[label] = self.rewards.get(label, 0.0) + reward
            self.uses[label] = self.uses.get(label, 0) + 1
        self.trials += 1
        if self.trials % ADAPTIVE_SEGMENT == 0:
            for prefix, weights in [("destroy:", self.destroy_weights),
                                    ("repair:", self.repair_weights)]:
                for name in weights:
                    label = prefix + name
                    if self.uses.get(label, 0):
                        mean = self.rewards[label] / self.uses[label]
                        weights[name] = max(0.1, (1 - ADAPTIVE_REACTION)
                            * weights[name] + ADAPTIVE_REACTION * mean)
            self.rewards, self.uses = {}, {}

    def choose(self, snapshot):
        # Same construction and reversal seed as the standard comparator.
        plan, standard_record = v2_choose(snapshot, return_plan=True)
        expected = {j["Job_ID"] for j in snapshot.eligible()}
        cache = {}

        def score(candidate):
            # Match the existing non-idling dispatch rule: do not move all
            # available work onto busy vehicles while an idle vehicle waits.
            if not any(candidate[v] for v in snapshot.idle()):
                return float("inf")
            key = tuple((v, tuple(candidate[v])) for v in sorted(candidate))
            if key not in cache:
                assigned = adaptive_flat(candidate)
                assert len(assigned) == len(set(assigned))
                assert set(assigned) == expected
                forecast, _ = v2_rollout(snapshot, queues=candidate)
                cache[key] = forecast.measures()["Objective_score"]
                self.evaluations += 1
            return cache[key]

        current = deepcopy(plan)
        current_score = score(current)
        best, best_score = deepcopy(current), current_score
        initial_score = best_score
        improvements = 0
        # With one pending job, v2 construction already enumerated every
        # vehicle assignment. Avoid repeating that identical search.
        iterations = ADAPTIVE_ITERATIONS if len(expected) > 1 else 0
        for iteration in range(iterations):
            destroy = self.select(self.destroy_weights)
            repair = self.select(self.repair_weights)
            ids = sorted(expected)
            owners = {j: vid for vid, route in current.items()
                      for group in route for j in group}
            number = self.rng.randint(1, min(2, len(ids)))
            if destroy == "random":
                removed = self.rng.sample(ids, number)
            elif destroy == "related":
                anchor = self.rng.choice(ids)
                a = V2_JOBS[anchor]
                removed = sorted(ids, key=lambda j: (
                    j != anchor,
                    V2_JOBS[j]["Pickup_ID"] != a["Pickup_ID"],
                    V2_JOBS[j]["Delivery_ID"] != a["Delivery_ID"],
                    abs(V2_JOBS[j]["Deadline_minutes"] - a["Deadline_minutes"]), j))[:number]
            else:
                # Rank the estimated benefit of moving each job to a feasible
                # alternative. All scoring uses COMPLETE provisional plans.
                gains = []
                for jid in ids:
                    partial = adaptive_remove(current, {jid})
                    value = min(score(p) for p in adaptive_insertions(partial, jid))
                    gains.append((value, jid))
                removed = [jid for value, jid in sorted(gains)[:number]]

            partial = adaptive_remove(current, set(removed))
            remaining = sorted(removed)
            while remaining:
                choices = []
                for jid in remaining:
                    insertion_options = []
                    for insertion in adaptive_insertions(partial, jid):
                        provisional = deepcopy(insertion)
                        # Complete the other removed jobs at their original
                        # vehicles' queue ends, so scores never omit orders.
                        for other in remaining:
                            if other != jid:
                                provisional[owners[other]].append((other,))
                        insertion_options.append((score(provisional), insertion))
                    insertion_options.sort(key=lambda r: r[0])
                    first = insertion_options[0]
                    regret = (insertion_options[1][0] - first[0]
                              if len(insertion_options) > 1 else float("inf"))
                    choices.append((jid, first[0], regret, first[1]))
                if repair == "greedy":
                    selected = min(choices, key=lambda r: (r[1], r[0]))
                else:
                    selected = min(choices, key=lambda r: (-r[2], r[1], r[0]))
                partial = selected[3]
                remaining.remove(selected[0])

            candidate_score = score(partial)
            delta = candidate_score - current_score
            temperature = ADAPTIVE_TEMPERATURE * ADAPTIVE_COOLING ** iteration
            accepted = delta <= V2_TOL or self.rng.random() < math.exp(
                -delta / max(temperature, 1e-12))
            new_best = candidate_score < best_score - V2_TOL
            reward = 5.0 if new_best else (2.0 if delta < -V2_TOL
                                          else (0.5 if accepted else 0.0))
            if accepted:
                current, current_score = deepcopy(partial), candidate_score
            if new_best:
                best, best_score = deepcopy(partial), candidate_score
                improvements += 1
            self.update(destroy, repair, reward)
            self.log.append({"Run_seed": self.seed, "Decision_minutes": snapshot.now,
                "Iteration": iteration + 1, "Destroy": destroy, "Repair": repair,
                "Removed_jobs": json.dumps(removed), "Candidate_score": candidate_score,
                "Accepted": accepted, "New_best": new_best,
                "Best_forecast_score": best_score, "Temperature": temperature,
                "Destroy_weights": json.dumps(self.destroy_weights),
                "Repair_weights": json.dumps(self.repair_weights)})

        assert best_score <= initial_score + V2_TOL
        available = sorted(v for v in snapshot.idle() if best[v])
        assert available
        vid = available[0]
        self.decisions.append({"Run_seed": self.seed, "Decision_minutes": snapshot.now,
            "Vehicle_ID": vid, "Eligible_jobs": len(expected),
            "Standard_forecast_score": initial_score,
            "Adaptive_forecast_score": best_score, "Improving_moves": improvements,
            "Selected_jobs": json.dumps(best[vid][0]),
            "Unique_forecasts": len(cache)})
        return vid, best[vid][0]


def run_adaptive(seed):
    sim, planner = V2Fleet(), AdaptivePlanner(seed)
    while True:
        sim.process()
        if sim.done():
            result = sim.result()
            v2_validate(result)
            return result, planner
        while sim.eligible() and sim.idle():
            vid, ids = planner.choose(sim.known_copy())
            sim.dispatch(vid, ids)
        sim.advance()


adaptive_folder = Path(save_folder) / "adaptive_search"
adaptive_folder.mkdir(parents=True, exist_ok=True)
adaptive_results, adaptive_planners, _adaptive_rows = {}, {}, []
print("Running adaptive search: three fixed seeds. Earlier results are preserved.",
      flush=True)
_adaptive_start = time.perf_counter()
for _seed in ADAPTIVE_SEEDS:
    _run_start = time.perf_counter()
    _result, _planner = run_adaptive(_seed)
    adaptive_results[_seed], adaptive_planners[_seed] = _result, _planner
    _elapsed = time.perf_counter() - _run_start
    _row = {"Run_seed": _seed, **_result["Metrics"],
            "Late_orders": int((_result["Order_results"]["Lateness_minutes"] > 1e-8).sum()),
            "Runtime_seconds": _elapsed, "Unique_adaptive_forecasts": _planner.evaluations,
            "Improving_moves": sum(r["Improving_moves"] for r in _planner.decisions)}
    _adaptive_rows.append(_row)
    _out = adaptive_folder / f"seed_{_seed}"
    _out.mkdir(exist_ok=True)
    for _key, _name in [("Order_results", "order_results.csv"),
            ("Schedule", "visit_schedule.csv"), ("Movements", "vehicle_movements.csv"),
            ("Item_completions", "item_completions.csv")]:
        _result[_key].to_csv(_out / _name, index=False)
    pd.DataFrame(_planner.log).to_csv(_out / "operator_log.csv", index=False)
    pd.DataFrame(_planner.decisions).to_csv(_out / "decision_log.csv", index=False)
    with (_out / "journeys.json").open("w", encoding="utf-8") as _f:
        json.dump(_result["Journeys"], _f, indent=2, default=str)
    print(f"Seed {_seed}: objective {_row['Objective_score']:.6f}, "
          f"distance {_row['Total_distance_km']:.1f} km; {_elapsed:.1f} seconds.", flush=True)

adaptive_run_summary = pd.DataFrame(_adaptive_rows).set_index("Run_seed")
adaptive_run_summary.to_csv(adaptive_folder / "run_summary.csv")
_comparison = {"Conventional baseline": journey_baseline["Metrics"],
               "Same-pickup consolidation": pair_result["Metrics"]}
if "v2_srs_result" in globals():
    _comparison["Standard reversal v2"] = v2_srs_result["Metrics"]
else:
    _standard_path = Path(save_folder) / "standard_reversal_search_v2/performance_comparison.csv"
    if _standard_path.exists():
        _saved = pd.read_csv(_standard_path, index_col=0)
        _comparison["Standard reversal v2"] = _saved.loc[
            "Fleet standard reversal v2", list(journey_baseline["Metrics"])].to_dict()
for _seed, _result in adaptive_results.items():
    _comparison[f"Adaptive seed {_seed}"] = _result["Metrics"]
adaptive_comparison = pd.DataFrame(_comparison).T
adaptive_comparison.to_csv(adaptive_folder / "performance_comparison.csv", index_label="Method")
print("Comparison (lower objective is better):")
display(adaptive_comparison.round(6))
print("Repeated-run summary:")
display(adaptive_run_summary.round(6))
adaptive_statistics = adaptive_run_summary.agg(["mean", "std", "min", "median", "max"])
adaptive_statistics.to_csv(adaptive_folder / "repeat_statistics.csv")
with (adaptive_folder / "settings.json").open("w", encoding="utf-8") as _f:
    json.dump({"method": "Online adaptive destroy/repair with fleet forecasts",
        "seeds": ADAPTIVE_SEEDS, "iterations_per_decision": ADAPTIVE_ITERATIONS,
        "max_combined_jobs": ADAPTIVE_MAX_GROUP,
        "destroy": ["random", "related", "removal_gain"],
        "repair": ["greedy", "completion-based regret-2"],
        "reaction": ADAPTIVE_REACTION, "update_segment": ADAPTIVE_SEGMENT,
        "rewards": {"new_best": 5, "improved_current": 2, "accepted": 0.5},
        "initial_temperature": ADAPTIVE_TEMPERATURE, "cooling": ADAPTIVE_COOLING,
        "initial_plan": "Same construction and reversals as standard v2",
        "weights": [w_D, w_W, w_L], "scales": [D_ref, W_ref, L_scale],
        "information": "Released jobs and already committed work only",
        "scope": "Whole-job reassignment, regrouping, and order; fixed item splits",
        "runtime_scope": "Includes v2 initialization, adaptive search and validation",
        "limitations": "Three-seed experiment; fixed main weights; no optimality claim"},
        _f, indent=2)
print("All runs passed delivery, release, loading, continuity, dock and objective checks.")
print("Saved in:", adaptive_folder.resolve())
print(f"Total runtime: {time.perf_counter() - _adaptive_start:.1f} seconds.")
