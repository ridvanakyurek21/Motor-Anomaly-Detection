import unittest

from App.AI.signal_quality import (RPM_FEATURES, QualityParams, apply_to_record,
                                   detect_intervals, phase_summary)

S = 1_000_000  # one second in microseconds
PHASE = [(40, 0, 60 * S)]


def encoder(rpm_at, step_us=50_000, end=60 * S):
    return [(t, rpm_at(t)) for t in range(0, end + 1, step_us)]


def ina(current_at=lambda t: 0.060, volt_at=lambda t: 12.68, step_us=100_000, end=60 * S):
    return [(t, current_at(t), volt_at(t)) for t in range(0, end + 1, step_us)]


def record(start_s, end_s, status='labeled'):
    features = {name: 1.0 for name in RPM_FEATURES}
    features.update(vib_rms_y=2.0, current_mean=0.06)
    return dict(start_us=int(start_s * S), end_us=int(end_s * S), label_status=status,
                features=features, null_reasons={}, null_count=0)


class DetectIntervals(unittest.TestCase):
    def test_clean_phase_has_no_intervals(self):
        self.assertEqual(detect_intervals(PHASE, encoder(lambda t: 42.8), ina()), [])

    def test_short_encoder_dropout_with_normal_current(self):
        rpm = lambda t: 0.0 if 20 * S <= t < 21 * S else 42.8
        out = detect_intervals(PHASE, encoder(rpm), ina())
        self.assertEqual([item['reason'] for item in out], ['encoder_dropout'])
        self.assertLessEqual(out[0]['start_us'], 20 * S)
        self.assertGreaterEqual(out[0]['end_us'], 21 * S - 50_000)
        self.assertLess(out[0]['end_us'] - out[0]['start_us'], 3 * S)

    def test_supply_loss_is_not_called_an_encoder_dropout(self):
        lost = lambda t: 30 * S <= t < 40 * S
        rpm = lambda t: 0.0 if lost(t) else 42.8
        out = detect_intervals(PHASE, encoder(rpm),
                               ina(current_at=lambda t: 0.0 if lost(t) else 0.06,
                                   volt_at=lambda t: 2.0 if lost(t) else 12.68))
        self.assertEqual({item['reason'] for item in out}, {'supply_loss'})

    def test_sensor_errors_become_intervals(self):
        out = detect_intervals(PHASE, encoder(lambda t: 42.8), ina(), [(10 * S, 1), (10 * S + 10_000, 4)])
        self.assertEqual([item['reason'] for item in out], ['sensor_error'])

    def test_silent_encoder_for_whole_phase(self):
        out = detect_intervals(PHASE, encoder(lambda t: 0.0), ina())
        summary = phase_summary(PHASE, out)[0]
        self.assertGreater(summary['encoder_dropout'], 0.9)

    def test_spin_up_is_not_a_dropout(self):
        rpm = lambda t: 42.8 * min(1.0, t / (2 * S))  # 2 s ramp, inside the spin-up guard
        self.assertEqual(detect_intervals(PHASE, encoder(rpm), ina(), params=QualityParams()), [])

    def test_pwm_noise_reverse_speed_is_implausible(self):
        out = detect_intervals(PHASE, encoder(lambda t: -180.0), ina())
        summary = phase_summary(PHASE, out)[0]
        self.assertGreater(summary['encoder_implausible'], 0.9)
        self.assertEqual(summary['encoder_dropout'], 0.0)

    def test_overspeed_is_implausible(self):
        rpm = lambda t: 400.0 if 20 * S <= t < 21 * S else 42.8   # > 1.5 x 112 x 0.4
        out = detect_intervals(PHASE, encoder(rpm), ina())
        self.assertEqual([item['reason'] for item in out], ['encoder_implausible'])

    def test_implausible_masks_speed_like_a_dropout(self):
        r = record(15, 25)
        apply_to_record(r, [dict(start_us=20 * S, end_us=21 * S, reason='encoder_implausible')])
        self.assertEqual(r['label_status'], 'labeled')
        self.assertIsNone(r['features']['speed_rpm_mean'])

    def test_zero_duty_phase_only_checks_supply_and_sensors(self):
        out = detect_intervals([(0, 0, 10 * S)], encoder(lambda t: 0.0, end=10 * S), ina(end=10 * S))
        self.assertEqual(out, [])


class ApplyToRecord(unittest.TestCase):
    DROPOUT = [dict(start_us=20 * S, end_us=21 * S, reason='encoder_dropout')]

    def test_dropout_masks_only_speed_features(self):
        r = record(15, 25)
        self.assertEqual(apply_to_record(r, self.DROPOUT), ['encoder_dropout'])
        self.assertEqual(r['label_status'], 'labeled')
        for name in RPM_FEATURES:
            self.assertIsNone(r['features'][name])
            self.assertEqual(r['null_reasons'][name], 'encoder_dropout')
        self.assertEqual(r['features']['vib_rms_y'], 2.0)
        self.assertEqual(r['null_count'], len(RPM_FEATURES))

    def test_window_outside_interval_is_untouched(self):
        r = record(30, 40)
        self.assertEqual(apply_to_record(r, self.DROPOUT), [])
        self.assertEqual(r['features']['speed_rpm_mean'], 1.0)

    def test_supply_loss_excludes_window(self):
        r = record(15, 25)
        apply_to_record(r, [dict(start_us=22 * S, end_us=23 * S, reason='supply_loss')])
        self.assertEqual(r['label_status'], 'excluded_quality')
        self.assertEqual(r['features']['vib_rms_y'], 2.0)  # data kept, only not used

    def test_encoder_fault_sessions_keep_their_speed(self):
        r = record(15, 25)
        self.assertEqual(apply_to_record(r, self.DROPOUT, mask_speed=False), [])
        self.assertEqual(r['features']['speed_rpm_mean'], 1.0)


if __name__ == '__main__':
    unittest.main()
