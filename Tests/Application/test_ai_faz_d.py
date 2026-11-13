import unittest

from App.AI.features import FEATURE_ORDER
from App.AI.labels import assign_phases
from App.AI.tools.build_faz_d_model import (current_thresholds, evaluate,
                                            evaluate_threshold, fit, predict,
                                            select_features)


def row(session_class, pwm, current, rms, *, session='s1', split='train'):
    features = {name: 0.0 for name in FEATURE_ORDER}
    features.update(current_mean=current, vib_rms_x=rms, voltage_mean=12.68,
                    thermal_rise=2.0, speed_rpm_mean=40.0)
    return dict(session_id=session, session_class=session_class, split=split,
                pwm_percent=pwm, features=features)


class PhaseTests(unittest.TestCase):
    def test_window_inside_phase_gets_duty(self):
        rows = [dict(session_id='s', start_us=0, end_us=10_000_000),
                dict(session_id='s', start_us=8_000_000, end_us=18_000_000),
                dict(session_id='s', start_us=12_000_000, end_us=20_000_000)]
        phases = {'s': [(40, 0, 10_000_000), (60, 12_000_000, 20_000_000)]}
        self.assertEqual(assign_phases(rows, phases), [40, None, 60])

    def test_unknown_session_is_none(self):
        rows = [dict(session_id=None, start_us=0, end_us=10_000_000)]
        self.assertEqual(assign_phases(rows, {}), [None])


class FeatureSelectionTests(unittest.TestCase):
    def test_drops_constant_and_supply_features(self):
        rows = [row('healthy', 40, 0.03, 1.0), row('imbalance', 40, 0.06, 1.2)]
        chosen = select_features(rows)
        self.assertIn('current_mean', chosen)
        self.assertIn('vib_rms_x', chosen)
        self.assertNotIn('voltage_mean', chosen)
        self.assertNotIn('vib_rms_y', chosen)  # constant zero

    def test_drops_null_features(self):
        rows = [row('healthy', 40, 0.03, 1.0), row('imbalance', 40, 0.06, 1.2)]
        rows[1]['features']['current_peak'] = None
        self.assertNotIn('current_peak', select_features(rows))


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.train = [row('healthy', 40, 0.03, 1.0, session='h', split='train'),
                      row('imbalance', 40, 0.06, 1.2, session='f', split='train')]
        self.features = ['current_mean', 'vib_rms_x']
        self.model = fit(self.train, self.features)

    def test_predicts_nearest_centroid(self):
        self.assertEqual(predict(row('healthy', 40, 0.032, 1.0), self.model), 'healthy')
        self.assertEqual(predict(row('imbalance', 40, 0.058, 1.2), self.model), 'imbalance')
        self.assertIsNone(predict(row('healthy', 80, 0.03, 1.0), self.model))

    def test_evaluate_reports_window_and_session(self):
        test = [row('healthy', 40, 0.032, 1.0, session='ht', split='test'),
                row('imbalance', 40, 0.058, 1.2, session='ft', split='test')]
        metrics = evaluate(test, self.model)
        self.assertEqual(metrics['windows'], 2)
        self.assertEqual(metrics['correct'], 2)
        self.assertEqual(metrics['session_accuracy'], 1.0)

    def test_current_threshold_baseline(self):
        thresholds = current_thresholds(self.train)
        self.assertAlmostEqual(thresholds[40], 0.045)
        test = [row('healthy', 40, 0.032, 1.0, split='test'),
                row('imbalance', 40, 0.058, 1.2, split='test')]
        baseline = evaluate_threshold(test, thresholds)
        self.assertEqual(baseline['correct'], 2)


if __name__ == '__main__':
    unittest.main()
