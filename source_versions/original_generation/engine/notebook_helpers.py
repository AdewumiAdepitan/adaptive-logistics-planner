"""Frozen, reviewed routing helpers; no notebook is read at runtime."""
from copy import deepcopy
import pandas as pd

def get_travel(start_id, end_id):
    # Check that both facilities exist, including for same-facility requests.
    if start_id not in factory_lookup.index:
        raise ValueError(f"Unknown starting facility: {start_id}")

    if end_id not in factory_lookup.index:
        raise ValueError(f"Unknown destination facility: {end_id}")

    # No journey is required within the same facility.
    if start_id == end_id:
        return {"Distance_km": 0.0, "Travel_minutes": 0.0}

    # Retrieve the supplied connection and convert seconds to minutes.
    connection = travel_lookup.loc[(start_id, end_id), :]

    return {
        "Distance_km": float(connection["distance"]),
        "Travel_minutes": float(connection["time"]) / 60
    }

def check_item_sequence(visits):
    onboard = set()
    collected = set()
    delivered = set()

    for visit in visits:
        factory_id = visit["Factory_ID"]

        # Reject visits to unknown facilities.
        if factory_id not in factory_lookup.index:
            raise ValueError(f"Unknown facility: {factory_id}")

        # Unload before collecting new goods at this visit.
        for item_id in visit["Unload_items"]:
            if item_id not in onboard:
                raise ValueError(f"Item not onboard for delivery: {item_id}")

            if item_lookup.loc[item_id, "Delivery_ID"] != factory_id:
                raise ValueError(f"Wrong delivery facility: {item_id}")

            onboard.remove(item_id)
            delivered.add(item_id)

        for item_id in visit["Load_items"]:
            if item_id not in item_lookup.index:
                raise ValueError(f"Unknown item: {item_id}")

            if item_id in collected:
                raise ValueError(f"Item collected more than once: {item_id}")

            if item_lookup.loc[item_id, "Pickup_ID"] != factory_id:
                raise ValueError(f"Wrong pickup facility: {item_id}")

            onboard.add(item_id)
            collected.add(item_id)

    # A completed journey must deliver everything it collected.
    if onboard:
        raise ValueError(f"Items still onboard: {sorted(onboard)}")

    return {
        "Items_collected": len(collected),
        "Items_delivered": len(delivered),
        "Handling_sequence_OK": True
    }

def check_vehicle_loading(visits, vehicle_id):
    # First check item locations, duplicates and pickup-before-delivery.
    sequence_result = check_item_sequence(visits)

    if vehicle_id not in vehicle_lookup.index:
        raise ValueError(f"Unknown vehicle: {vehicle_id}")

    capacity = float(vehicle_lookup.loc[vehicle_id, "capacity"])
    onboard_stack = []
    current_load = 0.0
    peak_load = 0.0

    for visit in visits:
        # Unload only the last item loaded that remains aboard.
        for item_id in visit["Unload_items"]:
            if not onboard_stack or onboard_stack[-1] != item_id:
                raise ValueError(f"LIFO unloading violation: {item_id}")

            onboard_stack.pop()
            current_load -= float(item_lookup.loc[item_id, "Demand"])

        # Load items in the specified order and check capacity each time.
        for item_id in visit["Load_items"]:
            onboard_stack.append(item_id)
            current_load += float(item_lookup.loc[item_id, "Demand"])

            if current_load > capacity + 1e-8:
                raise ValueError(
                    f"Capacity exceeded: load {current_load}, limit {capacity}"
                )

            peak_load = max(peak_load, current_load)

    return {
        **sequence_result,
        "Vehicle_ID": vehicle_id,
        "Capacity": capacity,
        "Peak_load": peak_load,
        "Capacity_OK": True,
        "LIFO_OK": True
    }

def get_visit_handling(visit):

    # Add the unloading durations of all items delivered at this visit.
    unloading = sum(
        float(item_lookup.loc[item_id, "Unloading_minutes"])
        for item_id in visit["Unload_items"]
    )

    # Add the loading durations of all items collected at this visit.
    loading = sum(
        float(item_lookup.loc[item_id, "Loading_minutes"])
        for item_id in visit["Load_items"]
    )

    return {
        "Unloading_minutes": unloading,
        "Loading_minutes": loading,
        "Total_handling_minutes": unloading + loading
    }

def get_visit_release(visit):

    # A visit without pickups has no order-release restriction.
    if not visit["Load_items"]:
        return 0.0

    # Use the latest release time among the items collected together.
    return max(
        float(item_lookup.loc[item_id, "Release_minutes"])
        for item_id in visit["Load_items"]
    )

def reserve_dock(calendar, factory_id, arrival, occupancy_minutes):

    # Retrieve the next available time of every dock at this facility.
    available_times = calendar[factory_id]

    # Find the dock that becomes available first.
    dock_index = min(
        range(len(available_times)),
        key=lambda index: available_times[index]
    )

    # Service can begin only after both the vehicle and dock are available.
    start = max(arrival, available_times[dock_index])
    finish = start + occupancy_minutes

    # Update this dock's availability for subsequent vehicles.
    available_times[dock_index] = finish

    return {
        "Dock_number": dock_index + 1,
        "Arrival_minutes": arrival,
        "Dock_start_minutes": start,
        "Waiting_minutes": start - arrival,
        "Dock_free_minutes": finish
    }

def get_dock_occupancy(visit):
    handling = get_visit_handling(visit)

    return (
        DOCK_APPROACH_MINUTES
        + handling["Total_handling_minutes"]
    )

def get_item_completions(visit, dock_start):

    # Handling begins after the benchmark's dock approach time.
    clock = dock_start + DOCK_APPROACH_MINUTES
    completion_rows = []

    # Process deliveries in their specified unloading order.
    for item_id in visit["Unload_items"]:
        item = item_lookup.loc[item_id]

        # Advance the clock by this item's unloading duration.
        clock += float(item["Unloading_minutes"])

        completion_rows.append({
            "Item_ID": item_id,
            "Order_ID": item["Order_ID"],
            "Completion_minutes": clock
        })

    return completion_rows

def summarize_order_completions(completions):

    # Each item must have exactly one completion record.
    assert completions["Item_ID"].is_unique, "Duplicate item completions."

    rows = []

    for order_id, group in completions.groupby("Order_ID"):

        # Find every item belonging to this order in our prepared data.
        expected_items = items.loc[items["Order_ID"] == order_id]
        assert not expected_items.empty, f"Unknown order: {order_id}"

        assert set(group["Item_ID"]) == set(expected_items["Item_ID"]), \
            f"Missing or unexpected items for order: {order_id}"

        # An order finishes when its last item finishes unloading.
        completion = float(group["Completion_minutes"].max())
        release = float(expected_items["Release_minutes"].iloc[0])
        deadline = float(expected_items["Deadline_minutes"].iloc[0])

        rows.append({
            "Order_ID": order_id,
            "Items_delivered": len(group),
            "Release_minutes": release,
            "Deadline_minutes": deadline,
            "Completion_minutes": completion,
            "Fulfilment_minutes": completion - release,
            "Lateness_minutes": max(0.0, completion - deadline)
        })

    return pd.DataFrame(rows)

def make_order_loads(order_id, capacity):
    # Retrieve this order's individual items.
    order_items = items.loc[items["Order_ID"] == order_id]

    if order_items.empty:
        raise ValueError(f"Unknown order: {order_id}")

    loads = []
    current_load = []
    current_demand = 0.0

    for _, item in order_items.iterrows():
        item_id = item["Item_ID"]
        demand = float(item["Demand"])

        # A single item must fit without being physically divided.
        if demand > capacity:
            raise ValueError(f"Item exceeds vehicle capacity: {item_id}")

        # Start another load when adding this item would exceed capacity.
        if current_demand + demand > capacity + 1e-8:
            loads.append(current_load)
            current_load = []
            current_demand = 0.0

        current_load.append(item_id)
        current_demand += demand

    # Retain the final load.
    if current_load:
        loads.append(current_load)

    return loads

def conventional_policy(eligible_jobs, idle_vehicle_states):
    # Give earlier eligible jobs priority, with consistent tie-breaking.
    ordered_jobs = sorted(
        eligible_jobs,
        key=lambda job: (job["Eligible_minutes"], job["Job_ID"])
    )

    for job in ordered_jobs:
        candidates = []

        for vehicle_id, state in idle_vehicle_states.items():
            capacity = float(
                vehicle_lookup.loc[vehicle_id, "capacity"]
            )

            # Consider only vehicles that can carry this complete job.
            if job["Demand"] > capacity + 1e-8:
                continue

            # Compare empty travel from each idle vehicle to pickup.
            leg = get_travel(
                state["Factory_ID"],
                job["Pickup_ID"]
            )

            candidates.append((
                leg["Distance_km"],
                vehicle_id
            ))

        if candidates:
            # Choose the nearest vehicle; resolve equal distances by ID.
            distance, vehicle_id = min(candidates)

            return {
                "Job_ID": job["Job_ID"],
                "Vehicle_ID": vehicle_id,
                "Empty_distance_km": distance
            }

    # No available assignment under this policy.
    return None

def make_nested_job_visits(job_ids):
    if not job_ids:
        return []

    if len(job_ids) != len(set(job_ids)):
        raise ValueError("A job appears more than once.")

    selected_jobs = [
        baseline_job_lookup[job_id] for job_id in job_ids
    ]

    visits = []

    # Add pickups in the requested job order.
    for job in selected_jobs:
        visits.append({
            "Factory_ID": job["Pickup_ID"],
            "Unload_items": [],
            "Load_items": job["Items"].copy()
        })

    # Reverse both job order and item order for LIFO delivery.
    for job in reversed(selected_jobs):
        visits.append({
            "Factory_ID": job["Delivery_ID"],
            "Unload_items": job["Items"][::-1],
            "Load_items": []
        })

    # Combine consecutive visits at the same facility when action order permits.
    # Keep separate visits if merging would place unloading before its pickup.
    combined = []

    for visit in visits:
        can_merge = (
            bool(combined)
            and combined[-1]["Factory_ID"] == visit["Factory_ID"]
            and not (
                combined[-1]["Load_items"] and visit["Unload_items"]
            )
        )

        if can_merge:
            combined[-1]["Unload_items"].extend(visit["Unload_items"])
            combined[-1]["Load_items"].extend(visit["Load_items"])
        else:
            combined.append(deepcopy(visit))

    return combined

def journey_distance_from(origin, visits):
    # Calculate all travel from the vehicle's current location.
    total = 0.0

    for visit in visits:
        destination = visit["Factory_ID"]
        total += get_travel(origin, destination)["Distance_km"]
        origin = destination

    return total

def same_pickup_pair_policy(eligible_jobs, idle_vehicle_states):
    # Begin with the job and vehicle selected by the conventional rule.
    first_choice = conventional_policy(
        eligible_jobs, idle_vehicle_states
    )

    if first_choice is None:
        return None

    vehicle_id = first_choice["Vehicle_ID"]
    first_id = first_choice["Job_ID"]
    available_jobs = {
        job["Job_ID"]: job for job in eligible_jobs
    }
    first_job = available_jobs[first_id]

    origin = idle_vehicle_states[vehicle_id]["Factory_ID"]
    capacity = float(vehicle_lookup.loc[vehicle_id, "capacity"])

    selected_ids = [first_id]
    best_saving = 0.0

    # Examine possible partners in a reproducible order.
    for partner in sorted(eligible_jobs, key=lambda job: job["Job_ID"]):
        partner_id = partner["Job_ID"]

        if partner_id == first_id:
            continue

        if partner["Pickup_ID"] != first_job["Pickup_ID"]:
            continue

        if first_job["Demand"] + partner["Demand"] > capacity + 1e-8:
            continue

        # Reference alternative: serve these jobs separately with this vehicle.
        separate_visits = (
            make_nested_job_visits([first_id])
            + make_nested_job_visits([partner_id])
        )
        separate_distance = journey_distance_from(
            origin, separate_visits
        )

        # Try both loading orders; deliveries follow the reverse order for LIFO.
        for ordered_ids in [
            [first_id, partner_id],
            [partner_id, first_id]
        ]:
            combined_visits = make_nested_job_visits(ordered_ids)
            check_vehicle_loading(combined_visits, vehicle_id)

            combined_distance = journey_distance_from(
                origin, combined_visits
            )
            saving = separate_distance - combined_distance

            if saving > best_saving + 1e-8:
                best_saving = saving
                selected_ids = ordered_ids

    return {
        "Job_IDs": selected_ids,
        "Vehicle_ID": vehicle_id
    }
