"""Independent boundary checks for the stated dynamic and driver policies."""
from pathlib import Path
from copy import deepcopy
import importlib.util
import tempfile
import unittest
import pandas as pd
from test_company_workflow import make_company_fixture

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_boundary_planner', ROOT / 'planner.py')
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)


class PolicyBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.api, _ = planner._api('optional_waiting')
        cls.data = cls.api.load_dataset(make_company_fixture(Path(cls.tmp.name) / 'data'))
        cls.ns, cls.engine = cls.api.make_engine(cls.data, [1/3]*3, [10, 100, 240])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fleet(self):
        return self.engine['V2Fleet']()

    def test_duty_block_exactly_240_including_takeover(self):
        sim = self.fleet()
        ready, driver = sim.ready('TRUCK-01', 0, 230, 'COMPANY-A')
        self.assertEqual(ready, 10)
        sim.work(driver, 'Dock_service', ready, ready+230, 'COMPANY-A', 'COMPANY-A')
        self.assertEqual(driver['Last_end'], 240)
        self.assertFalse(any(a['Activity'] == 'Off_duty_break' for a in sim.driver_activity))

    def test_next_work_after_240_requires_break(self):
        sim = self.fleet()
        ready, driver = sim.ready('TRUCK-01', 0, 230, 'COMPANY-A')
        sim.work(driver, 'Dock_service', ready, ready+230, 'COMPANY-A', 'COMPANY-A')
        ready, same = sim.ready('TRUCK-01', 240, 1, 'COMPANY-A')
        self.assertIs(same, driver)
        self.assertEqual(ready, 270)
        rest = sim.driver_activity[-1]
        self.assertEqual((rest['Start_minutes'], rest['End_minutes']), (240, 270))
        self.assertEqual(rest['From_factory_ID'], rest['To_factory_ID'])

    def test_uninterrupted_segment_above_240_rejected(self):
        with self.assertRaisesRegex(ValueError, 'segment exceeds four hours'):
            self.fleet().ready('TRUCK-01', 0, 240.01, 'COMPANY-A')

    def test_segment_240_can_follow_takeover_and_break(self):
        sim = self.fleet()
        ready, driver = sim.ready('TRUCK-01', 0, 240, 'COMPANY-A')
        self.assertEqual(ready, 40)
        sim.work(driver, 'Dock_service', ready, ready+240, 'COMPANY-A', 'COMPANY-A')
        self.assertEqual(driver['Last_end'] - driver['Duty_anchor'], 240)

    def test_work_cannot_extend_existing_shift_beyond_480(self):
        sim = self.fleet()
        ready, driver = sim.ready('TRUCK-01', 0, 230, 'COMPANY-A')
        sim.work(driver, 'Dock_service', ready, ready+230, 'COMPANY-A', 'COMPANY-A')
        ready, same = sim.ready('TRUCK-01', 240, 200, 'COMPANY-A')
        sim.work(same, 'Dock_service', ready, ready+200, 'COMPANY-A', 'COMPANY-A')
        ready, replacement = sim.ready('TRUCK-01', 470, 20, 'COMPANY-A')
        self.assertIsNot(replacement, driver)
        self.assertEqual(ready, 480)
        self.assertEqual(driver['Last_end'], 470)

    def test_parked_idle_time_can_supply_facility_break(self):
        sim = self.fleet()
        ready, driver = sim.ready('TRUCK-01', 0, 10, 'COMPANY-A')
        sim.work(driver, 'Dock_service', ready, ready+10, 'COMPANY-A', 'COMPANY-A')
        ready, same = sim.ready('TRUCK-01', 300, 10, 'COMPANY-A')
        self.assertIs(same, driver)
        self.assertEqual(ready, 300)
        rest = sim.driver_activity[-1]
        self.assertEqual((rest['Start_minutes'], rest['End_minutes']), (20, 300))

    def match(self, gap=600, site='COMPANY-A'):
        roster = pd.DataFrame([
            {'Shift_ID':'S1','Shift_start_minutes':0.,'Shift_end_minutes':100.,
             'Start_factory_ID':'COMPANY-A','End_factory_ID':'COMPANY-A'},
            {'Shift_ID':'S2','Shift_start_minutes':100.+gap,'Shift_end_minutes':200.+gap,
             'Start_factory_ID':site,'End_factory_ID':site}])
        return self.ns['staff_match_shifts'](roster)

    def test_reuse_at_exactly_600_same_site(self):
        assignment, links = self.match()
        self.assertEqual(assignment['S1'], assignment['S2'])
        self.assertEqual(links.iloc[0].Off_duty_minutes, 600)

    def test_reuse_below_600_disallowed(self):
        assignment, links = self.match(599.99)
        self.assertNotEqual(assignment['S1'], assignment['S2'])
        self.assertTrue(links.empty)

    def test_reuse_across_different_sites_disallowed(self):
        assignment, links = self.match(site='COMPANY-B')
        self.assertNotEqual(assignment['S1'], assignment['S2'])
        self.assertTrue(links.empty)

    def test_known_copy_excludes_unreleased_jobs(self):
        sim = self.fleet()
        known = sim.known_copy()
        self.assertEqual(len(known.jobs), 2)
        self.assertTrue(all(j['Eligible_minutes'] <= known.now for j in known.jobs.values()))
        self.assertEqual(len(sim.jobs), 4)

    def test_raw_travel_seconds_are_converted_to_minutes(self):
        # A known input, independent of the evaluator's own reported output.
        changed = {name:frame.copy(deep=True) for name, frame in self.data.items()}
        changed['travel.csv']['time'] = 1200.
        _, other = self.api.make_engine(changed, [1/3]*3, [10, 100, 240])
        self.assertEqual(other['v2_leg']('COMPANY-A', 'COMPANY-B'), (10., 20.))
        self.assertEqual(other['v2_leg']('COMPANY-A', 'COMPANY-A'), (0., 0.))

    def test_forecast_preserves_dispatched_journey(self):
        sim = self.fleet()
        sim.dispatch('TRUCK-01', ['ORDER-001_load_01'])
        commitments = deepcopy(sim.journeys)
        events = deepcopy(sim.events)
        snapshot = sim.known_copy()
        queues = {'TRUCK-01':[('ORDER-002_load_01',)]}
        forecast, _ = self.engine['v2_rollout'](snapshot, queues=queues)
        for jid, journey in commitments.items():
            self.assertEqual(forecast.journeys[jid], journey)
        self.assertEqual(sim.journeys, commitments)
        self.assertEqual(sim.events, events)
        self.assertNotIn('ORDER-003_load_01', forecast.jobs)

    def test_future_request_deadlines_do_not_change_current_plan(self):
        sim = self.fleet()
        plan, record = self.engine['v2_choose'](sim.known_copy(), return_plan=True)
        changed = {name:frame.copy(deep=True) for name, frame in self.data.items()}
        for name in ['orders.csv', 'items.csv']:
            frame = changed[name]
            frame.loc[frame.Release_minutes > 0, 'Deadline_minutes'] += 99999
        _, other = self.api.make_engine(changed, [1/3]*3, [10, 100, 240])
        other_plan, other_record = other['v2_choose'](other['V2Fleet']().known_copy(), return_plan=True)
        self.assertEqual(plan, other_plan)
        self.assertAlmostEqual(record['Final_forecast_score'], other_record['Final_forecast_score'])

    def test_release_rounds_up_to_next_ten_minute_epoch(self):
        changed = {name:frame.copy(deep=True) for name, frame in self.data.items()}
        for name, key in [('orders.csv','order_id'), ('items.csv','Order_ID')]:
            frame = changed[name]
            frame.loc[frame[key].eq('ORDER-001'), 'Release_minutes'] = .1
        _, other = self.api.make_engine(changed, [1/3]*3, [10, 100, 240])
        self.assertEqual(other['V2_JOBS']['ORDER-001_load_01']['Eligible_minutes'], 10.)
        sim = other['V2Fleet']()
        self.assertNotIn('ORDER-001_load_01', sim.known_copy().jobs)
        sim.now = 10
        self.assertIn('ORDER-001_load_01', sim.known_copy().jobs)


if __name__ == '__main__':
    unittest.main()
