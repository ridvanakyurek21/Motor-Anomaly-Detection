"""Physics prototype checks: units, data leakage, and failure handling."""
import copy
import json
import math
import unittest

from App.AI.tools import physics_monitor_study as p
from App.AI.tools import physics_monitor_calibrated as c


def fixture():
    rows = []
    for g in (1, 2, 3):
        for rpm in (500, 1000, 1500):
            for load in (19, 38, 64, 128):
                r = dict(record_id=f'{g}-{rpm}-{load}', group=g, rpm=rpm, load=load, label=0,
                         context=dict(measured_rpm=rpm, rpm_spread=2., power_w=0.))
                r['context']['power_w'] = p.mechanical_power(r)+2+rpm/1000+.5*(rpm/1000)**2+p.LOAD[load]**2
                rows.append(r)
    return rows


class TestPhysicsMonitor(unittest.TestCase):
    def test_mechanical_units(self):
        r = fixture()[-1]
        self.assertAlmostEqual(p.mechanical_power(r), .16*1500*2*math.pi/60)

    def test_recover_synthetic_loss_relation(self):
        rows = fixture(); m = p.fit(rows)
        for r in rows:
            self.assertLess(p.score(m, r, 'power_residual')[0], 1e-8)

    def test_fault_rows_do_not_affect_fit_or_threshold(self):
        rows = fixture(); other = copy.deepcopy(rows[0]); other.update(label=1, record_id='fault')
        other['context']['power_w'] = 10000
        self.assertEqual(p.fit(rows), p.fit(rows+[other]))
        for mode in p.MODES:
            self.assertEqual(p.calibrate(rows, mode), p.calibrate(rows+[other], mode))

    def test_prediction_does_not_read_target_label(self):
        rows = fixture(); m = p.fit(rows); r = copy.deepcopy(rows[0])
        a = p.score(m, r, 'power_speed_residual'); r['label'] = 1
        self.assertEqual(a, p.score(m, r, 'power_speed_residual'))

    def test_added_power_loss_detected_on_synthetic_case(self):
        rows = fixture(); m = p.fit(rows); t, _ = p.calibrate(rows, 'power_residual')
        r = copy.deepcopy(rows[0]); r['context']['power_w'] += 10
        self.assertGreater(p.score(m, r, 'power_residual')[0], t)

    def test_invalid_measurements_rejected(self):
        for key, v in [('power_w', float('nan')), ('measured_rpm', 0), ('rpm_spread', -1)]:
            r = fixture()[0]; r['context'][key] = v
            with self.assertRaises(ValueError): p.values(r)

    def test_reserved_load_and_unknown_speed_rejected(self):
        for key, value in [('load', 96), ('rpm', 3000)]:
            r = fixture()[0]; r[key] = value
            with self.assertRaises(ValueError): p.values(r)

    def test_no_healthy_reference_rejected(self):
        rows = fixture()
        for r in rows: r['label'] = 1
        with self.assertRaises(ValueError): p.fit(rows)

    def test_serialization_prediction_parity(self):
        rows = fixture(); m = p.fit(rows); saved = json.loads(json.dumps(m))
        for mode in p.MODES:
            self.assertEqual(p.score(m, rows[0], mode), p.score(saved, rows[0], mode))

    def test_actual_results_have_disjoint_groups_and_healthy_only_fit(self):
        result_path = p.OUT/'results.json'
        if not result_path.exists(): self.skipTest('Study still extracting')
        rows, _ = p.data(); by_id = {r['record_id']:r for r in rows}
        for result in json.loads(result_path.read_text()).values():
            self.assertEqual(len(result['records']), 145)
            self.assertEqual(result['metrics']['TP']+result['metrics']['FN'], 108)
            self.assertEqual(result['metrics']['TN']+result['metrics']['FP'], 37)
            for a in result['audit']:
                used = set(a['model']['fit_ids'])|set(a['calibration_ids'])
                self.assertFalse(used & set(a['held_ids']))
                self.assertTrue(all(by_id[r]['label'] == 0 for r in used))
                self.assertTrue(all(by_id[r]['group'] != a['outer'] for r in used))


class TestCalibratedPhysicsMonitor(unittest.TestCase):
    def test_fit_and_threshold_exclude_fault_rows(self):
        rows = fixture(); fault = copy.deepcopy(rows[0]); fault.update(label=1, record_id='fault')
        fault['context']['power_w'] = 99999.
        self.assertEqual(c.fit(rows), c.fit(rows+[fault]))
        for mode in c.MODES:
            self.assertEqual(c.calibrate(rows, mode), c.calibrate(rows+[fault], mode))

    def test_recovers_known_input_power_relation(self):
        rows = fixture(); model = c.fit(rows)
        for r in rows:
            self.assertLess(c.score(model, r, 'power_residual')[0], 1e-8)

    def test_synthetic_excess_loss_and_speed_variation(self):
        rows = fixture(); model = c.fit(rows)
        r = copy.deepcopy(rows[0]); r['context']['power_w'] += 10
        self.assertGreater(c.score(model, r, 'power_residual')[0], c.calibrate(rows, 'power_residual')[0])
        r = copy.deepcopy(rows[0]); r['context']['rpm_spread'] = 200
        self.assertGreater(c.score(model, r, 'power_speed_residual')[0], c.score(model, r, 'power_residual')[0])

    def test_target_label_and_json_roundtrip_do_not_change_score(self):
        rows = fixture(); model = c.fit(rows); r = copy.deepcopy(rows[0])
        a = c.score(model, r, 'power_speed_residual'); r['label'] = 1
        self.assertEqual(a, c.score(json.loads(json.dumps(model)), r, 'power_speed_residual'))

    def test_actual_healthy_only_fit_and_disjoint_evaluation(self):
        path = c.OUT/'results.json'
        if not path.exists(): self.skipTest('Study still extracting')
        rows, _ = p.data(); by_id = {r['record_id']:r for r in rows}
        for result in json.loads(path.read_text()).values():
            self.assertEqual(len({r['record_id'] for r in result['records']}), 145)
            for a in result['audit']:
                used = set(a['model']['fit_ids'])|set(a['calibration_ids'])
                self.assertFalse(used & set(a['held_ids']))
                self.assertTrue(all(by_id[r]['label'] == 0 for r in used))
                self.assertTrue(all(by_id[r]['group'] != a['outer'] for r in used))


if __name__ == '__main__': unittest.main()
