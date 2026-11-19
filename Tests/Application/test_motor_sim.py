import statistics
import unittest

from App.AI.features import extract_features
from App.AI.synthetic.motor_sim import DEVICE, Bench
from App.AI.timebase import TimeBasePolicy, TimeBaseWindows

ENV = dict(ambient_c=25.0, humidity_pct=35.0, pressure_pa=89450.0, supply_v=12.68)


def day(setup='S4'):
    return dict(day_id='T', setup=setup, boot=900009999, seed=1, environment=dict(ENV), sessions=[])


def run(phases, faults=None, setup='S4', seed=1):
    bench = Bench(day(setup), seed)
    samples, intervals = bench.run(phases, faults or {}, setup == 'S5')
    builder = TimeBaseWindows(TimeBasePolicy())
    windows = []
    for s in samples:
        windows.extend(builder.push(DEVICE, s))
    windows.extend(builder.finish())
    return samples, intervals, windows, builder


def channel(samples, sensor, key, start_s=4.0, stop_before_end_s=1.0):
    """Values from start_s after the first sample until stop_before_end_s before the motor stops."""
    t0, t1 = samples[0]['timestamp_us'], samples[-1]['timestamp_us']
    return [s['values'][key] for s in samples if s['sensor'] == sensor
            and s['timestamp_us'] - t0 > start_s * 1e6 and t1 - s['timestamp_us'] > stop_before_end_s * 1e6]


class MotorSim(unittest.TestCase):
    def test_raw_stream_passes_the_real_window_pipeline(self):
        samples, _, windows, builder = run(((40, 20.0),))
        self.assertGreaterEqual(len(windows), 4)
        self.assertEqual(builder.summary()['rejected_samples'], 0)
        f = extract_features(windows[-2])['features']
        self.assertAlmostEqual(windows[-2]['native_rate_hz'], 96.5, delta=0.3)
        # measured S4 healthy 60-63 mA; a fresh start adds up to 4 % warm-up friction
        self.assertTrue(0.058 <= f['current_mean'] <= 0.068, f['current_mean'])
        self.assertAlmostEqual(f['voltage_mean'], 12.68, delta=0.003)

    def test_load_torque_adds_duty_times_motor_current(self):
        base = {d: statistics.mean(channel(run(((d, 12.0),))[0], 2, 'current_a')) for d in (40, 80)}
        load = dict(load=dict(torque_nm=0.0145))
        loaded = {d: statistics.mean(channel(run(((d, 12.0),), load)[0], 2, 'current_a')) for d in (40, 80)}
        d40, d80 = loaded[40] - base[40], loaded[80] - base[80]
        self.assertAlmostEqual(d40, 0.0102, delta=0.0015)   # overload-02: +10.2 mA at 40 %
        self.assertAlmostEqual(d80 / d40, 2.0, delta=0.15)  # supply current = q + d * I_motor

    def test_supply_dropout_reads_near_zero_bus(self):
        samples = run(((60, 20.0),), dict(supply=dict(dropouts=((8.0, 3.0),))))[0]
        volts = channel(samples, 2, 'voltage_v')
        self.assertLess(min(volts), 0.5)
        self.assertGreater(max(volts), 12.5)

    def test_dead_encoder_reports_zero_speed(self):
        samples = run(((60, 15.0),), dict(encoder=dict(mode='dead')), setup='S5')[0]
        self.assertTrue(all(abs(r) < 1e-9 for r in channel(samples, 5, 'rpm')))
        healthy = run(((60, 15.0),), setup='S5')[0]
        self.assertAlmostEqual(statistics.mean(channel(healthy, 5, 'rpm')), 66.0, delta=1.5)

    def test_same_seed_same_data(self):
        a = run(((40, 6.0),), seed=7)[0]
        b = run(((40, 6.0),), seed=7)[0]
        self.assertEqual([s['values'] for s in a[:500]], [s['values'] for s in b[:500]])


if __name__ == '__main__':
    unittest.main()
