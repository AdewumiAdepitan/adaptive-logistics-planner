"""Eight-hour company-shift scenario, not a legal-compliance certificate.

30-minute off-duty breaks before exceeding four elapsed on-duty hours since
shift start or the previous break. Breaks occur at facilities outside docks.
Shift span includes breaks and may not exceed eight hours. Each new shift
uses a distinct rested relief driver, prepositioned at the required facility.
Handovers are instantaneous. Counts are feasible staffing for this policy,
not minimum headcount; relief travel/cost and weekly history are not modeled.
"""
from pathlib import Path
from copy import deepcopy
import ast
import heapq
import json
import time
import pandas as pd

SHIFT_MINUTES = 480.0
MAX_DUTY_BLOCK_MINUTES = 240.0
BREAK_MINUTES = 30.0

# Work in an independent namespace so the notebook's original simulator and
# saved comparisons retain their original meaning after this file finishes.
_driver_base = Path(__file__).resolve().parent
_driver_scope = dict(globals())
_driver_scope["__file__"] = str(_driver_base / "adaptive_search.py")
_tree = ast.parse((_driver_base / "adaptive_search.py").read_text(encoding="utf-8"))
_nodes = []
for _node in _tree.body:
    if (isinstance(_node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "adaptive_folder" for t in _node.targets)):
        break
    _nodes.append(_node)
exec(compile(ast.Module(body=_nodes, type_ignores=[]),
             str(_driver_base / "adaptive_search.py"), "exec"), _driver_scope)


def build_driver_fleet(scope):
    class DriverFleet(scope["V2Fleet"]):
        def __init__(self):
            super().__init__()
            self.crews = {vid: None for vid in self.states}
            self.drivers, self.driver_activity = [], []
            self.actual_arrivals = {}

        def new_driver(self, vid, when, facility):
            driver = {"Driver_ID": f"driver_{len(self.drivers)+1:03d}",
                "Vehicle_ID": vid, "Shift_start_minutes": float(when),
                "Initial_factory_ID": facility, "Location": facility,
                "Last_end": float(when), "Duty_anchor": float(when)}
            self.drivers.append(driver)
            self.crews[vid] = driver
            return driver

        def ready(self, vid, when, duration, facility):
            if duration > MAX_DUTY_BLOCK_MINUTES + 1e-8:
                raise ValueError("A travel/service segment exceeds four hours; "
                                 "an additional permitted rest location is needed.")
            d = self.crews[vid]
            if d is None or when + duration > d["Shift_start_minutes"] + SHIFT_MINUTES + 1e-8:
                d = self.new_driver(vid, when, facility)
            assert d["Location"] == facility
            assert when >= d["Last_end"] - 1e-8
            if when + duration > d["Duty_anchor"] + MAX_DUTY_BLOCK_MINUTES + 1e-8:
                # If the truck was parked and its driver relieved of duties,
                # use that idle interval as the break. Otherwise delay work.
                start = d["Last_end"]
                finish = max(when, start + BREAK_MINUTES)
                assert start <= d["Duty_anchor"] + MAX_DUTY_BLOCK_MINUTES + 1e-8
                self.driver_activity.append({"Driver_ID": d["Driver_ID"],
                    "Vehicle_ID": vid, "Activity": "Off_duty_break",
                    "Start_minutes": start, "End_minutes": finish,
                    "From_factory_ID": facility, "To_factory_ID": facility})
                d["Last_end"], d["Duty_anchor"] = finish, finish
                when = finish
                if when + duration > d["Shift_start_minutes"] + SHIFT_MINUTES + 1e-8:
                    # End this driver's shift at its last WORK activity;
                    # an unnecessary terminal break is not a separate duty.
                    self.driver_activity.pop()
                    d["Last_end"] = start
                    d = self.new_driver(vid, when, facility)
            return float(when), d

        def work(self, driver, kind, start, finish, origin, destination):
            assert start >= driver["Last_end"] - 1e-8
            assert finish <= driver["Shift_start_minutes"] + SHIFT_MINUTES + 1e-8
            assert finish <= driver["Duty_anchor"] + MAX_DUTY_BLOCK_MINUTES + 1e-8
            self.driver_activity.append({"Driver_ID": driver["Driver_ID"],
                "Vehicle_ID": driver["Vehicle_ID"], "Activity": kind,
                "Start_minutes": start, "End_minutes": finish,
                "From_factory_ID": origin, "To_factory_ID": destination})
            driver["Last_end"], driver["Location"] = finish, destination

        def leg(self, journey_id, position, origin, departure):
            journey = self.journeys[journey_id]
            vid = journey["Vehicle_ID"]
            _, route = scope["v2_route"](tuple(journey["Job_IDs"]), vid)
            destination = route[position][0]
            _, duration = scope["v2_leg"](origin, destination)
            ready, driver = self.ready(vid, departure, duration, origin)
            self.work(driver, "Driving", ready, ready + duration, origin, destination)
            super().leg(journey_id, position, origin, ready)
            self.movements[-1]["Driver_ID"] = driver["Driver_ID"]

        def process(self):
            while self.events and self.events[0][0] <= self.now + 1e-8:
                event_time, vid, kind, jid, position = heapq.heappop(self.events)
                journey = self.journeys[jid]
                _, route = scope["v2_route"](tuple(journey["Job_IDs"]), vid)
                factory, occupancy, offsets = route[position]
                if kind in ("Arrival", "Driver_ready"):
                    if kind == "Arrival":
                        self.actual_arrivals[(jid, position)] = event_time
                    docks = self.docks[factory]
                    earliest = max(event_time, min(docks))
                    ready, driver = self.ready(vid, earliest, occupancy, factory)
                    if ready > event_time + 1e-8:
                        # Request docks only after driver readiness. Processing
                        # this as a later event preserves shared dock chronology.
                        heapq.heappush(self.events, (ready, vid, "Driver_ready", jid, position))
                        continue
                    index = min(range(len(docks)), key=lambda i: docks[i])
                    start, finish = ready, ready + occupancy
                    docks[index] = finish
                    self.work(driver, "Dock_service", start, finish, factory, factory)
                    arrival = self.actual_arrivals[(jid, position)]
                    self.schedule.append({"Journey_ID": jid, "Vehicle_ID": vid,
                        "Driver_ID": driver["Driver_ID"], "Visit_position": position,
                        "Factory_ID": factory, "Dock_number": index + 1,
                        "Arrival_minutes": arrival, "Dock_start_minutes": start,
                        "Dock_free_minutes": finish, "Waiting_minutes": start - arrival})
                    for item_id, offset in offsets:
                        self.completions.append({"Journey_ID": jid, "Vehicle_ID": vid,
                            "Item_ID": item_id,
                            "Order_ID": scope["V2_ITEMS"][item_id]["Order_ID"],
                            "Completion_minutes": start + offset})
                    heapq.heappush(self.events, (finish, vid, "Service_finished", jid, position))
                else:
                    if position + 1 < len(route):
                        self.leg(jid, position + 1, factory, event_time)
                    else:
                        self.states[vid].update({"Factory_ID": factory,
                            "Available_minutes": event_time, "Status": "Idle"})
                        for job_id in journey["Job_IDs"]:
                            self.jobs[job_id]["Status"] = "Completed"

        def result(self):
            result = super().result()
            rows = []
            activity = pd.DataFrame(self.driver_activity)
            for d in self.drivers:
                group = activity.loc[activity["Driver_ID"] == d["Driver_ID"]]
                work = group.loc[group["Activity"] != "Off_duty_break"]
                if work.empty:
                    continue
                finish = float(work["End_minutes"].max())
                elapsed = finish - d["Shift_start_minutes"]
                rest = group.loc[group["Activity"] == "Off_duty_break"]
                rest_minutes = float((rest["End_minutes"] - rest["Start_minutes"]).sum())
                drive = group.loc[group["Activity"] == "Driving"]
                rows.append({"Driver_ID": d["Driver_ID"], "Vehicle_ID": d["Vehicle_ID"],
                    "Start_factory_ID": d["Initial_factory_ID"],
                    "End_factory_ID": d["Location"],
                    "Shift_start_minutes": d["Shift_start_minutes"],
                    "Shift_end_minutes": finish, "Elapsed_shift_minutes": elapsed,
                    "On_duty_minutes": elapsed - rest_minutes,
                    "Driving_minutes": float((drive["End_minutes"] - drive["Start_minutes"]).sum()),
                    "Break_minutes": rest_minutes, "Break_count": len(rest)})
            result["Driver_roster"] = pd.DataFrame(rows)
            def clock_label(value):
                minute = int(round(float(value)))
                day, minute = divmod(minute, 1440)
                hour, minute = divmod(minute, 60)
                return f"Day {day+1} {hour:02d}:{minute:02d}"
            result["Driver_roster"]["Start_clock"] = result["Driver_roster"][
                "Shift_start_minutes"].map(clock_label)
            result["Driver_roster"]["End_clock"] = result["Driver_roster"][
                "Shift_end_minutes"].map(clock_label)
            result["Driver_roster"]["Elapsed_shift_hours"] = result[
                "Driver_roster"]["Elapsed_shift_minutes"] / 60
            result["Driver_activity"] = activity.loc[
                activity["Driver_ID"].isin(result["Driver_roster"]["Driver_ID"])].copy()
            return result
    return DriverFleet


_driver_scope["V2Fleet"] = build_driver_fleet(_driver_scope)


def validate_driver_result(result):
    # Original independent delivery, timing, route, capacity and dock checks.
    _driver_scope["v2_validate"](result)
    roster, activities = result["Driver_roster"], result["Driver_activity"]
    assert roster["Driver_ID"].is_unique
    assert roster["Elapsed_shift_minutes"].le(SHIFT_MINUTES + 1e-8).all()
    assert roster["On_duty_minutes"].ge(-1e-8).all()
    for d in roster.itertuples():
        group = activities.loc[activities["Driver_ID"] == d.Driver_ID].sort_values(
            ["Start_minutes", "End_minutes"])
        anchor, free, factory = d.Shift_start_minutes, d.Shift_start_minutes, d.Start_factory_ID
        for r in group.itertuples():
            assert r.Vehicle_ID == d.Vehicle_ID
            assert r.Start_minutes >= free - 1e-8
            assert r.End_minutes >= r.Start_minutes - 1e-8
            assert r.From_factory_ID == factory
            if r.Activity == "Off_duty_break":
                assert r.End_minutes - r.Start_minutes >= BREAK_MINUTES - 1e-8
                assert r.Start_minutes <= anchor + MAX_DUTY_BLOCK_MINUTES + 1e-8
                assert r.From_factory_ID == r.To_factory_ID
                anchor = r.End_minutes
            else:
                assert r.End_minutes <= anchor + MAX_DUTY_BLOCK_MINUTES + 1e-8
            free, factory = r.End_minutes, r.To_factory_ID
        assert free <= d.Shift_start_minutes + SHIFT_MINUTES + 1e-8
    # Driver changes must not create simultaneous duties on the same truck.
    for _, group in activities.groupby("Vehicle_ID"):
        free = float("-inf")
        for row in group.sort_values(["Start_minutes", "End_minutes"]).itertuples():
            assert row.Start_minutes >= free - 1e-8
            free = row.End_minutes
    # Every movement and service reservation has exactly one responsible driver.
    for frame, kind, startcol, endcol in [
            (result["Movements"], "Driving", "Departure_minutes", "Arrival_minutes"),
            (result["Schedule"], "Dock_service", "Dock_start_minutes", "Dock_free_minutes")]:
        recorded = activities.loc[activities["Activity"] == kind]
        assert len(recorded) == len(frame)
        for row in frame.to_dict("records"):
            match = recorded.loc[(recorded.Driver_ID == row["Driver_ID"])
                & (recorded.Vehicle_ID == row["Vehicle_ID"])
                & ((recorded.Start_minutes - row[startcol]).abs() < 1e-8)
                & ((recorded.End_minutes - row[endcol]).abs() < 1e-8)]
            assert len(match) == 1


driver_folder = Path(save_folder) / "driver_shift_scenario"
driver_folder.mkdir(parents=True, exist_ok=True)
driver_results, _driver_rows = {}, []
_driver_start = time.perf_counter()
print("Running eight-hour shifts with facility breaks and relief drivers...", flush=True)
print("Staffing counts assume prepositioned relief, zero handover time, and one distinct driver per shift.", flush=True)
_experiments = [("Conventional", "conventional"), ("Same-pickup", "same_pickup"),
                ("Standard reversal", None)]
_experiments += [(f"Adaptive seed {s}", s) for s in _driver_scope["ADAPTIVE_SEEDS"]]
for _label, _method in _experiments:
    _start = time.perf_counter()
    if isinstance(_method, int):
        _result, _planner = _driver_scope["run_adaptive"](_method)
        _logs = pd.DataFrame(_planner.decisions)
        _operators = pd.DataFrame(_planner.log)
    else:
        _result, _log = _driver_scope["v2_run"](search=True, direct_seed=_method)
        _logs, _operators = pd.DataFrame(_log), pd.DataFrame()
    validate_driver_result(_result)
    driver_results[_label] = _result
    _driver_rows.append({"Method": _label, **_result["Metrics"],
        "Late_orders": int((_result["Order_results"].Lateness_minutes > 1e-8).sum()),
        "Drivers_in_feasible_roster": len(_result["Driver_roster"]),
        "Breaks": int(_result["Driver_roster"].Break_count.sum()),
        "Max_shift_hours": _result["Driver_roster"].Elapsed_shift_minutes.max() / 60,
        "Runtime_seconds": time.perf_counter() - _start})
    _out = driver_folder / _label.lower().replace(" ", "_").replace("-", "_")
    _out.mkdir(exist_ok=True)
    for _key, _name in [("Driver_roster", "driver_roster.csv"),
            ("Driver_activity", "driver_activity.csv"),
            ("Order_results", "order_results.csv"), ("Schedule", "visit_schedule.csv"),
            ("Movements", "vehicle_movements.csv"), ("Item_completions", "item_completions.csv")]:
        _result[_key].to_csv(_out / _name, index=False)
    _logs.to_csv(_out / "decision_log.csv", index=False)
    if not _operators.empty:
        _operators.to_csv(_out / "operator_log.csv", index=False)
    with (_out / "journeys.json").open("w", encoding="utf-8") as _f:
        json.dump(_result["Journeys"], _f, indent=2, default=str)
    print(f"{_label}: J={_result['Metrics']['Objective_score']:.6f}; "
          f"{len(_result['Driver_roster'])} driver shifts; "
          f"{time.perf_counter()-_start:.1f} seconds.", flush=True)

driver_comparison = pd.DataFrame(_driver_rows).set_index("Method")
driver_comparison.to_csv(driver_folder / "performance_comparison.csv")
print("Scenario comparison (original objective weights and scales):")
display(driver_comparison.round(6))
print("Example roster: adaptive seed 11 (each row is a distinct driver).")
display(driver_results["Adaptive seed 11"]["Driver_roster"][[
    "Driver_ID", "Vehicle_ID", "Start_clock", "End_clock",
    "Elapsed_shift_hours", "Break_minutes"]].round(3))
_settings = {"scenario": "Hypothetical company policy; not jurisdictional legal compliance",
    "shift_elapsed_minutes_including_breaks": SHIFT_MINUTES,
    "maximum_duty_block_minutes": MAX_DUTY_BLOCK_MINUTES,
    "minimum_off_duty_break_minutes": BREAK_MINUTES,
    "break_locations": "At factories, outside loading docks; no mid-leg breaks",
    "idle_break": "Parked idle intervals can qualify only when driver is relieved of duties",
    "staffing": "Each generated shift has a distinct rested driver prepositioned at its start facility",
    "handover_minutes": 0, "prior_rest_assumption_hours": 10,
    "not_modeled": ["Relief-driver repositioning and its costs", "Weekly duty history",
                    "Minimum headcount optimization", "Real staffing availability"],
    "onboard_goods": "Remain on truck during breaks and driver changes",
    "fixed_objective_weights": [w_D, w_W, w_L], "fixed_scales": [D_ref, W_ref, L_scale],
    "runs": [label for label, method in _experiments]}
with (driver_folder / "settings.json").open("w", encoding="utf-8") as _f:
    json.dump(_settings, _f, indent=2)
print("All delivery, loading, dock, objective, driver coverage, shift and break checks passed.")
print("Driver counts are sufficient for these generated rosters, not proven minimum staffing.")
print("Saved in:", driver_folder.resolve())
print(f"Total runtime: {time.perf_counter()-_driver_start:.1f} seconds.")
