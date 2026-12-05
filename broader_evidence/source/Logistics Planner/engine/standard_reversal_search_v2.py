"""Rolling-horizon fleet reversal search. Run with %run -i in the notebook.

Preserves v1 and earlier results. No future orders are supplied to forecasts.
Reversals reorder unstarted journeys on one vehicle, or reorder pickup job
blocks within one nested journey (deliveries are rebuilt in LIFO order).
Load groups and vehicle assignments remain fixed. Only the next journey is committed; all other
work can be replanned. This is a deterministic local search, not adaptive search.
"""
from copy import deepcopy
from pathlib import Path
from functools import lru_cache
import heapq
import json
import math
import time
from itertools import combinations
import pandas as pd
from collections import Counter

_need = ["baseline_jobs", "baseline_job_lookup", "initial_vehicle_states",
         "factory_lookup", "vehicle_lookup", "item_lookup", "items",
         "get_travel", "make_nested_job_visits", "check_vehicle_loading",
         "conventional_policy", "same_pickup_pair_policy", "journey_baseline",
         "pair_result", "DECISION_INTERVAL_MINUTES", "DOCK_APPROACH_MINUTES",
         "D_ref", "W_ref", "L_scale", "w_D", "w_W", "w_L", "save_folder",
         "calculate_combined_objective", "summarize_order_completions",
         "get_item_completions"]
_missing = [name for name in _need if name not in globals()]
if _missing:
    raise RuntimeError("Run earlier notebook cells first. Missing: "
                       + ", ".join(_missing))

V2_TOL = 1e-9
V2_MAX_PASSES = 50
V2_INTERVAL = float(DECISION_INTERVAL_MINUTES)
V2_N = int(items["Order_ID"].nunique())
V2_ITEMS = item_lookup.to_dict("index")
V2_JOBS = {j["Job_ID"]: deepcopy(j) for j in baseline_jobs}
V2_ORDER_ITEMS = {oid: set(g["Item_ID"])
                  for oid, g in items.groupby("Order_ID")}
V2_CAPACITY = vehicle_lookup["capacity"].astype(float).to_dict()
V2_SEEDS = ("conventional", "same_pickup")


def v2_objective(distance, fulfilment, lateness):
    return (w_D * distance / D_ref + w_W * fulfilment / W_ref
            + w_L * lateness / L_scale)


@lru_cache(maxsize=None)
def v2_leg(origin, destination):
    leg = get_travel(origin, destination)
    return float(leg["Distance_km"]), float(leg["Travel_minutes"])


@lru_cache(maxsize=None)
def v2_route(job_ids, vehicle_id):
    visits = make_nested_job_visits(list(job_ids))
    check_vehicle_loading(visits, vehicle_id)
    prepared = []
    for visit in visits:
        clock = float(DOCK_APPROACH_MINUTES)
        offsets = []
        for item_id in visit["Unload_items"]:
            clock += float(V2_ITEMS[item_id]["Unloading_minutes"])
            offsets.append((item_id, clock))
        clock += sum(float(V2_ITEMS[i]["Loading_minutes"])
                     for i in visit["Load_items"])
        prepared.append((visit["Factory_ID"], clock, tuple(offsets)))
    return visits, tuple(prepared)


class V2Fleet:
    def __init__(self):
        self.now = 0.0
        self.jobs = {jid: {**deepcopy(job), "Status": "Pending"}
                     for jid, job in V2_JOBS.items()}
        self.states = {
            row.Vehicle_ID: {"Factory_ID": row.Initial_factory_ID,
                            "Available_minutes": float(row.Available_minutes),
                            "Status": "Idle"}
            for row in initial_vehicle_states.itertuples()}
        self.docks = {fid: [0.0] * int(row["port_num"])
                      for fid, row in factory_lookup.iterrows()}
        self.events, self.journeys = [], {}
        self.movements, self.schedule, self.completions = [], [], []

    def known_copy(self):
        # Drop unreleased, unassigned work before exposing state to search.
        clone = deepcopy(self)
        clone.jobs = {jid: job for jid, job in clone.jobs.items()
                      if job["Status"] != "Pending"
                      or job["Eligible_minutes"] <= clone.now + 1e-8}
        return clone

    def eligible(self):
        return [j for j in self.jobs.values() if j["Status"] == "Pending"
                and j["Eligible_minutes"] <= self.now + 1e-8]

    def idle(self):
        return {vid: state for vid, state in self.states.items()
                if state["Status"] == "Idle"
                and state["Available_minutes"] <= self.now + 1e-8}

    def done(self):
        return all(j["Status"] == "Completed" for j in self.jobs.values())

    def leg(self, journey_id, position, origin, departure):
        journey = self.journeys[journey_id]
        _, route = v2_route(tuple(journey["Job_IDs"]), journey["Vehicle_ID"])
        destination = route[position][0]
        distance, duration = v2_leg(origin, destination)
        arrival = departure + duration
        self.movements.append({
            "Journey_ID": journey_id, "Vehicle_ID": journey["Vehicle_ID"],
            "From_factory_ID": origin, "To_factory_ID": destination,
            "Departure_minutes": departure, "Arrival_minutes": arrival,
            "Distance_km": distance})
        heapq.heappush(self.events, (arrival, journey["Vehicle_ID"],
                                   "Arrival", journey_id, position))

    def process(self):
        while self.events and self.events[0][0] <= self.now + 1e-8:
            event_time, vid, kind, jid, position = heapq.heappop(self.events)
            journey = self.journeys[jid]
            _, route = v2_route(tuple(journey["Job_IDs"]), vid)
            factory, occupancy, offsets = route[position]
            if kind == "Arrival":
                docks = self.docks[factory]
                index = min(range(len(docks)), key=lambda i: docks[i])
                start = max(event_time, docks[index])
                finish = start + occupancy
                docks[index] = finish
                self.schedule.append({
                    "Journey_ID": jid, "Vehicle_ID": vid,
                    "Visit_position": position, "Factory_ID": factory,
                    "Dock_number": index + 1, "Arrival_minutes": event_time,
                    "Dock_start_minutes": start, "Dock_free_minutes": finish,
                    "Waiting_minutes": start - event_time})
                for item_id, offset in offsets:
                    self.completions.append({
                        "Journey_ID": jid, "Vehicle_ID": vid,
                        "Item_ID": item_id,
                        "Order_ID": V2_ITEMS[item_id]["Order_ID"],
                        "Completion_minutes": start + offset})
                heapq.heappush(self.events, (finish, vid, "Service_finished",
                                            jid, position))
            else:
                if position + 1 < len(route):
                    self.leg(jid, position + 1, factory, event_time)
                else:
                    self.states[vid].update({"Factory_ID": factory,
                        "Available_minutes": event_time, "Status": "Idle"})
                    for job_id in journey["Job_IDs"]:
                        self.jobs[job_id]["Status"] = "Completed"

    def dispatch(self, vehicle_id, job_ids):
        job_ids = tuple(job_ids)
        assert vehicle_id in self.idle()
        assert job_ids and len(job_ids) == len(set(job_ids))
        for job_id in job_ids:
            job = self.jobs[job_id]
            assert job["Status"] == "Pending"
            assert job["Eligible_minutes"] <= self.now + 1e-8
        visits, _ = v2_route(job_ids, vehicle_id)
        jid = f"journey_{len(self.journeys) + 1:04d}"
        self.journeys[jid] = {"Vehicle_ID": vehicle_id,
            "Job_IDs": list(job_ids), "Visits": deepcopy(visits),
            "Dispatch_minutes": self.now}
        for job_id in job_ids:
            self.jobs[job_id]["Status"] = "Assigned"
        self.states[vehicle_id]["Status"] = "Busy"
        self.leg(jid, 0, self.states[vehicle_id]["Factory_ID"], self.now)

    def advance(self):
        # Jump to the next decision tick that can change available work.
        future = [e[0] for e in self.events]
        future.extend(j["Eligible_minutes"] for j in self.jobs.values()
                      if j["Status"] == "Pending"
                      and j["Eligible_minutes"] > self.now + 1e-8)
        if not future:
            raise RuntimeError("No next event despite unfinished work.")
        self.now = max(self.now + V2_INTERVAL,
                       math.ceil((min(future) - 1e-8) / V2_INTERVAL)
                       * V2_INTERVAL)

    def order_rows(self):
        by_order = {}
        for row in self.completions:
            by_order.setdefault(row["Order_ID"], []).append(row)
        rows = []
        for oid, group in by_order.items():
            ids = [r["Item_ID"] for r in group]
            assert len(ids) == len(set(ids))
            assert set(ids) == V2_ORDER_ITEMS[oid], "Incomplete order in forecast"
            completion = max(r["Completion_minutes"] for r in group)
            example = V2_ITEMS[ids[0]]
            release = float(example["Release_minutes"])
            deadline = float(example["Deadline_minutes"])
            rows.append({"Order_ID": oid, "Items_delivered": len(ids),
                "Release_minutes": release, "Deadline_minutes": deadline,
                "Completion_minutes": completion,
                "Fulfilment_minutes": completion - release,
                "Lateness_minutes": max(0.0, completion - deadline)})
        return rows

    def measures(self):
        assert self.done()
        rows = self.order_rows()
        distance = sum(r["Distance_km"] for r in self.movements)
        fulfilment = sum(r["Fulfilment_minutes"] for r in rows) / V2_N
        lateness = sum(r["Lateness_minutes"] for r in rows) / V2_N
        return {"Total_distance_km": distance,
                "Mean_fulfilment_minutes": fulfilment,
                "Mean_lateness_minutes": lateness,
                "Objective_score": v2_objective(distance, fulfilment, lateness)}

    def result(self):
        return {"Metrics": self.measures(), "Journeys": self.journeys,
                "Order_results": pd.DataFrame(self.order_rows()),
                "Schedule": pd.DataFrame(self.schedule),
                "Movements": pd.DataFrame(self.movements),
                "Item_completions": pd.DataFrame(self.completions)}


def v2_rollout(snapshot, seed=None, queues=None, first=None):
    """Finish all KNOWN work, honoring all already committed movements."""
    sim = deepcopy(snapshot)
    planned = {vid: [] for vid in sim.states}
    queues = deepcopy(queues) if queues is not None else None
    if first is not None:
        vid, ids = first
        sim.dispatch(vid, ids)
        planned[vid].append(tuple(ids))
    while True:
        sim.process()
        if sim.done():
            return sim, planned
        while sim.eligible() and sim.idle():
            if queues is None:
                rule = (conventional_policy if seed == "conventional"
                        else same_pickup_pair_policy)
                choice = rule(sim.eligible(), sim.idle())
                assert choice is not None
                vid = choice["Vehicle_ID"]
                ids = choice.get("Job_IDs", [choice.get("Job_ID")])
            else:
                available = sorted(vid for vid in sim.idle() if queues[vid])
                if not available:
                    break
                vid = available[0]
                ids = queues[vid].pop(0)
            planned[vid].append(tuple(ids))
            sim.dispatch(vid, ids)
        sim.advance()


def v2_choose(snapshot, search=True, seeds=V2_SEEDS, return_plan=False):
    # Both constructors see exactly the same currently known orders.
    candidates = []
    for seed in seeds:
        outcome, queues = v2_rollout(snapshot, seed=seed)
        # Score the queues using the SAME fixed-queue evaluator as reversals.
        # This removes dispatch-tie differences between seeding and searching.
        fixed, _ = v2_rollout(snapshot, queues=queues)
        candidates.append((fixed.measures()["Objective_score"], seed, queues))
    # A stronger FIXED construction, shared by the no-search control and SRS:
    # enumerate each idle vehicle's next singleton or two-job load group.
    # Unlike the distance-only pair rule, forecast the effect on the fleet.
    # Groups may have different pickup factories; sum-demand capacity and
    # nested LIFO delivery guarantee loading feasibility. The remainder is
    # constructed with the unchanged same-pickup rule.
    available = sorted(snapshot.eligible(), key=lambda j: j["Job_ID"])
    groups = [(j["Job_ID"],) for j in available]
    groups.extend((a["Job_ID"], b["Job_ID"])
                  for a, b in combinations(available, 2))
    for vid in sorted(snapshot.idle()):
        for ids in groups:
            if sum(V2_JOBS[j]["Demand"] for j in ids) > V2_CAPACITY[vid] + 1e-8:
                continue
            outcome, queues = v2_rollout(snapshot, seed="same_pickup",
                                         first=(vid, ids))
            fixed, _ = v2_rollout(snapshot, queues=queues)
            label = "fleet_group:" + vid + ":" + ",".join(ids)
            candidates.append((fixed.measures()["Objective_score"], label, queues))
    score, selected_seed, queues = min(candidates, key=lambda r: (r[0], r[1]))
    initial = score
    evaluations, accepted, passes = 0, 0, 0
    stop = "construction_only"
    if search:
        for passes in range(1, V2_MAX_PASSES + 1):
            best_score, best_queues = score, None
            # Fixed membership, fixed vehicles, standard contiguous reversals.
            for vid in sorted(queues):
                route = queues[vid]
                for left in range(len(route) - 1):
                    for right in range(left + 2, len(route) + 1):
                        alternative = {v: list(q) for v, q in queues.items()}
                        alternative[vid] = (route[:left] + route[left:right][::-1]
                                            + route[right:])
                        outcome, _ = v2_rollout(snapshot, queues=alternative)
                        value = outcome.measures()["Objective_score"]
                        evaluations += 1
                        if value < best_score - V2_TOL:
                            best_score, best_queues = value, alternative
                # Reorder pickups inside an existing combined journey.
                # Rebuild its deliveries in reverse pickup order for LIFO.
                for position, ids in enumerate(route):
                    for left in range(len(ids) - 1):
                        for right in range(left + 2, len(ids) + 1):
                            alternative = {v: list(q) for v, q in queues.items()}
                            alternative[vid][position] = (
                                ids[:left] + ids[left:right][::-1] + ids[right:])
                            outcome, _ = v2_rollout(snapshot, queues=alternative)
                            value = outcome.measures()["Objective_score"]
                            evaluations += 1
                            if value < best_score - V2_TOL:
                                best_score, best_queues = value, alternative
            if best_queues is None:
                stop = "local_optimum"
                break
            queues, score = best_queues, best_score
            accepted += 1
            stop = "pass_limit"
    assert score <= initial + V2_TOL
    # Commit just one next journey; all remaining work stays unassigned.
    available = sorted(vid for vid in snapshot.idle() if queues[vid])
    if not available:
        raise RuntimeError("Known work has no dispatchable planned journey")
    vid = available[0]
    record = {
        "Decision_minutes": snapshot.now, "Vehicle_ID": vid,
        "Known_orders": len({j["Order_ID"] for j in snapshot.jobs.values()}),
        "Eligible_jobs": len(snapshot.eligible()), "Seed": selected_seed,
        "Construction_candidates": len(candidates),
        "Initial_forecast_score": initial, "Final_forecast_score": score,
        "Candidate_evaluations": evaluations, "Accepted_reversals": accepted,
        "Search_passes": passes, "Stop_reason": stop,
        "Seed_scores": json.dumps({s: value for value, s, q in candidates}),
        "Selected_jobs": json.dumps(queues[vid][0]),
    }
    if return_plan:
        return queues, record
    return vid, queues[vid][0], record


def v2_run(search=True, direct_seed=None):
    sim, log = V2Fleet(), []
    while True:
        sim.process()
        if sim.done():
            return sim.result(), log
        while sim.eligible() and sim.idle():
            if direct_seed is not None:
                rule = (conventional_policy if direct_seed == "conventional"
                        else same_pickup_pair_policy)
                choice = rule(sim.eligible(), sim.idle())
                sim.dispatch(choice["Vehicle_ID"],
                             choice.get("Job_IDs", [choice.get("Job_ID")]))
            else:
                # Future jobs do not enter the decision-making function.
                vid, ids, row = v2_choose(sim.known_copy(), search=search)
                sim.dispatch(vid, ids)
                log.append(row)
        sim.advance()


def v2_validate_service_binding(result):
    """Bind declared assignments to their actual item service before other checks.

    Construction already derives visits from jobs. This independent final check
    also rejects corrupted/imported results whose job labels disagree with visits.
    """
    seen_jobs = []
    all_loaded, all_unloaded = [], []
    for journey_id, journey in result["Journeys"].items():
        vehicle_id = journey["Vehicle_ID"]
        job_ids = journey["Job_IDs"]
        if vehicle_id not in V2_CAPACITY:
            raise ValueError(f"Unknown vehicle in journey {journey_id}: {vehicle_id}")
        if not job_ids or len(job_ids) != len(set(job_ids)):
            raise ValueError(f"Journey {journey_id} requires distinct job IDs")
        if any(job_id not in V2_JOBS for job_id in job_ids):
            raise ValueError(f"Unknown job in journey {journey_id}")
        visits = journey["Visits"]
        expected = Counter(item for job_id in job_ids
                           for item in V2_JOBS[job_id]["Items"])
        loaded = Counter(item for visit in visits for item in visit["Load_items"])
        unloaded = Counter(item for visit in visits for item in visit["Unload_items"])
        if loaded != expected or unloaded != expected:
            raise ValueError(f"Job/item service mismatch in journey {journey_id}")
        for job_id in job_ids:
            job_items = set(V2_JOBS[job_id]["Items"])
            for action in ("Load_items", "Unload_items"):
                positions = [h for h, visit in enumerate(visits)
                             if job_items.intersection(visit[action])]
                if len(positions) != 1:
                    raise ValueError(f"Job {job_id} must share one {action} visit")
        seen_jobs.extend(job_ids)
        all_loaded.extend(loaded.elements())
        all_unloaded.extend(unloaded.elements())
    if Counter(seen_jobs) != Counter({job_id: 1 for job_id in V2_JOBS}):
        raise ValueError("Every prepared job must appear in exactly one journey")
    expected_items = Counter({item_id: 1 for item_id in V2_ITEMS})
    if Counter(all_loaded) != expected_items or Counter(all_unloaded) != expected_items:
        raise ValueError("Every input item must load and unload exactly once")


def v2_validate_schedule_integrity(result):
    """Reconcile the recorded schedule with input travel, handling and docks."""
    journeys = result["Journeys"]
    schedule, movements = result["Schedule"], result["Movements"]
    for frame, columns in [(schedule, ["Arrival_minutes", "Dock_start_minutes", "Dock_free_minutes"]),
                           (movements, ["Departure_minutes", "Arrival_minutes", "Distance_km"])]:
        for column in columns:
            if not frame[column].map(lambda x: math.isfinite(float(x)) and float(x) >= 0).all():
                raise ValueError(f"Invalid nonnegative schedule value: {column}")
    indexed = {}
    for row in schedule.to_dict("records"):
        position = float(row["Visit_position"])
        if not math.isfinite(position) or not position.is_integer() or position < 0:
            raise ValueError("Invalid journey-local visit position")
        key = (row["Journey_ID"], int(position))
        if key in indexed:
            raise ValueError("Duplicate scheduled visit")
        indexed[key] = row
    expected_keys = {(jid, h) for jid, j in journeys.items() for h in range(len(j["Visits"]))}
    if set(indexed) != expected_keys or set(movements.Journey_ID) != set(journeys):
        raise ValueError("Movements and scheduled visits must cover the declared journeys")
    by_vehicle = {}
    for jid, journey in journeys.items():
        by_vehicle.setdefault(journey["Vehicle_ID"], []).append((jid, journey))
    initial = initial_vehicle_states.set_index("Vehicle_ID")
    dock_intervals = {}
    for vid, vehicle_journeys in by_vehicle.items():
        origin = initial.loc[vid, "Initial_factory_ID"]
        free = float(initial.loc[vid, "Available_minutes"])
        for jid, journey in sorted(vehicle_journeys, key=lambda x: (float(x[1]["Dispatch_minutes"]), x[0])):
            dispatch = float(journey["Dispatch_minutes"])
            if not math.isfinite(dispatch) or dispatch < free - 1e-7:
                raise ValueError("Dispatch precedes vehicle availability or committed service end")
            if any(dispatch < V2_JOBS[g]["Eligible_minutes"] - 1e-7 for g in journey["Job_IDs"]):
                raise ValueError("Dispatch precedes job eligibility")
            incoming = movements.loc[movements.Journey_ID == jid].sort_values(
                ["Departure_minutes", "Arrival_minutes"], kind="stable").to_dict("records")
            if len(incoming) != len(journey["Visits"]):
                raise ValueError("Each service visit requires one incoming movement record")
            for h, visit in enumerate(journey["Visits"]):
                move, row = incoming[h], indexed[(jid, h)]
                factory = visit["Factory_ID"]
                if move["Vehicle_ID"] != vid or row["Vehicle_ID"] != vid:
                    raise ValueError("Journey, movement and visit vehicles disagree")
                if move["From_factory_ID"] != origin or move["To_factory_ID"] != factory or row["Factory_ID"] != factory:
                    raise ValueError("Movement chain disagrees with the declared facility visits")
                distance, duration = v2_leg(origin, factory)
                departure, arrival = float(move["Departure_minutes"]), float(move["Arrival_minutes"])
                if abs(float(move["Distance_km"]) - distance) > 1e-7:
                    raise ValueError("Movement distance disagrees with input travel")
                if abs(arrival - departure - duration) > 1e-7:
                    raise ValueError("Movement duration disagrees with input travel")
                if departure < max(free, dispatch) - 1e-7 or abs(float(row["Arrival_minutes"]) - arrival) > 1e-7:
                    raise ValueError("Travel timing violates continuity or dispatch commitment")
                start, finish = float(row["Dock_start_minutes"]), float(row["Dock_free_minutes"])
                occupancy = float(DOCK_APPROACH_MINUTES) + sum(
                    float(V2_ITEMS[i]["Loading_minutes"]) for i in visit["Load_items"]) + sum(
                    float(V2_ITEMS[i]["Unloading_minutes"]) for i in visit["Unload_items"])
                if not visit["Load_items"] and not visit["Unload_items"]:
                    raise ValueError("A service visit must contain a handling action")
                if start < arrival - 1e-7 or abs(finish - start - occupancy) > 1e-7:
                    raise ValueError("Dock timing disagrees with arrival, approach or handling")
                dock = float(row["Dock_number"])
                if not math.isfinite(dock) or not dock.is_integer() or not 1 <= dock <= int(factory_lookup.loc[factory, "port_num"]):
                    raise ValueError("Recorded dock number exceeds installed facility docks")
                dock_intervals.setdefault((factory, int(dock)), []).append((start, finish))
                origin, free = factory, finish
    for intervals in dock_intervals.values():
        end = float("-inf")
        for start, finish in sorted(intervals):
            if start < end - 1e-7:
                raise ValueError("Overlapping reservations on the same dock")
            end = finish


def v2_validate(result):
    v2_validate_service_binding(result)
    v2_validate_schedule_integrity(result)
    completions = result["Item_completions"]
    assert completions["Item_ID"].is_unique
    assert set(completions["Item_ID"]) == set(items["Item_ID"])
    assert len(result["Order_results"]) == V2_N
    seen = []
    for journey in result["Journeys"].values():
        check_vehicle_loading(journey["Visits"], journey["Vehicle_ID"])
        seen.extend(journey["Job_IDs"])
        assert all(V2_JOBS[j]["Eligible_minutes"]
                   <= journey["Dispatch_minutes"] + 1e-8
                   for j in journey["Job_IDs"])
    assert len(seen) == len(set(seen)) == len(V2_JOBS)
    assert set(seen) == set(V2_JOBS)
    # Recompute delivery times and objective using the original notebook
    # functions, independently of this simulator's cached timing offsets.
    independently_timed = []
    for row in result["Schedule"].itertuples():
        visit = result["Journeys"][row.Journey_ID]["Visits"][row.Visit_position]
        independently_timed.extend(get_item_completions(
            visit, row.Dock_start_minutes))
    independent = pd.DataFrame(independently_timed).set_index("Item_ID")
    actual = completions.set_index("Item_ID")
    assert set(independent.index) == set(actual.index)
    assert (independent["Completion_minutes"]
            - actual["Completion_minutes"]).abs().max() < 1e-8
    orders_checked = summarize_order_completions(completions)
    reported_orders = result["Order_results"]
    if not reported_orders.Order_ID.is_unique or set(reported_orders.Order_ID) != set(orders_checked.Order_ID):
        raise ValueError("Reported order summary has missing, repeated or unknown orders")
    reported_orders = reported_orders.set_index("Order_ID")
    expected_orders = orders_checked.set_index("Order_ID")
    for column in expected_orders.columns:
        observed = reported_orders.loc[expected_orders.index, column].astype(float)
        if not observed.map(math.isfinite).all() or (observed - expected_orders[column]).abs().gt(1e-8).any():
            raise ValueError(f"Reported order summary disagrees with item completions: {column}")
    distance_checked = float(result["Movements"]["Distance_km"].sum())
    fulfilment_checked = float(orders_checked["Fulfilment_minutes"].mean())
    lateness_checked = float(orders_checked["Lateness_minutes"].mean())
    independent_score = calculate_combined_objective(
        distance_checked, fulfilment_checked, lateness_checked)
    for key, value in [("Total_distance_km", distance_checked),
                       ("Mean_fulfilment_minutes", fulfilment_checked),
                       ("Mean_lateness_minutes", lateness_checked),
                       ("Objective_score", independent_score)]:
        assert abs(result["Metrics"][key] - value) < 1e-8, key
    for _, group in result["Schedule"].groupby(["Factory_ID", "Dock_number"]):
        finish = float("-inf")
        for r in group.sort_values("Dock_start_minutes").itertuples():
            assert r.Dock_start_minutes >= max(finish, r.Arrival_minutes) - 1e-8
            assert r.Dock_free_minutes >= r.Dock_start_minutes - 1e-8
            finish = r.Dock_free_minutes
    # Check the continuous movement chain independently of simulation events.
    initial = initial_vehicle_states.set_index("Vehicle_ID")
    for vid, group in result["Movements"].groupby("Vehicle_ID"):
        origin = initial.loc[vid, "Initial_factory_ID"]
        free = float(initial.loc[vid, "Available_minutes"])
        for row in group.itertuples():
            assert row.From_factory_ID == origin
            assert row.Departure_minutes >= free - 1e-8
            reservation = result["Schedule"].loc[
                (result["Schedule"]["Journey_ID"] == row.Journey_ID)
                & (result["Schedule"]["Vehicle_ID"] == vid)
                & (result["Schedule"]["Arrival_minutes"] == row.Arrival_minutes)
                & (result["Schedule"]["Factory_ID"] == row.To_factory_ID)]
            assert len(reservation) == 1
            free = float(reservation["Dock_free_minutes"].iloc[0])
            origin = row.To_factory_ID


print("Checking the fleet simulator against both saved methods...", flush=True)
_v2_start = time.perf_counter()
for _seed, _reference in [("conventional", journey_baseline),
                           ("same_pickup", pair_result)]:
    _replay, _ = v2_run(direct_seed=_seed)
    v2_validate(_replay)
    for _key, _value in _reference["Metrics"].items():
        assert abs(_replay["Metrics"][_key] - _value) < 1e-8, (
            f"Simulator mismatch for {_seed}: {_key}")
print("Both saved methods reproduced. Running fleet construction...", flush=True)
v2_construction_result, v2_construction_log = v2_run(search=False)
print("Running rolling-horizon fleet reversal search...", flush=True)
v2_srs_result, v2_srs_log = v2_run(search=True)
for _result in (v2_construction_result, v2_srs_result):
    v2_validate(_result)

_v2_results = {
    "Conventional baseline": journey_baseline,
    "Same-pickup consolidation": pair_result,
    "Fleet construction (no reversals)": v2_construction_result,
    "Fleet standard reversal v2": v2_srs_result,
}
if "srs_result" in globals():
    _v2_results["Earlier job-block reversal v1"] = srs_result
v2_comparison = pd.DataFrame({
    label: {**result["Metrics"], "Late_orders": int(
        (result["Order_results"]["Lateness_minutes"] > 1e-8).sum())}
    for label, result in _v2_results.items()}).T
display(v2_comparison.round(6))

v2_folder = Path(save_folder) / "standard_reversal_search_v2"
v2_folder.mkdir(parents=True, exist_ok=True)
v2_comparison.to_csv(v2_folder / "performance_comparison.csv", index_label="Method")
for _label, _result, _log in [
        ("construction", v2_construction_result, v2_construction_log),
        ("standard_reversal", v2_srs_result, v2_srs_log)]:
    _folder = v2_folder / _label
    _folder.mkdir(exist_ok=True)
    for _key, _filename in [("Order_results", "order_results.csv"),
            ("Schedule", "visit_schedule.csv"),
            ("Movements", "vehicle_movements.csv"),
            ("Item_completions", "item_completions.csv")]:
        _result[_key].to_csv(_folder / _filename, index=False)
    pd.DataFrame(_log).to_csv(_folder / "search_log.csv", index=False)
    with (_folder / "journeys.json").open("w", encoding="utf-8") as _file:
        json.dump(_result["Journeys"], _file, indent=2, default=str)

_settings = {
    "method": "Online fleet best-improvement journey-section reversal",
    "neighborhood": "Contiguous journey sections and nested pickup job sections; fixed vehicle and grouping",
    "seeds": list(V2_SEEDS), "commitment": "Next journey only",
    "construction": "Fleet-scored singleton/two-job next assignments, plus conventional and same-pickup seeds",
    "forecast": "All known work, active journeys, shared chronological docks",
    "max_passes": V2_MAX_PASSES, "tolerance": V2_TOL,
    "distance_scale_km": D_ref, "fulfilment_scale_minutes": W_ref,
    "lateness_scale_minutes": L_scale, "weights": [w_D, w_W, w_L],
    "forecast_denominator": V2_N,
    "future_information": "Unreleased pending jobs removed before planning",
    "limitation": "Known-work forecast; future orders can change realized gains",
}
with (v2_folder / "settings.json").open("w", encoding="utf-8") as _file:
    json.dump(_settings, _file, indent=2)
print("Accepted reversals:", sum(r["Accepted_reversals"] for r in v2_srs_log))
print("Candidate evaluations:", sum(r["Candidate_evaluations"] for r in v2_srs_log))
v2_objective_breakdown = pd.DataFrame({
    label: {
        "Distance_term": w_D * result["Metrics"]["Total_distance_km"] / D_ref,
        "Fulfilment_term": w_W * result["Metrics"]["Mean_fulfilment_minutes"] / W_ref,
        "Lateness_term": w_L * result["Metrics"]["Mean_lateness_minutes"] / L_scale,
    } for label, result in _v2_results.items()}).T
v2_objective_breakdown.to_csv(v2_folder / "objective_breakdown.csv",
                             index_label="Method")
print("Objective contributions (weights and scales unchanged):")
display(v2_objective_breakdown.round(8))
print("All delivery, release, loading, continuity and dock checks passed.")
print("Saved in:", v2_folder.resolve())
print(f"Finished in {time.perf_counter() - _v2_start:.1f} seconds.")
