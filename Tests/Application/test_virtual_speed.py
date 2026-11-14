import unittest

from App.AI import virtual_speed as vs

# encoder-era healthy means (14 Nov 2026): 40/60/80 % on a 12.68 V bus
TRAIN = [(40, 12.68, 42.24), (60, 12.68, 65.51), (80, 12.67, 91.75)] * 3
MODEL = dict(schema=vs.SCHEMA, coefficients=vs.fit(TRAIN))


def record(**features):
    f = dict(speed_rpm_mean=None, current_per_rpm=None, voltage_mean=12.68, current_mean=0.061)
    f.update(features)
    return dict(pwm_percent=40, features=f, null_count=2,
                null_reasons={'speed_rpm_mean': 'missing_channel_5',
                              'current_per_rpm': 'missing_channel_5'})


class VirtualSpeed(unittest.TestCase):
    def test_fit_reproduces_the_duty_curve(self):
        for pwm, volt, rpm in TRAIN[:3]:
            self.assertAlmostEqual(vs.estimate(MODEL['coefficients'], pwm, volt), rpm, delta=0.05)

    def test_current_does_not_change_the_estimate(self):
        c = MODEL['coefficients']
        self.assertEqual(vs.estimate(c, 40, 12.68, 0.061), vs.estimate(c, 40, 12.68, 0.080))

    def test_no_estimate_without_supply_or_drive(self):
        c = MODEL['coefficients']
        self.assertIsNone(vs.estimate(c, 40, 2.0, 0.0))
        self.assertIsNone(vs.estimate(c, 40, 12.68, 0.002))
        self.assertIsNone(vs.estimate(c, 0, 12.68, 0.061))

    def test_fills_missing_speed_and_marks_source(self):
        r = record()
        self.assertTrue(vs.apply_to_record(r, MODEL))
        self.assertAlmostEqual(r['features']['speed_rpm_mean'], 42.24, delta=0.05)
        self.assertAlmostEqual(r['features']['current_per_rpm'], 0.061 / r['features']['speed_rpm_mean'])
        self.assertEqual(r['speed_source'], 'virtual')
        self.assertEqual(r['null_reasons'], {})
        self.assertEqual(r['null_count'], 0)

    def test_real_encoder_speed_is_never_replaced(self):
        r = record(speed_rpm_mean=40.0)
        self.assertFalse(vs.apply_to_record(r, MODEL))
        self.assertEqual(r['features']['speed_rpm_mean'], 40.0)
        self.assertNotIn('speed_source', r)

    def test_supply_loss_window_stays_empty(self):
        r = record(voltage_mean=0.5, current_mean=0.0)
        self.assertFalse(vs.apply_to_record(r, MODEL))
        self.assertIsNone(r['features']['speed_rpm_mean'])


if __name__ == '__main__':
    unittest.main()
