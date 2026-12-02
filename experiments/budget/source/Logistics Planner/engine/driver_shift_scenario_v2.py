"""Refined company-policy staffing scenario, with auditable time accounting.

Adds ten minutes of incoming takeover/pretrip duty per shift. Outgoing drivers
need not stay for a simultaneous briefing. Reuses people only at the same
facility after >=10 hours off duty. No driver repositioning is assumed.
Matching minimizes headcount for the generated fixed shifts, not jointly over
all routes and shift patterns. Reserve recruits are assumed prepositioned.
"""
from pathlib import Path
from copy import deepcopy
import ast
import json
import math
import time
import pandas as pd

TAKEOVER_MINUTES = 10.0
REST_BETWEEN_SHIFTS_MINUTES = 600.0

# Load the existing engine and class definitions without running experiments.
_staff_base = Path(__file__).resolve().parent
_staff_env = dict(globals())
_staff_env["__file__"] = str(_staff_base / "driver_shift_scenario.py")
_tree = ast.parse((_staff_base / "driver_shift_scenario.py").read_text(encoding="utf-8"))
_definitions = []
for _node in _tree.body:
    if isinstance(_node, ast.Assign) and any(isinstance(t, ast.Subscript)
            and isinstance(t.value, ast.Name) and t.value.id == "_driver_scope"
            and isinstance(t.slice, ast.Constant) and t.slice.value == "V2Fleet"
            for t in _node.targets):
        break
    _definitions.append(_node)
exec(compile(ast.Module(body=_definitions, type_ignores=[]),
             str(_staff_base / "driver_shift_scenario.py"), "exec"), _staff_env)
_staff_engine = _staff_env["_driver_scope"]
_StaffOriginal = _staff_env["build_driver_fleet"](_staff_engine)


def staff_clock(value):
    minute = int(round(float(value)))
    day, minute = divmod(minute, 1440)
    hour, minute = divmod(minute, 60)
    return f"Day {day+1} {hour:02d}:{minute:02d}"


def staff_match_shifts(roster):
    """Minimum path cover of the fixed-shift compatibility DAG.

An edge i->j permits one person to cover both shifts, in that order, with
adequate rest and no relocation. Minimum people = shifts - maximum matching.
"""
    rows = roster.sort_values(["Shift_start_minutes", "Shift_ID"]).to_dict("records")
    adjacency = {}
    for i, a in enumerate(rows):
        adjacency[i] = [j for j, b in enumerate(rows)
            if a["Shift_end_minutes"] + REST_BETWEEN_SHIFTS_MINUTES
               <= b["Shift_start_minutes"] + 1e-8
            and a["End_factory_ID"] == b["Start_factory_ID"]]
    matched_right = {}

    def augment(i, visited):
        for j in adjacency[i]:
            if j in visited:
                continue
            visited.add(j)
            if j not in matched_right or augment(matched_right[j], visited):
                matched_right[j] = i
                return True
        return False

    for i in range(len(rows)):
        augment(i, set())
    successors = {i: j for j, i in matched_right.items()}
    assignment, links = {}, []
    people = 0
    for i in range(len(rows)):
        if i in matched_right:
            continue
        people += 1
        person = f"driver_{people:03d}"
        current = i
        while True:
            assignment[rows[current]["Shift_ID"]] = person
            if current not in successors:
                break
            nxt = successors[current]
            links.append({"Driver_ID": person,
                "Previous_shift_ID": rows[current]["Shift_ID"],
                "Next_shift_ID": rows[nxt]["Shift_ID"],
                "Factory_ID": rows[current]["End_factory_ID"],
                "Off_duty_minutes": rows[nxt]["Shift_start_minutes"]
                                    - rows[current]["Shift_end_minutes"]})
            current = nxt
    assert len(assignment) == len(rows)
    assert people == len(rows) - len(matched_right)
    return assignment, pd.DataFrame(links, columns=["Driver_ID", "Previous_shift_ID",
        "Next_shift_ID", "Factory_ID", "Off_duty_minutes"])


def staff_refine_result(result):
    old_roster, old_activity = result["Driver_roster"], result["Driver_activity"]
    roster_rows, activity_rows = [], []
    for shift in old_roster.to_dict("records"):
        old_id = shift["Driver_ID"]
        sid = old_id.replace("driver_", "shift_")
        events = old_activity.loc[old_activity.Driver_ID == old_id].sort_values(
            ["Start_minutes", "End_minutes"])
        free, location = shift["Shift_start_minutes"], shift["Start_factory_ID"]
        totals = {name: 0.0 for name in ["Driving", "Dock_service", "Takeover_pretrip",
            "Required_break", "Additional_off_duty_idle", "On_duty_wait"]}

        def append(kind, start, finish, origin, destination):
            totals[kind] += finish - start
            activity_rows.append({"Shift_ID": sid, "Vehicle_ID": shift["Vehicle_ID"],
                "Activity": kind, "Start_minutes": start, "End_minutes": finish,
                "From_factory_ID": origin, "To_factory_ID": destination})

        for event in events.to_dict("records"):
            start, finish = event["Start_minutes"], event["End_minutes"]
            assert start >= free - 1e-8
            if start > free + 1e-8:
                append("On_duty_wait", free, start, location, location)
            if event["Activity"] == "Off_duty_break":
                assert finish - start >= 30.0 - 1e-8
                append("Required_break", start, start + 30.0, location, location)
                if finish > start + 30.0 + 1e-8:
                    append("Additional_off_duty_idle", start + 30.0, finish, location, location)
            else:
                append(event["Activity"], start, finish,
                       event["From_factory_ID"], event["To_factory_ID"])
            free, location = finish, event["To_factory_ID"]
        elapsed = shift["Shift_end_minutes"] - shift["Shift_start_minutes"]
        assert abs(sum(totals.values()) - elapsed) < 1e-7
        roster_rows.append({"Shift_ID": sid, "Vehicle_ID": shift["Vehicle_ID"],
            "Start_factory_ID": shift["Start_factory_ID"], "End_factory_ID": location,
            "Shift_start_minutes": shift["Shift_start_minutes"],
            "Shift_end_minutes": shift["Shift_end_minutes"],
            "Start_clock": staff_clock(shift["Shift_start_minutes"]),
            "End_clock": staff_clock(shift["Shift_end_minutes"]),
            "Elapsed_shift_minutes": elapsed, "Elapsed_shift_hours": elapsed / 60,
            "Driving_minutes": totals["Driving"], "Service_minutes": totals["Dock_service"],
            "Takeover_pretrip_minutes": totals["Takeover_pretrip"],
            "On_duty_wait_minutes": totals["On_duty_wait"],
            "Required_break_minutes": totals["Required_break"],
            "Additional_off_duty_idle_minutes": totals["Additional_off_duty_idle"],
            "On_duty_minutes": elapsed - totals["Required_break"]
                               - totals["Additional_off_duty_idle"],
            "Break_count": int(round(totals["Required_break"] / 30))})
    roster = pd.DataFrame(roster_rows)
    assignment, links = staff_match_shifts(roster)
    roster.insert(1, "Driver_ID", roster.Shift_ID.map(assignment))
    activities = pd.DataFrame(activity_rows)
    activities.insert(1, "Driver_ID", activities.Shift_ID.map(assignment))
    for key in ["Movements", "Schedule"]:
        result[key] = result[key].copy()
        result[key]["Shift_ID"] = result[key].Driver_ID.str.replace("driver_", "shift_", regex=False)
        result[key]["Driver_ID"] = result[key].Shift_ID.map(assignment)
    result["Driver_roster"], result["Driver_activity"] = roster, activities
    result["Driver_reuse_links"] = links
    return result


class StaffFleet(_StaffOriginal):
    def ready(self, vid, when, duration, facility):
        previous = self.crews[vid]
        ready, driver = super().ready(vid, when, duration, facility)
        if driver is not previous and TAKEOVER_MINUTES > 0:
            # Incoming-only inspection/takeover: no requirement that the
            # outgoing driver remain on duty or overlap the incoming shift.
            self.work(driver, "Takeover_pretrip", ready, ready + TAKEOVER_MINUTES,
                      facility, facility)
            ready, check = super().ready(vid, ready + TAKEOVER_MINUTES, duration, facility)
            assert check is driver, "A duty segment cannot fit after takeover"
        return ready, driver

    def result(self):
        return staff_refine_result(super().result())


_staff_engine["V2Fleet"] = StaffFleet


def validate_staff_result(result):
    _staff_engine["v2_validate"](result)
    roster, activities = result["Driver_roster"], result["Driver_activity"]
    if not roster.Shift_ID.is_unique or not set(activities.Shift_ID).issubset(set(roster.Shift_ID)):
        raise ValueError("Driver activity must refer to unique known shifts")
    for shift in roster.to_dict("records"):
        start, finish = float(shift["Shift_start_minutes"]), float(shift["Shift_end_minutes"])
        span = finish - start
        if not math.isfinite(start) or not math.isfinite(finish) or start < 0 or not 0 <= span <= 480 + 1e-8:
            raise ValueError("Actual driver shift span exceeds the eight-hour policy")
        if abs(float(shift["Elapsed_shift_minutes"]) - span) > 1e-7:
            raise ValueError("Reported shift duration disagrees with actual start/end")
        group = activities.loc[activities.Shift_ID == shift["Shift_ID"]]
        if group.empty or not group.Driver_ID.eq(shift["Driver_ID"]).all() or not group.Vehicle_ID.eq(shift["Vehicle_ID"]).all():
            raise ValueError("Shift and activity driver/vehicle assignments disagree")
        for column in ["Start_minutes", "End_minutes"]:
            if not group[column].map(lambda x: math.isfinite(float(x))).all():
                raise ValueError("Nonfinite driver activity time")
        if group.Start_minutes.lt(start - 1e-8).any() or group.End_minutes.gt(finish + 1e-8).any():
            raise ValueError("Driver activity lies outside its shift")
        takeover = group.loc[group.Activity == "Takeover_pretrip"]
        if len(takeover) != 1 or abs(float(takeover.iloc[0].Start_minutes) - start) > 1e-8 or abs(float(takeover.iloc[0].End_minutes) - start - TAKEOVER_MINUTES) > 1e-8:
            raise ValueError("Incoming takeover must occupy the first ten shift minutes")
    assert roster.Shift_ID.is_unique
    assert roster.Elapsed_shift_minutes.le(480 + 1e-8).all()
    assert roster.Takeover_pretrip_minutes.sub(TAKEOVER_MINUTES).abs().lt(1e-8).all()
    for shift in roster.itertuples():
        group = activities.loc[activities.Shift_ID == shift.Shift_ID].sort_values(
            ["Start_minutes", "End_minutes"])
        anchor, free, location = shift.Shift_start_minutes, shift.Shift_start_minutes, shift.Start_factory_ID
        rest_start = None
        for row in group.itertuples():
            assert row.Driver_ID == shift.Driver_ID and row.Vehicle_ID == shift.Vehicle_ID
            assert abs(row.Start_minutes - free) < 1e-8
            assert row.End_minutes >= row.Start_minutes - 1e-8
            assert row.From_factory_ID == location
            if row.Activity == "Required_break":
                assert abs(row.End_minutes - row.Start_minutes - 30) < 1e-8
                assert row.Start_minutes <= anchor + 240 + 1e-8
                rest_start = row.Start_minutes
                anchor = row.End_minutes
            elif row.Activity == "Additional_off_duty_idle":
                assert rest_start is not None
                anchor = row.End_minutes
            else:
                rest_start = None
                assert row.End_minutes <= anchor + 240 + 1e-8
            if row.Activity != "Driving":
                assert row.From_factory_ID == row.To_factory_ID
            free, location = row.End_minutes, row.To_factory_ID
        assert abs(free - shift.Shift_end_minutes) < 1e-8
        if location != shift.End_factory_ID:
            raise ValueError("Reported shift end facility disagrees with its final activity")
    # Reused drivers never teleport and receive ten hours between shifts.
    for _, group in roster.groupby("Driver_ID"):
        previous = None
        for shift in group.sort_values("Shift_start_minutes").itertuples():
            if previous is not None:
                assert shift.Shift_start_minutes >= previous.Shift_end_minutes + 600 - 1e-8
                assert shift.Start_factory_ID == previous.End_factory_ID
            previous = shift
    # Coverage: every recorded movement and dock activity has one driver.
    for key, kind, start, finish in [("Movements", "Driving", "Departure_minutes", "Arrival_minutes"),
                                  ("Schedule", "Dock_service", "Dock_start_minutes", "Dock_free_minutes")]:
        source = activities.loc[activities.Activity == kind]
        assert len(source) == len(result[key])
        for row in result[key].to_dict("records"):
            matches = source.loc[(source.Shift_ID == row["Shift_ID"])
                & (source.Driver_ID == row["Driver_ID"])
                & (source.Vehicle_ID == row["Vehicle_ID"])
                & ((source.Start_minutes - row[start]).abs() < 1e-8)
                & ((source.End_minutes - row[finish]).abs() < 1e-8)]
            assert len(matches) == 1
    for _, group in activities.groupby("Vehicle_ID"):
        free = float("-inf")
        for row in group.sort_values(["Start_minutes", "End_minutes"]).itertuples():
            assert row.Start_minutes >= free - 1e-8
            free = row.End_minutes


staff_folder = Path(save_folder) / "driver_shift_scenario_v2"
staff_folder.mkdir(parents=True, exist_ok=True)
staff_results, staff_planners, _staff_rows = {}, {}, []
print("Running refined driver scenario: 10-minute takeovers, detailed breaks, same-site driver reuse.", flush=True)
_staff_start = time.perf_counter()
_experiments = [("Conventional", "conventional"), ("Same-pickup", "same_pickup"),
                ("Standard reversal", None)]
_experiments += [(f"Adaptive seed {s}", s) for s in _staff_engine["ADAPTIVE_SEEDS"]]
for _label, _method in _experiments:
    _start = time.perf_counter()
    if isinstance(_method, int):
        _result, _planner = _staff_engine["run_adaptive"](_method)
        staff_planners[_label] = _planner
        _decisions, _operators = pd.DataFrame(_planner.decisions), pd.DataFrame(_planner.log)
    else:
        _result, _log = _staff_engine["v2_run"](search=True, direct_seed=_method)
        _decisions, _operators = pd.DataFrame(_log), pd.DataFrame()
    validate_staff_result(_result)
    staff_results[_label] = _result
    _roster = _result["Driver_roster"]
    _staff_rows.append({"Method": _label, **_result["Metrics"],
        "Late_orders": int((_result["Order_results"].Lateness_minutes > 1e-8).sum()),
        "Driver_shifts": len(_roster), "Distinct_drivers": _roster.Driver_ID.nunique(),
        "Reused_shift_links": len(_result["Driver_reuse_links"]),
        "Required_break_minutes": _roster.Required_break_minutes.sum(),
        "Additional_off_duty_idle_minutes": _roster.Additional_off_duty_idle_minutes.sum(),
        "Takeover_pretrip_minutes": _roster.Takeover_pretrip_minutes.sum(),
        "Max_shift_hours": _roster.Elapsed_shift_hours.max(),
        "Runtime_seconds": time.perf_counter() - _start})
    _out = staff_folder / _label.lower().replace(" ", "_").replace("-", "_")
    _out.mkdir(exist_ok=True)
    for _key, _name in [("Driver_roster", "driver_roster.csv"),
            ("Driver_activity", "driver_activity.csv"), ("Driver_reuse_links", "driver_reuse_links.csv"),
            ("Order_results", "order_results.csv"), ("Schedule", "visit_schedule.csv"),
            ("Movements", "vehicle_movements.csv"), ("Item_completions", "item_completions.csv")]:
        _result[_key].to_csv(_out / _name, index=False)
    _decisions.to_csv(_out / "decision_log.csv", index=False)
    if not _operators.empty:
        _operators.to_csv(_out / "operator_log.csv", index=False)
    with (_out / "journeys.json").open("w", encoding="utf-8") as _f:
        json.dump(_result["Journeys"], _f, indent=2, default=str)
    print(f"{_label}: J={_result['Metrics']['Objective_score']:.6f}, "
          f"{len(_roster)} shifts / {_roster.Driver_ID.nunique()} people; "
          f"{time.perf_counter()-_start:.1f} seconds.", flush=True)

staff_comparison = pd.DataFrame(_staff_rows).set_index("Method")
staff_comparison.to_csv(staff_folder / "performance_comparison.csv")
display(staff_comparison.round(6))
print("Example roster: adaptive seed 11; one row per shift, Driver_ID can repeat.")
display(staff_results["Adaptive seed 11"]["Driver_roster"][[
    "Shift_ID", "Driver_ID", "Vehicle_ID", "Start_clock", "End_clock",
    "Elapsed_shift_hours", "Driving_minutes", "Service_minutes", "Takeover_pretrip_minutes",
    "Required_break_minutes", "Additional_off_duty_idle_minutes", "On_duty_wait_minutes"]].round(3))
_oldpath = Path(save_folder) / "driver_shift_scenario/performance_comparison.csv"
if _oldpath.exists():
    _old = pd.read_csv(_oldpath, index_col=0)
    staff_change = staff_comparison[["Objective_score", "Late_orders", "Driver_shifts", "Distinct_drivers"]].join(
        _old[["Objective_score", "Drivers_in_feasible_roster"]].rename(columns={
            "Objective_score": "Earlier_objective", "Drivers_in_feasible_roster": "Earlier_driver_shifts"}))
    staff_change.to_csv(staff_folder / "change_from_previous_scenario.csv")
    print("Previous and revised scenarios:")
    display(staff_change.round(6))
with (staff_folder / "settings.json").open("w", encoding="utf-8") as _f:
    json.dump({"scenario": "Hypothetical company policy, not legal-compliance certification",
        "shift_elapsed_limit_minutes": 480, "maximum_duty_block_minutes": 240,
        "minimum_break_minutes": 30, "takeover_pretrip_minutes": TAKEOVER_MINUTES,
        "takeover": "Incoming-only duty at a facility; outgoing driver need not wait",
        "minimum_rest_between_reused_shifts_minutes": REST_BETWEEN_SHIFTS_MINUTES,
        "reuse": "Maximum matching of fixed shifts; same facility only, no repositioning",
        "headcount_claim": "Minimum for these fixed shifts under these compatibility rules; not global minimum staffing",
        "scope": "Routing updated for takeover/break delays; shift-to-person assignment performed afterward",
        "remaining_assumptions": ["Fresh reserve drivers prepositioned at shift starts",
            "Initial drivers rested", "No weekly history", "No staffing cost objective",
            "Vehicle may remain parked without its outgoing driver awaiting takeover"],
        "break_reporting": "Each qualifying off-duty block split into first 30 required minutes and additional idle rest",
        "weights": [w_D, w_W, w_L], "scales": [D_ref, W_ref, L_scale]}, _f, indent=2)
print("All route, loading, dock, objective, shift, break, coverage and driver-reuse checks passed.")
print("Saved in:", staff_folder.resolve())
print(f"Total runtime: {time.perf_counter()-_staff_start:.1f} seconds.")
