"""Exercise different company data, all methods, reuse, and the No branch."""
from pathlib import Path
import importlib.util
import tempfile
from unittest.mock import patch,MagicMock
import unittest
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('_workflow_test',ROOT/'company_workflow.py')
company=importlib.util.module_from_spec(spec);spec.loader.exec_module(company)


def make_company_fixture(directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    pd.DataFrame([{'factory_id':'COMPANY-A','port_num':1},{'factory_id':'COMPANY-B','port_num':1}]).to_csv(directory/'factories.csv',index=False)
    orders=[];items=[]
    for i,release in enumerate([0.,0.,500.,650.],1):
        oid=f'ORDER-{i:03d}'
        orders.append({'order_id':oid,'pickup_id':'COMPANY-A','delivery_id':'COMPANY-B',
                       'demand':1.,'Release_minutes':release,'Deadline_minutes':release+240})
        items.append({'Item_ID':f'ITEM-{i:03d}','Order_ID':oid,'Pickup_ID':'COMPANY-A','Delivery_ID':'COMPANY-B',
                      'Demand':1.,'Release_minutes':release,'Deadline_minutes':release+240,
                      'Loading_minutes':5.,'Unloading_minutes':5.})
    pd.DataFrame(orders).to_csv(directory/'orders.csv',index=False)
    pd.DataFrame(items).to_csv(directory/'items.csv',index=False)
    pd.DataFrame([{'start_factory_id':a,'end_factory_id':b,'distance':10.,'time':20.}
                  for a,b in [('COMPANY-A','COMPANY-B'),('COMPANY-B','COMPANY-A')]]).to_csv(directory/'travel.csv',index=False)
    pd.DataFrame([{'car_num':'TRUCK-01','capacity':2.}]).to_csv(directory/'vehicles.csv',index=False)
    pd.DataFrame([{'Vehicle_ID':'TRUCK-01','Initial_factory_ID':'COMPANY-A','Available_minutes':0.}]).to_csv(directory/'initial_vehicle_states.csv',index=False)
    return directory


class CompanyWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT/'validation').mkdir(exist_ok=True)
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT/'validation')
        cls.folder=Path(cls.tmp.name)
        cls.data=make_company_fixture(cls.folder/'data')
        cls.baseline=company.run_company_baseline(cls.data,output=cls.folder/'b',progress=lambda _:None)
        cls.upgrade=company.evaluate_infrastructure(cls.baseline,{'extra_vehicles':{1:1}},
            output=cls.folder/'u',progress=lambda _:None)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_all_methods_and_company_specific_scales(self):
        fresh=self.baseline['fresh']
        self.assertEqual(len(fresh),10)
        self.assertEqual(set(fresh.Method),{'Conventional','Same-pickup consolidation','Matched reversal','Relocation/swap',
            'Adaptive LNS seed 11','Adaptive LNS seed 29','Adaptive LNS seed 47',
            'Uniform LNS seed 11','Uniform LNS seed 29','Uniform LNS seed 47'})
        conventional=fresh.loc[fresh.Method.eq('Conventional')].iloc[0]
        scales=self.baseline['config']['normalization_scales']
        self.assertAlmostEqual(scales[0],conventional.Total_distance_km)
        self.assertAlmostEqual(scales[1],conventional.Mean_fulfilment_minutes)
        self.assertEqual(scales[2],240.)
        self.assertNotEqual(scales[0],986.3)
        self.assertEqual(self.baseline['manifest']['calibration']['routing_executions'],1)

    def test_upgrade_reuses_baseline_and_preserves_scales(self):
        self.assertEqual(len(self.upgrade['fresh']),20)
        self.assertEqual(self.upgrade['manifest']['new_routing_executions'],10)
        self.assertEqual(self.upgrade['manifest']['reused_baseline_executions'],10)
        self.assertEqual(self.upgrade['config']['normalization_scales'],self.baseline['config']['normalization_scales'])
        self.assertIsNone(self.upgrade['manifest']['calibration'])
        after=self.upgrade['fresh'].loc[lambda f:f.Scenario.eq('Before')].set_index('Method')
        before=self.baseline['fresh'].set_index('Method')
        for name in ['Objective_score','Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes']:
            pd.testing.assert_series_equal(after[name],before[name])
        self.assertEqual(self.baseline['config']['extra_vehicles'],{})

    def test_eight_hour_limits_for_every_method(self):
        for run in [self.baseline,self.upgrade]:
            for execution in run['executions'].values():
                roster=execution['result']['Driver_roster']
                span=roster.Shift_end_minutes-roster.Shift_start_minutes
                self.assertTrue(span.le(480+1e-7).all())
                self.assertEqual(len(execution['result']['Order_results']),4)

    def test_no_answer_runs_no_upgrade(self):
        with patch('tkinter.Tk',return_value=MagicMock()),patch('tkinter.messagebox.askyesno',return_value=False),\
             patch.object(company.planner,'run_plan',side_effect=AssertionError('Unexpected optimization')):
            self.assertFalse(company.ask_about_infrastructure(self.baseline))
        self.assertEqual(self.baseline['manifest']['routing_executions'],10)

    def test_cancelled_selection_does_not_use_example(self):
        with patch('tkinter.Tk',return_value=MagicMock()),patch('tkinter.filedialog.askdirectory',return_value=''):
            with self.assertRaisesRegex(ValueError,'No data folder selected'):company.choose_company_data()

    def test_empty_proposal_rejected(self):
        with self.assertRaisesRegex(ValueError,'No additions'):company.evaluate_infrastructure(self.baseline,{})


if __name__=='__main__':unittest.main()
