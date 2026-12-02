# Company CSV format

Select a **folder containing six CSV files**, using exactly the names and column headers below. This is a prepared-data interface; arbitrary spreadsheets with other schemas are not automatically translated. Copy the six headers in `csv_templates/` and fill them with company data. The files in `data/` are the Huawei example, not a default silently substituted for missing company data.

All IDs are strings. Keep leading zeros, and use matching IDs across files. Distances are kilometres. Releases, deadlines, handling durations and vehicle availability are minutes; **the raw `time` column in `travel.csv` is seconds**, following the source travel schema. The evaluator divides this column by 60 exactly once. For example, enter `1200` for a 20-minute trip, not `20`. Releases, deadlines and vehicle availability share one time origin, such as midnight at the start of the planning horizon. Convert clock dates to minutes from that origin before importing. Time values may exceed 1440 for later days. Demands and capacities must use one common quantity unit.

## Sites: factories.csv

| Column | Meaning |
|---|---|
| factory_id | Unique existing site ID, including depots/warehouses involved in travel or initial vehicle locations |
| port_num | Installed shared docks; positive integer |

The name `factory_id` is retained for schema compatibility; a site can represent a warehouse, depot or customer facility. Resource tests can add docks at existing sites. Introducing a new site requires new validated network data and is not an infrastructure option in this release.

## Orders: orders.csv

| Column | Meaning |
|---|---|
| order_id | Unique order ID |
| pickup_id | Pickup site ID |
| delivery_id | Delivery site ID |
| demand | Total order demand, equal to the sum of its item demands |
| Release_minutes | When the order becomes known/available |
| Deadline_minutes | Soft delivery deadline, no earlier than release |

## Indivisible items: items.csv

| Column | Meaning |
|---|---|
| Item_ID | Unique item ID |
| Order_ID | Matching order ID |
| Pickup_ID, Delivery_ID | Same pickup/delivery as the order |
| Demand | Positive indivisible item quantity; must fit one vehicle |
| Release_minutes, Deadline_minutes | Exactly match the order |
| Loading_minutes, Unloading_minutes | Nonnegative item handling durations |

An order may contain several items. Its demand must match their sum. Oversized orders are split into fixed whole-item loads by the existing partition rule. Alternative partitions are not optimized. The loading discipline is LIFO and may not represent every business operation.

## Directed travel: travel.csv

| Column | Meaning |
|---|---|
| start_factory_id, end_factory_id | Existing origin/destination site IDs |
| distance | Nonnegative road distance, kilometres |
| time | Nonnegative travel duration, seconds; converted to minutes by the evaluator |

Provide one unique row for **every directed pair of distinct listed sites**. Opposite directions can have different values. Self-travel is zero and does not require a diagonal row. Missing connections must be resolved during preparation; the model does not infer roads or call a mapping service.

## Fleet: vehicles.csv

| Column | Meaning |
|---|---|
| car_num | Unique vehicle ID |
| capacity | Positive carrying capacity |

The current implementation supports a homogeneous fleet with one common capacity; unequal capacities are rejected. New vehicles use that capacity. This release does not model fuel cost, wage cost, or vehicle purchase price.

## Initial states: initial_vehicle_states.csv

| Column | Meaning |
|---|---|
| Vehicle_ID | Vehicle ID matching car_num |
| Initial_factory_ID | Existing starting site |
| Available_minutes | Earliest nonnegative availability in the common time origin |

Provide exactly one state per vehicle. Initially rested drivers are assumed, with prepositioned fresh relief drivers. Drivers, routes and shifts follow the fixed eight-hour policy described in README.md. Driver identities and weekly duty histories are not input files in this version.

## Validation and objective references

Required tables cannot be empty. IDs must be unique where specified, all references must exist, and numeric values must be finite and nonnegative. Dock counts and resource additions must be whole numbers. An invalid file produces a message before optimization.

By default, a conventional dispatch run on **this company's data** supplies its distance and mean-fulfilment normalization scales, each floored at 1. Lateness uses a documented 240-minute reference. The values are saved and fixed across all compared methods and the optional upgrade. Conventional calibration itself does not optimize by those scores; its route does not depend on the placeholder weights/scales. A separate calibration run is recorded in the manifest. For research reproduction, explicit positive scales can be supplied instead.

Only select data that matches these operating assumptions. The fixed eight-hour shift and break rules apply to every method; the implementation does not automatically accommodate different splitting, loading or network rules simply because the CSV columns match.
