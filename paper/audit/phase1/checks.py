"""Phase-1 article/code audit: exercise active functions, including invalid plans.

Run from the course workspace, or supply --planner-root. This file changes no
routing source and does not rerun the published research experiments.
"""
from pathlib import Path
from copy import deepcopy
import argparse
import importlib.util
import hashlib
import json
import tempfile
import unittest
import sys
import traceback
import pandas as pd

parser=argparse.ArgumentParser()
parser.add_argument('--planner-root',type=Path,default=Path(__file__).resolve().parents[5]/'Project Data Verification/huawei_review/Logistics Planner')
parser.add_argument('--report-name',default='results.json')
args=parser.parse_args()
ROOT=args.planner_root.resolve()
OUT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('_phase1_planner',ROOT/'planner.py')
planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)

def fixture(folder):
    folder.mkdir()
    frames={
      'factories.csv':pd.DataFrame([{'factory_id':f,'port_num':1} for f in ['A','B','C']]),
      'vehicles.csv':pd.DataFrame([{'car_num':v,'capacity':2.0} for v in ['V1','V2']]),
      'initial_vehicle_states.csv':pd.DataFrame([{'Vehicle_ID':v,'Initial_factory_ID':'A','Available_minutes':0.0} for v in ['V1','V2']]),
      'travel.csv':pd.DataFrame([{'start_factory_id':a,'end_factory_id':b,'distance':1.0,'time':60.0} for a in ['A','B','C'] for b in ['A','B','C'] if a!=b])}
    rows=[];orders=[]
    for oid,demands,release in [('O1',[1.0,1.0],0.0),('O2',[1.0],0.0),('O3',[1.5,1.0],10.0)]:
        orders.append(dict(order_id=oid,pickup_id='A',delivery_id='B',demand=sum(demands),Release_minutes=release,Deadline_minutes=release+240))
        for k,q in enumerate(demands,1):
            rows.append(dict(Item_ID=f'{oid}-I{k}',Order_ID=oid,Pickup_ID='A',Delivery_ID='B',Demand=q,Release_minutes=release,Deadline_minutes=release+240,Loading_minutes=1.0,Unloading_minutes=1.0))
    frames['orders.csv']=pd.DataFrame(orders);frames['items.csv']=pd.DataFrame(rows)
    for name,f in frames.items():f.to_csv(folder/name,index=False)
    return folder

def visit(site,load=(),unload=()):return {'Factory_ID':site,'Load_items':list(load),'Unload_items':list(unload)}

class ServiceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='phase1_',dir=OUT)
        cls.api,_=planner._api('optional_waiting')
        cls.data=cls.api.load_dataset(fixture(Path(cls.tmp.name)/'data'))
        cls.ns,cls.e=cls.api.make_engine(cls.data,[1/3]*3,[10,100,240])
        # One deterministic synthetic dispatch execution for validator mutations.
        cls.result=cls.api.optimize(cls.data,[1/3]*3,[10,100,240],method='conventional')[0]['result']
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def check(self,visits):return self.ns['check_vehicle_loading'](visits,'V1')
    def snap(self):
        s=self.e['V2Fleet']();s.process();return s.known_copy()
    def test_capacity_exactly_at_limit_accepted(self):
        r=self.check([visit('A',['O1-I1','O1-I2']),visit('B',unload=['O1-I2','O1-I1'])])
        self.assertEqual(r['Peak_load'],2.0)
    def test_capacity_excess_rejected(self):
        with self.assertRaisesRegex(ValueError,'Capacity exceeded'):
            self.check([visit('A',['O1-I1','O1-I2','O2-I1']),visit('B',unload=['O2-I1','O1-I2','O1-I1'])])
    def test_valid_lifo_accepted(self):
        self.assertTrue(self.check([visit('A',['O1-I1','O1-I2']),visit('B',unload=['O1-I2','O1-I1'])])['LIFO_OK'])
    def test_fifo_with_valid_pickup_precedence_rejected(self):
        with self.assertRaisesRegex(ValueError,'LIFO unloading violation'):
            self.check([visit('A',['O1-I1','O1-I2']),visit('B',unload=['O1-I1','O1-I2'])])
    def test_delivery_before_pickup_rejected(self):
        with self.assertRaisesRegex(ValueError,'not onboard'):
            self.check([visit('B',unload=['O1-I1']),visit('A',['O1-I1'])])
    def test_duplicate_pickup_rejected(self):
        with self.assertRaisesRegex(ValueError,'collected more than once'):
            self.check([visit('A',['O1-I1','O1-I1']),visit('B',unload=['O1-I1'])])
    def test_duplicate_unload_rejected(self):
        with self.assertRaisesRegex(ValueError,'not onboard'):
            self.check([visit('A',['O1-I1']),visit('B',unload=['O1-I1','O1-I1'])])
    def test_missing_delivery_rejected(self):
        with self.assertRaisesRegex(ValueError,'still onboard'):
            self.check([visit('A',['O1-I1'])])
    def test_wrong_pickup_site_rejected(self):
        with self.assertRaisesRegex(ValueError,'Wrong pickup'):
            self.check([visit('C',['O1-I1']),visit('B',unload=['O1-I1'])])
    def test_wrong_delivery_site_rejected(self):
        with self.assertRaisesRegex(ValueError,'Wrong delivery'):
            self.check([visit('A',['O1-I1']),visit('C',unload=['O1-I1'])])
    def test_unknown_site_rejected(self):
        with self.assertRaisesRegex(ValueError,'Unknown facility'):
            self.check([visit('UNKNOWN',['O1-I1']),visit('B',unload=['O1-I1'])])
    def test_oversized_order_partition_is_fixed_and_complete(self):
        groups=self.ns['make_order_loads']('O3',2.0)
        self.assertEqual(groups,[['O3-I1'],['O3-I2']])
        self.assertEqual(set(i for g in groups for i in g),{'O3-I1','O3-I2'})
    def test_fitting_order_stays_in_one_job(self):
        self.assertEqual(self.ns['make_order_loads']('O1',2.0),[['O1-I1','O1-I2']])
    def test_constructor_keeps_job_items_at_common_visits(self):
        v=self.ns['make_nested_job_visits'](['O1_load_01'])
        self.assertEqual(v[0]['Load_items'],['O1-I1','O1-I2'])
        self.assertEqual(v[1]['Unload_items'],['O1-I2','O1-I1'])
    def test_duplicate_job_in_constructor_rejected(self):
        with self.assertRaises(ValueError):self.ns['make_nested_job_visits'](['O1_load_01','O1_load_01'])
    def test_duplicate_job_in_dispatch_rejected(self):
        s=self.snap()
        with self.assertRaises(AssertionError):s.dispatch('V1',['O1_load_01','O1_load_01'])
    def test_same_job_cannot_be_dispatched_twice(self):
        s=self.snap();s.dispatch('V1',['O1_load_01'])
        with self.assertRaises(AssertionError):s.dispatch('V2',['O1_load_01'])
    def test_missing_pending_job_in_queue_rejected(self):
        with self.assertRaises(AssertionError):self.e['v2_rollout'](self.snap(),queues={'V1':[('O1_load_01',)],'V2':[]})
    def test_duplicate_job_across_vehicle_queues_rejected(self):
        with self.assertRaises(AssertionError):self.e['v2_rollout'](self.snap(),queues={'V1':[('O1_load_01',)],'V2':[('O1_load_01','O2_load_01')]})
    def test_valid_complete_result_passes_final_validation(self):
        self.e['v2_validate'](deepcopy(self.result))
    def test_omitted_item_completion_rejected(self):
        r=deepcopy(self.result);r['Item_completions']=r['Item_completions'].iloc[1:].copy()
        with self.assertRaises((AssertionError,ValueError)):self.e['v2_validate'](r)
    def test_duplicate_item_completion_rejected(self):
        r=deepcopy(self.result);r['Item_completions']=pd.concat([r['Item_completions'],r['Item_completions'].iloc[:1]],ignore_index=True)
        with self.assertRaises(AssertionError):self.e['v2_validate'](r)
    def test_omitted_job_in_saved_result_rejected(self):
        r=deepcopy(self.result);next(iter(r['Journeys'].values()))['Job_IDs']=[]
        with self.assertRaises((AssertionError,ValueError)):self.e['v2_validate'](r)
    def test_swapped_job_metadata_rejected_by_final_validator(self):
        r=deepcopy(self.result)
        a=next(j for j in r['Journeys'].values() if j['Job_IDs']==['O1_load_01'])
        b=next(j for j in r['Journeys'].values() if j['Job_IDs']==['O2_load_01'])
        self.assertNotEqual(a['Vehicle_ID'],b['Vehicle_ID'])
        a['Job_IDs'],b['Job_IDs']=b['Job_IDs'],a['Job_IDs']
        # The item visits remain unchanged, so the reported assignment is false.
        # A validator covering equation (7) and assignment/service binding should reject it.
        with self.assertRaises((AssertionError,ValueError)):self.e['v2_validate'](r)

class RecordResult(unittest.TextTestResult):
    def __init__(self,*a,**k):super().__init__(*a,**k);self.records=[]
    def addSuccess(self,test):super().addSuccess(test);self.records.append({'check':test._testMethodName,'status':'PASS'})
    def addFailure(self,test,err):super().addFailure(test,err);self.records.append({'check':test._testMethodName,'status':'FAIL','detail':self._exc_info_to_string(err,test)})
    def addError(self,test,err):super().addError(test,err);self.records.append({'check':test._testMethodName,'status':'ERROR','detail':self._exc_info_to_string(err,test)})

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(ServiceChecks)
    result=unittest.TextTestRunner(verbosity=2,resultclass=RecordResult).run(suite)
    files=[ROOT/'planner.py',ROOT/'routing_engine.py',ROOT/'model_settings.json',ROOT/'dispatch_v3.py',ROOT/'dispatch_v4.py',*sorted((ROOT/'engine').glob('*.py'))]
    if (ROOT/'company_workflow.py').exists():files.append(ROOT/'company_workflow.py')
    fingerprints={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    archive=json.loads((ROOT/'runs/g_175107_470230/e/manifest.json').read_text())['source_hashes']
    summary={'scope':'Equations (5)-(7), (11)-(12), complete service and fixed partitions',
        'tests':result.testsRun,'passed':sum(r['status']=='PASS' for r in result.records),
        'failures':len(result.failures),'errors':len(result.errors),'records':result.records,
        'source_hashes':fingerprints,'matches_archived_source':fingerprints==archive,
        'new_research_optimization_runs':0,'note':'One tiny deterministic synthetic dispatch execution is used for validator mutation tests.'}
    (OUT/args.report_name).write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ['records','source_hashes']},indent=2))
    sys.exit(0 if result.wasSuccessful() else 1)
