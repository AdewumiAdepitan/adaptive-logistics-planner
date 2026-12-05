"""Regression tests for final job/item binding, independent of route generation."""
from pathlib import Path
from copy import deepcopy
import importlib.util
import subprocess
import sys
import tempfile
import unittest
import pandas as pd
from test_company_workflow import make_company_fixture

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('_binding_planner',ROOT/'planner.py')
planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)

class ServiceBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        api,_=planner._api('optional_waiting')
        cls.data=api.load_dataset(make_company_fixture(Path(cls.tmp.name)/'data'))
        items=cls.data['items.csv'].copy()
        original=items.iloc[0].copy();second=original.copy()
        for key in ['Demand','Loading_minutes','Unloading_minutes']:
            items.loc[0,key]=float(original[key])/2
            second[key]=float(original[key])/2
        second['Item_ID']='ITEM-001-B'
        cls.data['items.csv']=pd.concat([items,pd.DataFrame([second])],ignore_index=True)
        cls.data['vehicles.csv']=pd.concat([cls.data['vehicles.csv'],pd.DataFrame([{'car_num':'TRUCK-02','capacity':2.0}])],ignore_index=True)
        cls.data['initial_vehicle_states.csv']=pd.concat([cls.data['initial_vehicle_states.csv'],pd.DataFrame([{'Vehicle_ID':'TRUCK-02','Initial_factory_ID':'COMPANY-A','Available_minutes':0.0}])],ignore_index=True)
        cls.ns,cls.engine=api.make_engine(cls.data,[1/3]*3,[10,100,240])
        cls.result=api.optimize(cls.data,[1/3]*3,[10,100,240],method='conventional')[0]['result']
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def first_job(self,r):
        return next(j for j in r['Journeys'].values() if j['Job_IDs']==['ORDER-001_load_01'])
    def test_valid_generated_result_accepted(self):
        self.engine['v2_validate'](deepcopy(self.result))
    def test_swapped_job_labels_rejected(self):
        r=deepcopy(self.result);a=self.first_job(r)
        b=next(j for j in r['Journeys'].values() if j['Job_IDs']==['ORDER-002_load_01'])
        self.assertNotEqual(a['Vehicle_ID'],b['Vehicle_ID'])
        a['Job_IDs'],b['Job_IDs']=b['Job_IDs'],a['Job_IDs']
        with self.assertRaisesRegex(ValueError,'Job/item service mismatch'):self.engine['v2_validate'](r)
    def test_job_items_split_across_visits_rejected(self):
        r=deepcopy(self.result);j=self.first_job(r)
        a,b=j['Visits'][0]['Load_items']
        j['Visits']=[{'Factory_ID':'COMPANY-A','Load_items':[a],'Unload_items':[]},
                     {'Factory_ID':'COMPANY-A','Load_items':[b],'Unload_items':[]},
                     {'Factory_ID':'COMPANY-B','Load_items':[],'Unload_items':[b,a]}]
        with self.assertRaisesRegex(ValueError,'must share one'):self.engine['v2_validate'](r)
    def test_unknown_vehicle_rejected(self):
        r=deepcopy(self.result);self.first_job(r)['Vehicle_ID']='UNLISTED'
        with self.assertRaisesRegex(ValueError,'Unknown vehicle'):self.engine['v2_validate'](r)
    def test_unknown_job_rejected(self):
        r=deepcopy(self.result);self.first_job(r)['Job_IDs']=['UNLISTED']
        with self.assertRaisesRegex(ValueError,'Unknown job'):self.engine['v2_validate'](r)
    def test_missing_job_declaration_rejected(self):
        r=deepcopy(self.result);self.first_job(r)['Job_IDs']=[]
        with self.assertRaisesRegex(ValueError,'distinct job IDs'):self.engine['v2_validate'](r)
    def test_duplicate_item_service_rejected(self):
        r=deepcopy(self.result);j=self.first_job(r)
        j['Visits'][0]['Load_items'].append(j['Visits'][0]['Load_items'][0])
        with self.assertRaisesRegex(ValueError,'Job/item service mismatch'):self.engine['v2_validate'](r)
    def test_optimized_python_fails_explicitly(self):
        # Fail closed rather than silently skipping the legacy assertion checks.
        code="import importlib.util; p=__import__('pathlib').Path('routing_engine.py'); s=importlib.util.spec_from_file_location('api',p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.make_engine(None,None,None)"
        p=subprocess.run([sys.executable,'-O','-c',code],cwd=ROOT,capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('feasibility checks require assertions',p.stderr)

if __name__=='__main__':unittest.main()
