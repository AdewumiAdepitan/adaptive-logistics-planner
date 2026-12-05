"""Reject inconsistent saved decisions even when summary values look plausible."""
from copy import deepcopy
import unittest
import test_service_binding as fixtures


class ScheduleIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.ServiceBindingTests.setUpClass()
        cls.result = fixtures.ServiceBindingTests.result
        cls.engine = fixtures.ServiceBindingTests.engine
        cls.ns = fixtures.ServiceBindingTests.ns

    @classmethod
    def tearDownClass(cls):
        fixtures.ServiceBindingTests.tearDownClass()

    def reject_schedule(self, result, message):
        with self.assertRaisesRegex(ValueError, message):
            self.engine['v2_validate_schedule_integrity'](result)

    def test_input_distance_checked(self):
        r = deepcopy(self.result)
        r['Movements'].loc[r['Movements'].index[0], 'Distance_km'] += 1
        self.reject_schedule(r, 'distance disagrees with input')

    def test_input_travel_duration_checked(self):
        r = deepcopy(self.result)
        r['Movements'].loc[r['Movements'].index[0], 'Arrival_minutes'] += 1
        self.reject_schedule(r, 'duration disagrees with input')

    def test_installed_dock_count_checked(self):
        r = deepcopy(self.result)
        r['Schedule'].loc[r['Schedule'].index[0], 'Dock_number'] = 999
        self.reject_schedule(r, 'exceeds installed')

    def test_handling_occupancy_checked(self):
        r = deepcopy(self.result)
        r['Schedule'].loc[r['Schedule'].index[0], 'Dock_free_minutes'] += 1
        self.reject_schedule(r, 'approach or handling')

    def test_duplicate_scheduled_visit_checked(self):
        r = deepcopy(self.result)
        import pandas as pd
        r['Schedule'] = pd.concat([r['Schedule'], r['Schedule'].iloc[[0]]])
        self.reject_schedule(r, 'Duplicate scheduled visit')

    def test_dispatch_release_checked(self):
        r = deepcopy(self.result)
        j = next(j for j in r['Journeys'].values() if j['Job_IDs'] == ['ORDER-001_load_01'])
        j['Dispatch_minutes'] = -1
        self.reject_schedule(r, 'precedes vehicle availability')

    def test_nonfinite_time_checked(self):
        r = deepcopy(self.result)
        r['Schedule'].loc[r['Schedule'].index[0], 'Arrival_minutes'] = float('nan')
        self.reject_schedule(r, 'Invalid nonnegative')

    def test_valid_full_driver_result_accepted(self):
        self.ns['validate_staff_result'](deepcopy(self.result))

    def test_declared_shift_span_checked(self):
        r = deepcopy(self.result)
        r['Driver_roster'].loc[r['Driver_roster'].index[0], 'Elapsed_shift_minutes'] += 1
        with self.assertRaisesRegex(ValueError, 'disagrees with actual'):
            self.ns['validate_staff_result'](r)

    def test_actual_shift_span_checked(self):
        r = deepcopy(self.result)
        idx = r['Driver_roster'].index[0]
        r['Driver_roster'].loc[idx, 'Shift_end_minutes'] = float(r['Driver_roster'].loc[idx, 'Shift_start_minutes']) + 481
        with self.assertRaisesRegex(ValueError, 'eight-hour policy'):
            self.ns['validate_staff_result'](r)

    def test_unknown_activity_shift_checked(self):
        r = deepcopy(self.result)
        r['Driver_activity'].loc[r['Driver_activity'].index[0], 'Shift_ID'] = 'UNKNOWN'
        with self.assertRaisesRegex(ValueError, 'unique known shifts'):
            self.ns['validate_staff_result'](r)

    def test_takeover_actual_duration_checked(self):
        r = deepcopy(self.result)
        idx = r['Driver_activity'].index[r['Driver_activity'].Activity == 'Takeover_pretrip'][0]
        r['Driver_activity'].loc[idx, 'End_minutes'] -= 1
        with self.assertRaisesRegex(ValueError, 'first ten shift minutes'):
            self.ns['validate_staff_result'](r)

    def test_order_report_matches_item_completions(self):
        r = deepcopy(self.result)
        r['Order_results'].loc[r['Order_results'].index[0], 'Completion_minutes'] += 1
        with self.assertRaisesRegex(ValueError, 'order summary disagrees'):
            self.ns['validate_staff_result'](r)

    def test_shift_report_matches_final_location(self):
        r = deepcopy(self.result)
        idx = r['Driver_roster'].index[0]
        old = r['Driver_roster'].loc[idx, 'End_factory_ID']
        r['Driver_roster'].loc[idx, 'End_factory_ID'] = 'COMPANY-A' if old != 'COMPANY-A' else 'COMPANY-B'
        with self.assertRaisesRegex(ValueError, 'end facility disagrees'):
            self.ns['validate_staff_result'](r)


if __name__ == '__main__':
    unittest.main()
