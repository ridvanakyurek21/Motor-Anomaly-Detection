import unittest

from App.AI.tools.build_faz_d_anomaly import (evaluate, fit_healthy, percentile,
                                              score_row)


def make_row(session_class, current, rms, *, pwm=40, session='h', split='train'):
    return dict(session_id=session, session_class=session_class, split=split,
                pwm_percent=pwm,
                features={'current_mean': current, 'vib_rms_x': rms})


class HealthyModelTests(unittest.TestCase):
    def setUp(self):
        self.features = ['current_mean', 'vib_rms_x']
        self.train = [make_row('healthy', 0.030, 1.0),
                      make_row('healthy', 0.031, 1.1),
                      make_row('healthy', 0.029, 0.9)]
        self.model = fit_healthy(self.train, self.features)

    def test_median_window_scores_zero(self):
        score = score_row(make_row('healthy', 0.030, 1.0), self.model)
        self.assertLess(score, 0.5)

    def test_shifted_window_scores_high(self):
        shifted = score_row(make_row('imbalance', 0.060, 1.0), self.model)
        self.assertGreater(shifted, 5.0)

    def test_missing_feature_is_skipped(self):
        row = make_row('healthy', 0.030, 1.0)
        row['features']['current_mean'] = None
        self.assertIsNotNone(score_row(row, self.model))

    def test_unknown_pwm_returns_none(self):
        self.assertIsNone(score_row(make_row('healthy', 0.030, 1.0, pwm=80), self.model))


class ThresholdTests(unittest.TestCase):
    def test_percentile_interpolates(self):
        self.assertEqual(percentile([1, 2, 3, 4], 0.5), 2.5)
        self.assertEqual(percentile([5], 0.95), 5)
        self.assertIsNone(percentile([], 0.95))

    def test_evaluate_separates_healthy_and_fault(self):
        model = fit_healthy([make_row('healthy', 0.030, 1.0),
                             make_row('healthy', 0.031, 1.1)], ['current_mean', 'vib_rms_x'])
        rows = [make_row('healthy', 0.030, 1.0, session='ht', split='test'),
                make_row('imbalance', 0.060, 1.0, session='ft', split='test')]
        metrics = evaluate(rows, model, 5.0)
        self.assertEqual(metrics['sessions']['ht']['alarms'], 0)
        self.assertEqual(metrics['sessions']['ft']['alarms'], 1)


if __name__ == '__main__':
    unittest.main()
