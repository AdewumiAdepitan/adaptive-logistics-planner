"""Public, notebook-independent API for the verified routing/staffing engine."""
from pathlib import Path
from copy import deepcopy
import ast
import math
import json
import time
import pandas as pd

ROOT = Path(__file__).resolve().parent
VERSION = "1.0.1-service-validation"
FILES = ["factories.csv", "orders.csv", "items.csv", "travel.csv",
         "vehicles.csv", "initial_vehicle_states.csv"]


def _columns(frame, names, filename):
    missing = set(names) - set(frame.columns)
    if missing:
        raise ValueError(f"{filename}: missing columns {sorted(missing)}")


def _numbers(frame, names, filename, positive=False):
    for name in names:
        values = pd.to_numeric(frame[name], errors="raise")
        if not values.map(math.isfinite).all() or (values < 0).any():
            raise ValueError(f"{filename}: {name} must be finite and nonnegative")
        if positive and (values <= 0).any():
            raise ValueError(f"{filename}: {name} must be positive")
        frame[name] = values


def load_dataset(directory):
    """Read the documented six-table prepared-data format; fail on bad inputs."""
    directory = Path(directory).resolve()
    dtypes = {
        "factories.csv": {"factory_id": str},
        "orders.csv": {"order_id": str, "pickup_id": str, "delivery_id": str},
        "items.csv": {"Item_ID": str, "Order_ID": str, "Pickup_ID": str, "Delivery_ID": str},
        "travel.csv": {"start_factory_id": str, "end_factory_id": str},
        "vehicles.csv": {"car_num": str},
        "initial_vehicle_states.csv": {"Vehicle_ID": str, "Initial_factory_ID": str},
    }
    data = {name: pd.read_csv(directory / name, dtype=dtypes[name]) for name in FILES}
    required = {
        "factories.csv": ["factory_id", "port_num"],
        "orders.csv": ["order_id", "pickup_id", "delivery_id", "demand", "Release_minutes", "Deadline_minutes"],
        "items.csv": ["Item_ID", "Order_ID", "Pickup_ID", "Delivery_ID", "Demand", "Release_minutes", "Deadline_minutes", "Loading_minutes", "Unloading_minutes"],
        "travel.csv": ["start_factory_id", "end_factory_id", "distance", "time"],
        "vehicles.csv": ["car_num", "capacity"],
        "initial_vehicle_states.csv": ["Vehicle_ID", "Initial_factory_ID", "Available_minutes"],
    }
    for name, cols in required.items():
        _columns(data[name], cols, name)
        if data[name][cols].isna().any().any() or data[name].empty:
            raise ValueError(f"{name}: required inputs cannot be empty")
    ids = {"factories.csv": "factory_id", "orders.csv": "order_id", "items.csv": "Item_ID",
           "vehicles.csv": "car_num", "initial_vehicle_states.csv": "Vehicle_ID"}
    for filename, key in ids.items():
        if not data[filename][key].is_unique or data[filename][key].str.strip().eq("").any():
            raise ValueError(f"{filename}: {key} must be unique and nonblank")
    _numbers(data["factories.csv"], ["port_num"], "factories.csv", True)
    if not data["factories.csv"].port_num.mod(1).eq(0).all():
        raise ValueError("Dock counts must be integers")
    _numbers(data["vehicles.csv"], ["capacity"], "vehicles.csv", True)
    if data["vehicles.csv"].capacity.nunique() != 1:
        raise ValueError("This version supports a homogeneous fleet with one common vehicle capacity")
    _numbers(data["orders.csv"], ["demand", "Release_minutes", "Deadline_minutes"], "orders.csv")
    _numbers(data["items.csv"], ["Demand", "Release_minutes", "Deadline_minutes", "Loading_minutes", "Unloading_minutes"], "items.csv")
    if data["items.csv"].Demand.le(0).any():
        raise ValueError("Every item must have positive demand")
    _numbers(data["travel.csv"], ["distance", "time"], "travel.csv")
    _numbers(data["initial_vehicle_states.csv"], ["Available_minutes"], "initial_vehicle_states.csv")
    factories = set(data["factories.csv"].factory_id)
    for filename, cols in [("orders.csv", ["pickup_id", "delivery_id"]),
            ("items.csv", ["Pickup_ID", "Delivery_ID"]),
            ("travel.csv", ["start_factory_id", "end_factory_id"]),
            ("initial_vehicle_states.csv", ["Initial_factory_ID"])]:
        for col in cols:
            if not set(data[filename][col]).issubset(factories):
                raise ValueError(f"{filename}: unknown factory in {col}")
    if set(data["vehicles.csv"].car_num) != set(data["initial_vehicle_states.csv"].Vehicle_ID):
        raise ValueError("Provide exactly one initial state for each vehicle")
    travel = data["travel.csv"]
    if travel.duplicated(["start_factory_id", "end_factory_id"]).any():
        raise ValueError("Duplicate directed travel pair")
    pairs = set(zip(travel.start_factory_id, travel.end_factory_id))
    if any((a, b) not in pairs for a in factories for b in factories if a != b):
        raise ValueError("Provide travel for every directed pair of distinct listed factories")
    orders = data["orders.csv"].set_index("order_id")
    items = data["items.csv"]
    if set(items.Order_ID) != set(orders.index):
        raise ValueError("Every order must have items, and every item must refer to an order")
    if (orders.Deadline_minutes < orders.Release_minutes).any():
        raise ValueError("Order deadlines cannot precede releases")
    for oid, group in items.groupby("Order_ID", sort=False):
        order = orders.loc[oid]
        if abs(group.Demand.sum() - float(order.demand)) > 1e-7:
            raise ValueError(f"Order {oid}: item demand does not match order demand")
        for itemcol, ordercol in [("Pickup_ID", "pickup_id"), ("Delivery_ID", "delivery_id"),
                                 ("Release_minutes", "Release_minutes"), ("Deadline_minutes", "Deadline_minutes")]:
            if not group[itemcol].eq(order[ordercol]).all():
                raise ValueError(f"Order {oid}: item {itemcol} disagrees with its order")
    if items.Demand.max() > data["vehicles.csv"].capacity.iloc[0]:
        raise ValueError("An indivisible item is larger than vehicle capacity")
    return data


def site_catalog(data):
    counts = data["orders.csv"].pickup_id.value_counts().add(
        data["orders.csv"].delivery_id.value_counts(), fill_value=0).sort_values(ascending=False)
    lookup = data["factories.csv"].set_index("factory_id")
    return [{"label": f"Site {i+1:02d}", "factory_id": fid, "order_endpoints": int(count),
             "docks": int(lookup.loc[fid, "port_num"])} for i, (fid, count) in enumerate(counts.items())]


def _objective(weights, scales):
    def calculate(distance, fulfilment, lateness):
        return sum(w * float(v) / s for w, v, s in zip(weights,
                   [distance, fulfilment, lateness], scales))
    return calculate


def make_engine(data, weights, scales, search=None):
    """A fresh namespace per resource scenario prevents cache/global leakage."""
    if not __debug__:
        raise RuntimeError("Run the planner without Python -O/-OO: feasibility checks require assertions")
    weights, scales = tuple(map(float, weights)), tuple(map(float, scales))
    if len(weights) != 3 or any(not math.isfinite(w) or w < 0 for w in weights) or abs(sum(weights)-1) > 1e-8:
        raise ValueError("Three nonnegative objective weights must add up to one")
    if len(scales) != 3 or any(not math.isfinite(s) or s <= 0 for s in scales):
        raise ValueError("Three fixed, positive comparison scales are required")
    frames = {name: frame.copy(deep=True) for name, frame in data.items()}
    ns = {"pd": pd, "deepcopy": deepcopy, "display": lambda *args, **kw: None,
        "items": frames["items.csv"], "vehicles": frames["vehicles.csv"],
        "factories": frames["factories.csv"], "orders_overview": frames["orders.csv"],
        "initial_vehicle_states": frames["initial_vehicle_states.csv"],
        "DECISION_INTERVAL_MINUTES": 10.0, "DOCK_APPROACH_MINUTES": 30.0,
        "D_ref": scales[0], "W_ref": scales[1], "L_scale": scales[2],
        "w_D": weights[0], "w_W": weights[1], "w_L": weights[2],
        "calculate_combined_objective": _objective(weights, scales),
        "journey_baseline": {}, "pair_result": {}, "save_folder": ROOT / "runs"}
    ns.update({"item_lookup": ns["items"].set_index("Item_ID"),
               "vehicle_lookup": ns["vehicles"].set_index("car_num"),
               "factory_lookup": ns["factories"].set_index("factory_id"),
               "travel_lookup": frames["travel.csv"].set_index(["start_factory_id", "end_factory_id"])})
    helper = ROOT / "engine/notebook_helpers.py"
    exec(compile(helper.read_text(encoding="utf-8"), str(helper), "exec"), ns)
    orders = ns["orders_overview"].copy()
    orders["Eligible"] = orders.Release_minutes.map(lambda x: math.ceil(x/10)*10.0)
    orders = orders.sort_values(["Eligible", "Release_minutes", "order_id"])
    capacity = float(ns["vehicles"].capacity.iloc[0])
    jobs = []
    for row in orders.to_dict("records"):
        for number, item_ids in enumerate(ns["make_order_loads"](row["order_id"], capacity), 1):
            jobs.append({"Job_ID": f"{row['order_id']}_load_{number:02d}", "Order_ID": row["order_id"],
                "Eligible_minutes": row["Eligible"], "Deadline_minutes": float(row["Deadline_minutes"]),
                "Pickup_ID": row["pickup_id"], "Delivery_ID": row["delivery_id"],
                "Items": item_ids, "Demand": float(ns["item_lookup"].loc[item_ids, "Demand"].sum()),
                "Status": "Pending"})
    ns["baseline_jobs"], ns["baseline_job_lookup"] = jobs, {j["Job_ID"]: j for j in jobs}
    path = ROOT / "engine/driver_shift_scenario_v2.py"
    ns["__file__"] = str(path)
    nodes = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "staff_folder" for t in node.targets):
            break
        nodes.append(node)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), ns)
    engine = ns["_staff_engine"]
    search = search or {}
    engine["ADAPTIVE_ITERATIONS"] = int(search.get("adaptive_iterations", 30))
    engine["V2_MAX_PASSES"] = int(search.get("standard_passes", 50))
    if engine["ADAPTIVE_ITERATIONS"] < 0 or engine["V2_MAX_PASSES"] < 1:
        raise ValueError("Search limits are invalid")
    return ns, engine


def optimize(data, weights, scales, method="adaptive", seeds=(11,), search=None):
    """Return all seeded executions and validated staffing; no file writes."""
    if method not in {"adaptive", "standard", "conventional", "same_pickup"}:
        raise ValueError("Unknown routing method")
    seeds = list(seeds)
    if method == "adaptive" and (not seeds or len(seeds) != len(set(seeds))):
        raise ValueError("Provide distinct random seeds")
    ns, engine = make_engine(data, weights, scales, search)
    runs = []
    for seed in seeds if method == "adaptive" else [None]:
        start = time.perf_counter()
        if method == "adaptive":
            result, planner = engine["run_adaptive"](int(seed))
            log, operators = pd.DataFrame(planner.decisions), pd.DataFrame(planner.log)
        else:
            result, records = engine["v2_run"](search=method == "standard",
                direct_seed=None if method == "standard" else method)
            log, operators = pd.DataFrame(records), pd.DataFrame()
        ns["validate_staff_result"](result)
        runs.append({"seed": seed, "result": result, "decision_log": log,
                     "operator_log": operators, "runtime_seconds": time.perf_counter()-start})
    return runs


def save_execution(run, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for key, value in run["result"].items():
        if isinstance(value, pd.DataFrame):
            value.to_csv(folder / f"{key.lower()}.csv", index=False)
    run["decision_log"].to_csv(folder / "decision_log.csv", index=False)
    if not run["operator_log"].empty:
        run["operator_log"].to_csv(folder / "operator_log.csv", index=False)
    (folder / "journeys.json").write_text(json.dumps(run["result"]["Journeys"], indent=2, default=str), encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(run["result"]["Metrics"], indent=2), encoding="utf-8")
