"""Check that the two declared policies differ without forecast drift."""
from pathlib import Path
from copy import deepcopy
import importlib.util
import math
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('_policy_tests',ROOT/'planner.py')
planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)


class PolicyTests(unittest.TestCase):
    def snapshot(self,policy):
        api,_=planner._api(policy)
        data=api.load_dataset(ROOT/'data')
        _,engine=api.make_engine(data,[1/3]*3,[986.3,123.68333333333332,240])
        sim=engine['V2Fleet']()
        sim.now=10;sim.process();sim.dispatch('V_5',['0003480001_load_01'])
        sim.now=20;sim.process()
        sim.dispatch('V_2',['0012230002_load_01'])
        sim.dispatch('V_3',['0013570003_load_01'])
        sim.now=30;sim.process();sim.now=40;sim.process()
        snapshot=sim.known_copy()
        self.assertEqual(len(snapshot.eligible()),2)
        self.assertNotIn('V_3',snapshot.idle())
        plan={v:[] for v in snapshot.states}
        plan['V_3']=[('0038220005_load_01',)]
        plan['V_4']=[('0033520004_load_01',)]
        return engine,snapshot,plan

    def test_non_idling_rejects_waiting_assignment(self):
        engine,snapshot,plan=self.snapshot('non_idling')
        forecast,_=engine['v2_rollout'](snapshot,queues=plan)
        self.assertTrue(math.isinf(forecast.measures()['Objective_score']))

    def test_optional_waiting_preserves_forecast_after_commit(self):
        engine,snapshot,plan=self.snapshot('optional_waiting')
        forecast,_=engine['v2_rollout'](snapshot,queues=plan)
        score=forecast.measures()['Objective_score']
        self.assertTrue(math.isfinite(score))
        remaining=deepcopy(plan)
        for vid in sorted(snapshot.idle()):
            if remaining[vid]:snapshot.dispatch(vid,remaining[vid].pop(0))
        self.assertTrue(snapshot.idle() and snapshot.eligible())
        continuation,_=engine['v2_rollout'](snapshot.known_copy(),queues=remaining)
        self.assertAlmostEqual(score,continuation.measures()['Objective_score'],places=10)


if __name__=='__main__':unittest.main()
