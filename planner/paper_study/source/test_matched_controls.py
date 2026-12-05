"""Additional validation-only checks; no changes to frozen experiment code."""
import json,unittest
import pandas as pd
import matched_search as ve
from test_validation_engine import fixture

class AdditionalControls(unittest.TestCase):
    def test_uniform_probabilities_stay_exactly_uniform(self):
        run=ve.run_search(fixture(n=4,vehicles=2),[1/3]*3,[20.,120.,240.],'lns_uniform',11,256)
        self.assertGreaterEqual(len(run['operator_log']),5)
        for col in ['Destroy_weights','Repair_weights']:
            for text in run['operator_log'][col]:self.assertTrue(all(v==1. for v in json.loads(text).values()))

    def test_adaptive_probabilities_really_change(self):
        run=ve.run_search(fixture(n=4,vehicles=2),[1/3]*3,[20.,120.,240.],'lns_adaptive',11,256)
        self.assertTrue(any(abs(v-1.)>1e-9 for text in run['operator_log'].Destroy_weights for v in json.loads(text).values()))
        self.assertTrue(any(abs(v-1.)>1e-9 for text in run['operator_log'].Repair_weights for v in json.loads(text).values()))

    def test_copy_optimization_preserves_complete_execution(self):
        data=fixture(n=4,vehicles=2,capacity=2,docks_b=1,travel=180)
        before=ve.CLONE_MODE
        try:
            ve.CLONE_MODE='deepcopy';full=ve.run_search(data,[1/3]*3,[20.,300.,240.],'lns_adaptive',29,64)
            ve.CLONE_MODE='structured';fast=ve.run_search(data,[1/3]*3,[20.,300.,240.],'lns_adaptive',29,64)
        finally:ve.CLONE_MODE=before
        self.assertEqual(full['result']['Metrics'],fast['result']['Metrics'])
        self.assertEqual(full['result']['Journeys'],fast['result']['Journeys'])
        for key,value in full['result'].items():
            if hasattr(value,'to_csv'):pd.testing.assert_frame_equal(value,fast['result'][key])
        for key in ['decision_log','operator_log']:pd.testing.assert_frame_equal(full[key],fast[key])

if __name__=='__main__':unittest.main(verbosity=2)
