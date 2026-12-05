"""Run all four preferences; verify fixed scales and matched upgrade reuse."""
from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import patch,MagicMock
from test_company_workflow import company,make_company_fixture,ROOT


class PreferenceComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT/'validation').mkdir(exist_ok=True)
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT/'validation')
        cls.folder=Path(cls.tmp.name)
        cls.data=make_company_fixture(cls.folder/'data')
        cls.baseline=company.run_company_baseline(cls.data,'all',output=cls.folder/'b',progress=lambda _:None)
        cls.upgrade=company.evaluate_infrastructure(cls.baseline,{'extra_vehicles':{1:1}},
            output=cls.folder/'u',progress=lambda _:None)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_preview_counts_and_single_preference(self):
        cfg={'data_directory':str(self.data),'method':'all','objective_preference':'all'}
        preview=company.preview_company(cfg)
        self.assertEqual(preview['executions'],40)
        self.assertEqual(preview['calibration_executions'],1)
        cfg['objective_preference']='distance'
        self.assertEqual(company.preview_company(cfg)['executions'],10)

    def test_four_fresh_comparisons_and_fixed_scales(self):
        baseline=self.baseline
        self.assertEqual(len(baseline['fresh']),40)
        self.assertEqual(len(baseline['best_by_preference']),4)
        self.assertEqual(baseline['manifest']['calibration_executions'],1)
        self.assertEqual(baseline['manifest']['new_routing_executions'],40)
        scales=baseline['config']['normalization_scales']
        for key,run in baseline['runs'].items():
            self.assertEqual(run['config']['objective_preference'],key)
            self.assertEqual(run['config']['normalization_scales'],scales)
            weights=company.planner.PRIORITIES[key]
            for row in run['fresh'].itertuples():
                expected=sum(w*v/s for w,v,s in zip(weights,
                    [row.Total_distance_km,row.Mean_fulfilment_minutes,row.Mean_lateness_minutes],scales))
                self.assertAlmostEqual(row.Objective_score,expected,places=9)
        hashes=[tuple(sorted(run['manifest']['input_snapshot_hashes'].items())) for run in baseline['runs'].values()]
        self.assertEqual(len(set(hashes)),1)

    def test_upgrade_matches_each_preference_baseline(self):
        self.assertEqual(len(self.upgrade['fresh']),80)
        self.assertEqual(self.upgrade['manifest']['new_routing_executions'],40)
        self.assertEqual(self.upgrade['manifest']['reused_baseline_executions'],40)
        self.assertEqual(self.upgrade['manifest']['calibration_executions'],0)
        for key,run in self.upgrade['runs'].items():
            self.assertEqual(run['config']['objective_preference'],key)
            self.assertEqual(run['config']['normalization_scales'],self.baseline['config']['normalization_scales'])
            self.assertEqual(run['manifest']['reused_baseline_executions'],10)
            old=self.baseline['runs'][key]['fresh'].set_index('Method').Objective_score
            reused=run['fresh'].loc[lambda f:f.Scenario.eq('Before')].set_index('Method').Objective_score
            self.assertLess((old-reused).abs().max(),1e-9)

    def test_no_answer_keeps_all_baselines(self):
        with patch('tkinter.Tk',return_value=MagicMock()),patch('tkinter.messagebox.askyesno',return_value=False),\
             patch.object(company.planner,'run_plan',side_effect=AssertionError('Unexpected search')):
            self.assertFalse(company.ask_about_infrastructure(self.baseline))

    def test_grouped_saved_request_replays_without_recalibration(self):
        repeated=company.run_saved_request(self.baseline['folder']/'request.json',
            output=self.folder/'replay',progress=lambda _:None)
        self.assertEqual(repeated['manifest']['calibration_executions'],0)
        self.assertEqual(repeated['config']['normalization_scales'],self.baseline['config']['normalization_scales'])
        for key,run in repeated['runs'].items():
            original=self.baseline['runs'][key]['fresh'].set_index('Method').Objective_score
            actual=run['fresh'].set_index('Method').Objective_score
            self.assertLess((original-actual).abs().max(),1e-7)
        request=json.loads((self.upgrade['folder']/'request.json').read_text())
        self.assertEqual(request['proposal']['extra_vehicles'],{'COMPANY-A':1})


if __name__=='__main__':unittest.main()
