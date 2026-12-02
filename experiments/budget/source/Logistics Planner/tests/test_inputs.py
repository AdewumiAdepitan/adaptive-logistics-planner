from pathlib import Path
import importlib.util
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('_planner_tests',ROOT/'planner.py')
planner=importlib.util.module_from_spec(spec);spec.loader.exec_module(planner)


class InputTests(unittest.TestCase):
    def test_quantity_maps_and_original_data_preserved(self):
        prepared=planner.prepare({'extra_docks':{1:2},'extra_vehicles':{1:2}})
        self.assertEqual(len(prepared['data']['vehicles.csv']),5)
        self.assertEqual(len(prepared['changed']['vehicles.csv']),7)
        site=prepared['sites'].iloc[0].Factory_ID
        self.assertEqual(prepared['data']['factories.csv'].set_index('factory_id').loc[site,'port_num'],6)
        self.assertEqual(prepared['changed']['factories.csv'].set_index('factory_id').loc[site,'port_num'],8)

    def test_bad_quantities_and_sites_fail_before_execution(self):
        for changes in [{1:1.5},{1:-1},{1:True},{999:1}]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                planner.prepare({'extra_vehicles':changes})

    def test_duplicate_site_alias_rejected(self):
        site=planner.site_catalog().iloc[0].Factory_ID
        with self.assertRaises(ValueError):planner.prepare({'extra_docks':{1:1,site:1}})

    def test_unknown_fields_and_settings_rejected(self):
        for config in [{'method':'guess'},{'dispatch_policy':'guess'},{'objective_preference':'guess'},
                       {'adaptive_seeds':[11,11]},{'budget':500},{'normalization_scales':[0,1,1]}]:
            with self.subTest(config=config),self.assertRaises(ValueError):planner.prepare(config)

    def test_baseline_only_and_method_effort(self):
        self.assertEqual(planner.preview({'method':'standard'})['executions'],1)
        self.assertEqual(planner.preview({'method':'both','extra_vehicles':{1:1}})['executions'],8)


if __name__=='__main__':unittest.main()
