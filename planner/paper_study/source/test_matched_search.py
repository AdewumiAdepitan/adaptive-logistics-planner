import unittest
import pandas as pd
import matched_search as ve

def fixture(n=2,vehicles=1,capacity=2,docks_a=2,docks_b=2,travel=10):
    return {
        'factories.csv':pd.DataFrame([{'factory_id':'A','port_num':docks_a},{'factory_id':'B','port_num':docks_b}]),
        'orders.csv':pd.DataFrame([{'order_id':f'O{i}','pickup_id':'A','delivery_id':'B','demand':1.,
            'Release_minutes':0.,'Deadline_minutes':500.} for i in range(n)]),
        'items.csv':pd.DataFrame([{'Item_ID':f'I{i}','Order_ID':f'O{i}','Pickup_ID':'A','Delivery_ID':'B',
            'Demand':1.,'Release_minutes':0.,'Deadline_minutes':500.,'Loading_minutes':4.,'Unloading_minutes':4.} for i in range(n)]),
        'travel.csv':pd.DataFrame([{'start_factory_id':a,'end_factory_id':b,'distance':10.,'time':travel*60.}
            for a,b in [('A','B'),('B','A')]]),
        'vehicles.csv':pd.DataFrame([{'car_num':f'V{i}','capacity':capacity} for i in range(vehicles)]),
        'initial_vehicle_states.csv':pd.DataFrame([{'Vehicle_ID':f'V{i}','Initial_factory_ID':'A','Available_minutes':0.} for i in range(vehicles)])}

class ValidationTests(unittest.TestCase):
    def test_forecast_clone_keeps_live_state_private(self):
        from copy import deepcopy
        data=fixture(n=4,vehicles=2,capacity=2,docks_b=1)
        _,e=ve.api().make_engine(data,[1/3]*3,[20.,120.,240.])
        sim=e['V2Fleet']();sim.dispatch('V0',('O0_load_01','O1_load_01'))
        for _ in range(3):sim.advance();sim.process()
        original=deepcopy(vars(sim))
        snapshot=sim.known_copy()
        e['v2_rollout'](snapshot,seed='conventional')
        self.assertEqual(vars(sim),original)
        fork=deepcopy(sim)
        self.assertIsNot(fork.jobs,sim.jobs)
        self.assertIsNot(fork.jobs['O0_load_01']['Items'],sim.jobs['O0_load_01']['Items'])
        for v in fork.crews:
            if fork.crews[v] is not None:
                self.assertIsNot(fork.crews[v],sim.crews[v])
                self.assertTrue(any(d is fork.crews[v] for d in fork.drivers))

    def test_analytical_two_job_shared_journey(self):
        # Takeover 0-10, pickup 10-48, travel 48-58, unload finishes 92/96.
        for method in ve.METHODS:
            run=ve.run_search(fixture(),[1/3]*3,[10.,94.,240.],method,11,64)
            m=run['result']['Metrics']
            self.assertAlmostEqual(m['Total_distance_km'],10.)
            self.assertAlmostEqual(m['Mean_fulfilment_minutes'],94.)
            self.assertAlmostEqual(m['Mean_lateness_minutes'],0.)
            self.assertTrue(run['decision_log'].Forecast_calls.le(64).all())
            self.assertTrue(run['result']['Dispatch_consistency'].Absolute_error.le(1e-7).all())

    def test_dock_congestion_has_analytical_effect(self):
        # Two capacity-one vehicles load in parallel at A; one dock at B
        # delays the second unloading by 34 minutes. Extra B dock removes it.
        one=ve.run_reference(fixture(vehicles=2,capacity=1,docks_b=1),[1/3]*3,[20.,100.,240.],'conventional')
        two=ve.run_reference(fixture(vehicles=2,capacity=1,docks_b=2),[1/3]*3,[20.,100.,240.],'conventional')
        self.assertAlmostEqual(one['result']['Metrics']['Mean_fulfilment_minutes'],105.)
        self.assertAlmostEqual(two['result']['Metrics']['Mean_fulfilment_minutes'],88.)
        self.assertAlmostEqual(one['result']['Schedule'].Waiting_minutes.sum(),34.)
        self.assertAlmostEqual(two['result']['Schedule'].Waiting_minutes.sum(),0.)

    def test_break_enforced_before_unloading(self):
        # Takeover+loading+180min drive reaches 224; 34min service would
        # exceed 240min duty. A 30min break moves completion to 288.
        run=ve.run_search(fixture(n=1,capacity=1,travel=180),[1/3]*3,[10.,300.,240.],allowance=32)
        self.assertAlmostEqual(run['result']['Metrics']['Mean_fulfilment_minutes'],288.)
        breaks=run['result']['Driver_activity'].query('Activity == "Required_break"')
        self.assertAlmostEqual((breaks.End_minutes-breaks.Start_minutes).sum(),30.)

    def test_allowance_exhaustion_preserves_service(self):
        run=ve.run_search(fixture(n=4,vehicles=2,capacity=2),[1/3]*3,[20.,120.,240.],allowance=8)
        self.assertEqual(len(run['result']['Order_results']),4)
        self.assertTrue(run['decision_log'].Forecast_calls.le(8).all())
        self.assertTrue(run['decision_log'].Stop_reason.eq('evaluation_allowance').any())

    def test_no_future_jobs_in_search(self):
        data=fixture(n=2)
        data['orders.csv'].loc[1,'Release_minutes']=1000.
        data['orders.csv'].loc[1,'Deadline_minutes']=1500.
        data['items.csv'].loc[1,'Release_minutes']=1000.
        data['items.csv'].loc[1,'Deadline_minutes']=1500.
        run=ve.run_search(data,[1/3]*3,[20.,120.,240.],allowance=32)
        log=run['decision_log']
        self.assertTrue(log.loc[log.Decision_minutes<1000,'Eligible_jobs'].eq(1).all())
        self.assertFalse(any('O1' in text for text in log.loc[log.Decision_minutes<1000,'Selected_queues']))

    def test_uniform_control_removes_learning_only(self):
        data=fixture(n=4,vehicles=2,capacity=2)
        a=ve.run_search(data,[1/3]*3,[20.,120.,240.],'lns_adaptive',11,256)
        u=ve.run_search(data,[1/3]*3,[20.,120.,240.],'lns_uniform',11,256)
        self.assertGreaterEqual(len(a['operator_log']),5)
        self.assertEqual(a['operator_log'][['Destroy','Repair']].head(5).values.tolist(),
                         u['operator_log'][['Destroy','Repair']].head(5).values.tolist())
        self.assertTrue(u['decision_log'].Adaptive_weight_updates.eq(0).all())
        self.assertGreater(a['decision_log'].Adaptive_weight_updates.max(),0)
        self.assertTrue(u['operator_log'].Destroy_weights.str.contains('1.0').all())

if __name__=='__main__':unittest.main(verbosity=2)
