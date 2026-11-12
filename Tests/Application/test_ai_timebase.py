import math
import unittest
from App.AI.timebase import TimeBasePolicy, TimeBaseWindows


def sample(n, sensor=1, **overrides):
    s = dict(sensor=sensor, boot=1, record=n + 1, sequence=n, timestamp_us=n * 10000,
             status=0, flags=1, values=dict(x_raw=n % 11, y_raw=2, z_raw=3))
    s.update(overrides)
    return s


def fast_policy(**overrides):
    return TimeBasePolicy(window_s=1, hop_s=0.5, grace_us=0, **overrides)


def feed(builder, count, start=0, step=10000, device='d', first=0):
    output = []
    stamp = start
    for n in range(first, first + count):
        output += builder.push(device, sample(n, timestamp_us=stamp))
        stamp += step
    return output


def peak_frequency(values, fs):
    size = len(values)
    mean = sum(values) / size
    best = (0.0, 0.0)
    for k in range(1, size // 2):
        real = sum((values[i] - mean) * math.cos(2 * math.pi * k * i / size) for i in range(size))
        imag = sum((values[i] - mean) * math.sin(2 * math.pi * k * i / size) for i in range(size))
        amplitude = math.hypot(real, imag) * 2 / size
        if amplitude > best[1]:
            best = (k * fs / size, amplitude)
    return best


class PolicyTests(unittest.TestCase):
    def test_rejects_non_grid_rates(self):
        with self.assertRaises(ValueError):
            TimeBasePolicy(fs_hz=96.9)
        with self.assertRaises(ValueError):
            TimeBasePolicy(window_s=1.005, hop_s=0.5)
        with self.assertRaises(ValueError):
            TimeBasePolicy(window_s=1, hop_s=1.5)
        with self.assertRaises(ValueError):
            TimeBasePolicy(max_gap_us=5000)

    def test_accepts_plan_policy(self):
        policy = TimeBasePolicy()
        self.assertEqual(policy.window_samples, 1000)
        self.assertEqual(policy.hop_samples, 200)
        self.assertEqual(policy.window_us, 10_000_000)


class WindowTests(unittest.TestCase):
    def test_default_policy_is_ten_seconds_and_two_seconds_hop(self):
        builder = TimeBaseWindows()
        output = feed(builder, 1600)
        self.assertGreater(len(output), 1)
        self.assertEqual(output[0]['samples'], 1000)
        self.assertEqual(output[1]['start_us'] - output[0]['start_us'], 2_000_000)
        self.assertEqual(output[0]['end_us'] - output[0]['start_us'], 10_000_000)

    def test_jittered_stamps_form_one_run(self):
        builder = TimeBaseWindows(fast_policy())
        stamp = 0
        output = []
        for n in range(250):
            output += builder.push('d', sample(n, timestamp_us=stamp))
            stamp += 11000 if n % 2 == 0 else 9000
        self.assertEqual(len(output), 3)
        self.assertEqual([w['start_us'] for w in output], [0, 500_000, 1_000_000])
        self.assertEqual(dict(builder.reasons), {})

    def test_gap_flag_splits_and_never_bridges(self):
        builder = TimeBaseWindows(fast_policy())
        output = feed(builder, 150)
        output += builder.push('d', sample(150, timestamp_us=1_500_000, flags=3))
        output += feed(builder, 150, start=1_510_000)
        self.assertEqual(builder.reasons['gap_flag'], 1)
        for window in output:
            self.assertFalse(window['start_us'] < 1_505_000 < window['end_us'])

    def test_status_unknown_flags_and_nonpositive_dt(self):
        for overrides, reason in ((dict(status=-5), 'status'), (dict(flags=9), 'unexpected_flags'),
                                  (dict(flags=0), 'unexpected_flags'),
                                  (dict(timestamp_us=1_400_000), 'nonpositive_dt')):
            builder = TimeBaseWindows(fast_policy())
            feed(builder, 150)
            builder.push('d', sample(150, **overrides))
            self.assertEqual(builder.reasons[reason], 1)

    def test_sequence_break_and_record_order(self):
        for overrides, reason in ((dict(sequence=400), 'sequence_break'), (dict(record=1), 'record_order')):
            builder = TimeBaseWindows(fast_policy())
            feed(builder, 150)
            builder.push('d', sample(150 if reason == 'record_order' else 151, **overrides))
            self.assertEqual(builder.reasons[reason], 1)

    def test_long_gap_starts_new_run_and_drops_no_window(self):
        builder = TimeBaseWindows(fast_policy())
        feed(builder, 150)
        output = builder.push('d', sample(150, timestamp_us=1_600_000))
        output += feed(builder, 150, start=1_610_000, first=151)
        builder.finish()
        self.assertEqual(builder.reasons['long_gap'], 1)
        for window in output:
            self.assertFalse(window['start_us'] < 1_600_000 < window['end_us'])
        self.assertEqual(builder.summary()['runs'], 2)

    def test_identity_change_closes_run(self):
        builder = TimeBaseWindows(fast_policy())
        feed(builder, 150, device='a')
        feed(builder, 150, start=2_000_000, device='b')
        builder.finish()
        summary = builder.summary()
        self.assertEqual(summary['runs'], 2)
        self.assertEqual(builder.reasons['identity_change'], 1)

    def test_short_run_counts_as_uncovered(self):
        builder = TimeBaseWindows(fast_policy())
        feed(builder, 50)
        self.assertEqual(builder.finish(), [])
        summary = builder.summary()
        self.assertEqual(summary['windows'], 0)
        self.assertEqual(summary['uncovered_samples'], 50)
        self.assertEqual(summary['reasons']['short_run'], 1)

    def test_frequency_is_preserved_at_measured_native_rate(self):
        builder = TimeBaseWindows(TimeBasePolicy(grace_us=0))
        stamp = 0
        n = 0
        output = []
        while stamp < 12_000_000:
            value = round(1000 * math.sin(2 * math.pi * 1.83 * stamp / 1e6))
            output += builder.push('d', sample(n, timestamp_us=round(stamp / 1000) * 1000,
                                              values=dict(x_raw=value, y_raw=0, z_raw=0)))
            stamp += 10320
            n += 1
        output += builder.finish()
        self.assertEqual(len(output), 1)
        self.assertAlmostEqual(output[0]['native_rate_hz'], 96.9, places=1)
        frequency, amplitude = peak_frequency(output[0]['x_raw'], 100.0)
        self.assertTrue(1.7 <= frequency <= 1.9, frequency)
        self.assertGreater(amplitude, 500)

    def test_linear_ramp_is_resampled_by_stamp(self):
        builder = TimeBaseWindows(TimeBasePolicy(window_s=1, hop_s=1, grace_us=0))
        stamp = 0
        output = []
        for n in range(110):
            output += builder.push('d', sample(n, timestamp_us=round(stamp / 1000) * 1000,
                                              values=dict(x_raw=n, y_raw=-n, z_raw=0)))
            stamp += 10320
        self.assertEqual(len(output), 1)
        # Stamps are rounded to 1 ms, so 500000 us falls between sample 48 (495000 us)
        # and sample 49 (506000 us); index-based resampling would give 48.4496 here.
        self.assertAlmostEqual(output[0]['x_raw'][50], 48 + 5000 / 11000, places=6)
        self.assertAlmostEqual(output[0]['y_raw'][50], -(48 + 5000 / 11000), places=6)

    def test_channels_are_attached_by_timestamp(self):
        builder = TimeBaseWindows(fast_policy())
        output = []
        for n in range(151):
            stamp = n * 10000
            output += builder.push('d', sample(n, timestamp_us=stamp))
            if n % 10 == 0:
                builder.push('d', dict(sensor=2, boot=1, record=100000 + n, sequence=n // 10,
                                       timestamp_us=stamp, status=0, flags=1,
                                       values=dict(current_a=0.1, voltage_v=12.0, power_w=1.2)))
        self.assertEqual(len(output[0]['channels'][2]), 10)
        self.assertNotIn(3, output[0]['channels'])

    def test_accounting_and_coverage(self):
        builder = TimeBaseWindows(fast_policy())
        feed(builder, 250)
        builder.push('d', sample(250, timestamp_us=2_500_000, flags=3))
        feed(builder, 100, start=2_510_000)
        builder.finish()
        summary = builder.summary()
        self.assertEqual(summary['input_samples'],
                         summary['accepted_samples'] + summary['rejected_samples'])
        self.assertEqual(summary['accepted_samples'],
                         summary['covered_samples'] + summary['uncovered_samples'])
        self.assertLessEqual(summary['sample_coverage'], 1.0)
        self.assertFalse(summary['training_reference_eligible'])

    def test_rate_bounds_are_reported_not_hidden(self):
        builder = TimeBaseWindows(fast_policy())
        windows = feed(builder, 600, step=2500)
        self.assertTrue(windows)
        self.assertAlmostEqual(windows[0]['native_rate_hz'], 400.0, places=1)
        self.assertFalse(windows[0]['rate_within_bounds'])


if __name__ == '__main__':
    unittest.main()
