"""Record whether altered report-only fields are rejected by current validation."""
from pathlib import Path
from copy import deepcopy
import json
import sys

REV = Path(__file__).resolve().parents[1]
ROOT = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
sys.path.insert(0, str(ROOT / 'tests'))
import test_service_binding as fixture

if __name__ == '__main__':
    fixture.ServiceBindingTests.setUpClass()
    try:
        result, ns = fixture.ServiceBindingTests.result, fixture.ServiceBindingTests.ns
        altered_order = deepcopy(result)
        altered_order['Order_results'].loc[altered_order['Order_results'].index[0], 'Completion_minutes'] += 1
        altered_site = deepcopy(result)
        idx = altered_site['Driver_roster'].index[0]
        current = altered_site['Driver_roster'].loc[idx, 'End_factory_ID']
        altered_site['Driver_roster'].loc[idx, 'End_factory_ID'] = 'COMPANY-A' if current != 'COMPANY-A' else 'COMPANY-B'
        rows = []
        for name, r in [('altered_order_summary', altered_order), ('altered_shift_end_site', altered_site)]:
            try:
                ns['validate_staff_result'](r)
                rows.append({'case': name, 'rejected': False})
            except Exception as exc:
                rows.append({'case': name, 'rejected': True, 'error': str(exc)})
        out = REV / 'audit/phase2'
        out.mkdir(exist_ok=True)
        name = sys.argv[1] if len(sys.argv) > 1 else 'output_records_before_fix.json'
        (out / name).write_text(json.dumps(rows, indent=2), encoding='utf-8')
        print(json.dumps(rows, indent=2))
    finally:
        fixture.ServiceBindingTests.tearDownClass()
