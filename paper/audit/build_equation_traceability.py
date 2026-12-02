"""Maintain a reviewed equation-to-code index; check anchors and label coverage."""
from pathlib import Path
import csv
import hashlib
import json
import re

REV = Path(__file__).resolve().parents[1]
ROOT = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
OUT = REV / 'audit/phase2'

# Each entry records reviewed enforcement, not a claim that source-text matching
# proves correctness. Anchors only keep the human review's references resolvable.
GROUPS = [
('distance fulfilment lateness objective', 'Performance measures and weighted target',
 [('engine/standard_reversal_search_v2.py','def measures('),('engine/standard_reversal_search_v2.py','def v2_objective('),('engine/standard_reversal_search_v2.py','def v2_validate(')],
 'Sum physical movement distances; order max completion minus release; positive deadline overrun over all orders; fixed scales and weights. Final validation recalculates metrics.',
 'test_preferences; phase1 archive metric/service checks',
 'Direct rules do not minimize J; heuristics compare a restricted set of queues. Fixed full-instance order count is used even in known-work forecasts.'),
('weights','Admissible objective settings', [('routing_engine.py','def make_engine(')],
 'Reject nonfinite/negative weights, sum not one and nonpositive references.', 'test_inputs; test_preferences', 'Objective preferences are settings, not operator-selection weights or monetary costs.'),
('assignment complete-service binary job-together','Assignment and indivisible fixed-job service',
 [('engine/standard_reversal_search_v2.py','def v2_validate_service_binding('),('engine/standard_reversal_search_v2.py','def dispatch('),('engine/notebook_helpers.py','def make_order_loads(')],
 'Queue membership encodes binary x; visits encode binary y. Final validator binds each declared job to its exact once-loaded/unloaded item set and common visits.',
 'test_service_binding; phase1/checks.py; independent 72-execution checks',
 'No binary matrix is instantiated by an exact solver. Fixed partitions are built in item row order; alternatives are not searched.'),
('pickup-location delivery-location precedence','Required sites and pickup-before-delivery', [('engine/notebook_helpers.py','def check_item_sequence(')],
 'Required input pickup/delivery sites; unloading requires the item aboard, and repeated collection is rejected.',
 'phase1/checks.py wrong-site and precedence mutations', 'Visits can repeat; no compulsory depot return.'),
('initial-state continuity waiting','Travel, availability and route continuity',
 [('engine/standard_reversal_search_v2.py','def v2_validate_schedule_integrity('),('engine/driver_shift_scenario.py','def leg('),('engine/driver_shift_scenario.py','def process(')],
 'Incoming leg starts at prior facility; departs after availability/service; arrival equals departure plus input duration. Driver readiness and dock waiting may delay work.',
 'test_schedule_integrity; test_dispatch_policies; full archived validators',
 'Raw travel time is seconds, divided by 60 in get_travel. All model times are minutes. h is global per vehicle in the paper and journey-local in raw output.'),
('load-update capacity lifo','Load recurrence, capacity and stack access', [('engine/notebook_helpers.py','def check_vehicle_loading('),('engine/notebook_helpers.py','def make_nested_job_visits(')],
 'Start with empty stack; add/remove positive item demand after each handling action; unloading must remove stack top; complete service empties journey.',
 'phase1/checks.py capacity boundaries and FIFO mutation; 72 archive action checks',
 'Nested pickup-then-reverse-delivery groups are stricter than general LIFO feasibility. Homogeneous capacities are required.'),
('eligibility release dispatch-release','Release and dispatch eligibility', [('routing_engine.py','orders["Eligible"] ='),('engine/standard_reversal_search_v2.py','def dispatch('),('engine/standard_reversal_search_v2.py','def v2_validate_schedule_integrity(')],
 'Eligibility is ceil(release/10)*10; dispatch requires pending eligible jobs; loading follows dispatch and nonnegative travel/approach.',
 'test_policy_boundaries release-rounding test; phase1 dispatch tests', 'No loading-start solver variable is independently searched.'),
('approach handling service-end item-completion','Sequential dock handling and item finish', [('engine/standard_reversal_search_v2.py','def v2_route('),('engine/notebook_helpers.py','def get_item_completions('),('engine/standard_reversal_search_v2.py','def v2_validate_schedule_integrity(')],
 'Approach 30 minutes, unload listed items sequentially, then load; visit duration sums approach and all handling; independently recalculate unloading finish.',
 'test_schedule_integrity handling mutation; full archived validators', 'Service is an uninterrupted duty segment. A segment longer than 240 minutes is rejected rather than interrupted.'),
('docks','Shared installed dock capacity', [('engine/driver_shift_scenario.py','def process('),('engine/standard_reversal_search_v2.py','def v2_validate_schedule_integrity(')],
 'Process arrival/readiness events in time order; reserve earliest available dock after readiness; validate installed dock range and no same-dock interval overlap.',
 'test_schedule_integrity installed-dock mutation; full archived validators', 'Half-open intervals permit adjacent reservations. Feasibility validation does not certify globally best dock timing.'),
('order-completion order-lateness completion-lateness','Complete orders and soft deadlines', [('engine/standard_reversal_search_v2.py','def order_rows('),('engine/notebook_helpers.py','def summarize_order_completions('),('engine/standard_reversal_search_v2.py','Reported order summary has')],
 'Completion is maximum unloading finish of every order item; lateness is max(0, completion-deadline). Final reported order rows must match this calculation.',
 'test_schedule_integrity order-report mutation; full archived validators', 'All orders must finish; late orders remain feasible. Number of late orders is not an objective term.'),
('commitments','Observed work and fixed dispatched journeys', [('engine/standard_reversal_search_v2.py','def known_copy('),('dispatch_v4.py','def rollout('),('dispatch_v4.py','def run_joint(')],
 'Filter unreleased pending jobs from copied fleet; route/repair operators enumerate known job IDs; preserve already assigned journeys, events and calendars. Commit next journeys jointly and check continuation score.',
 'test_policy_boundaries known-copy/future-deadline/commitment tests; test_dispatch_policies',
 'Full replay data and fixed total-order denominator exist outside the filtered state. These tests support absence of future request-detail use in tested cases, not a formal information-security proof.'),
('shift-span activity-within-shift','Elapsed shift and activity containment', [('engine/driver_shift_scenario.py','def ready('),('engine/driver_shift_scenario_v2.py','def validate_staff_result(')],
 'Construct replacement shift if work would exceed 480 minutes; actual start/end and activity containment validated; no overlapping duties.',
 'test_policy_boundaries 480 boundary; test_schedule_integrity actual/declared span mutations', 'Breaks count in elapsed shift; initially rested, prepositioned reserves assumed.'),
('takeover','Incoming takeover/pretrip', [('engine/driver_shift_scenario_v2.py','class StaffFleet('),('engine/driver_shift_scenario_v2.py','Incoming takeover must')],
 'New crew receives ten minutes of takeover before other work; final activity block must start at shift start and last ten minutes.',
 'test_policy_boundaries 240-inclusive-takeover; test_schedule_integrity takeover mutation', 'Incoming-only duty; outgoing driver need not remain for a simultaneous handover.'),
('break-duration duty-limit','Duty-block anchor and qualifying off duty', [('engine/driver_shift_scenario.py','def ready('),('engine/driver_shift_scenario.py','def work('),('engine/driver_shift_scenario_v2.py','def staff_refine_result('),('engine/driver_shift_scenario_v2.py','def validate_staff_result(')],
 'At most 240 minutes since shift start or qualifying break end. Facility breaks are 30 minutes plus any continuous extra off-duty idle. On-duty waiting and takeover count toward the block.',
 'test_policy_boundaries exact240/next-work/break-idle/overlong-segment tests; full archived validators', 'Break timing is constructed, not continuously optimized; no mid-leg or mid-service interruption.'),
('driver-rest','Same-site driver reuse', [('engine/driver_shift_scenario_v2.py','def staff_match_shifts('),('engine/driver_shift_scenario_v2.py','def validate_staff_result(')],
 'Compatibility edges require at least 600 minutes rest and equal end/start sites; augmenting-path matching gives minimum path cover of fixed positive-duration shifts. Reused people rechecked by time/site.',
 'test_policy_boundaries exact600/below600/different-site; shift-end-site mutation; full archived validators', 'Minimum people for fixed generated shifts, not a joint routing/staffing optimum. No driver repositioning or weekly history.'),
('resource-extension fleet-extension','Entered dock and fleet additions', [('planner.py','def prepare(')],
 'Validate positive quantities for specified entries (omission means zero); copy inputs; add dock counts; create unique vehicle IDs with common capacity and entered site/availability.',
 'test_inputs quantity/original-data tests; test_company_workflow upgrade tests', 'No new facilities, prices, budget allocation or automatic infrastructure-site selection.'),
('upgrade-objective','Planning target with entered resources', [('planner.py','def run_plan('),('routing_engine.py','def optimize(')],
 'Run the same chosen methods/weights/scales with the copied upgraded data; search still uses constructed schedules and fixed job partitions.',
 'test_company_workflow; test_preferences; archived resource manifests', 'The displayed minimum is the desired problem target; returned values are best found, not certified global minima.'),
('upgrade-retention upgrade-improvement','Fresh result versus retained feasible baseline', [('planner.py','use_new=new<old-1e-9'),('planner.py',"'Retained_improvement_percent'")],
 'Retain baseline unless fresh score improves by more than 1e-9; revalidate retained plan against upgraded resources; report fresh and retained results separately.',
 'test_company_workflow baseline reuse; test_preferences matched comparisons', 'Zero-baseline percentages are coded as zero in UI output; mathematically undefined. Article states J0>0. Sub-1e-9 differences are treated as ties for plan selection.'),
]

def aux_labels(path):
    return dict(re.findall(r'\\newlabel\{(eq:[^}]+)\}\{\{([^}]+)\}', path.read_text(encoding='utf-8')))

def locate(path, anchor):
    lines = (ROOT / path).read_text(encoding='utf-8').splitlines()
    found = [i for i, line in enumerate(lines, 1) if anchor in line]
    if not found:
        raise ValueError(f'Missing source anchor: {path}: {anchor}')
    return f'{path}:{found[0]}'

if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    main = aux_labels(REV / 'main.aux')
    supp = aux_labels(REV / 'supplement.aux')
    files = [REV / 'sections/04_mathematical_formulation.tex', REV / 'supplement/S1_expanded_formulation.tex']
    labels = set().union(*(set(re.findall(r'\\label\{(eq:[^}]+)\}', p.read_text(encoding='utf-8'))) for p in files))
    rows = []
    for short_labels, requirement, anchors, enforcement, evidence, limitation in GROUPS:
        refs = '; '.join(locate(p, a) for p, a in anchors)
        for label in short_labels.split():
            key = 'eq:' + label
            rows.append({'label':key, 'main_equation':main.get(key,''), 'supplement_equation':supp.get(key,''),
                         'requirement':requirement, 'code_references':refs,
                         'enforcement':enforcement, 'evidence':evidence, 'scope_or_limitation':limitation})
    mapped = {r['label'] for r in rows}
    assert mapped == labels, {'unmapped': sorted(labels-mapped), 'extra':sorted(mapped-labels)}
    with (OUT / 'equation_traceability.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    sources = [p for p in ROOT.rglob('*.py') if not any(x in {'runs','validation','__pycache__'} for x in p.relative_to(ROOT).parts)]
    summary={'reviewed_labels':len(rows),'main_labelled_equations':len(set(main)&labels),
             'supplement_labelled_equations':len(set(supp)&labels),'all_formulation_labels_mapped':True,
             'unlabelled_main_relation':'Fleet union/disjointness row between resource-extension and fleet-extension; included in the fleet-extension review.',
             'source_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
             'note':'Human equation/code review with checked source anchors and label coverage; not an automated equivalence proof.'}
    (OUT/'traceability_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k!='source_hashes'},indent=2))
