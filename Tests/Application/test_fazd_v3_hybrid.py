import math
import random
import sys
import unittest
from pathlib import Path

from App.AI.fazd_v3 import hybrid


def rows(n=60, seed=1, **means):
    rng = random.Random(seed)
    base = dict(cur_med=0.062, volt=12.68, ntc=28.0, bme_t=27.0, bme_h=35.0, adxl_mean_x=245.0, adxl_rms_x=10.0)
    base.update(means)
    out = []
    for _ in range(n):
        out.append(dict(cur_med=base['cur_med'] * (1 + rng.gauss(0, 0.005)), volt=base['volt'] + rng.gauss(0, 0.001),
                        ntc=base['ntc'] + rng.gauss(0, 0.1), bme_t=base['bme_t'] + rng.gauss(0, 0.05),
                        bme_h=base['bme_h'] + rng.gauss(0, 0.3), adxl_mean_x=base['adxl_mean_x'] + rng.gauss(0, 0.5),
                        adxl_rms_x=base['adxl_rms_x'] * (1 + rng.gauss(0, 0.05))))
    return out


PRIOR = dict(features={k: spec[1] for k, spec in hybrid.AI_SPEC.items()}, tau=6.0)


class NormalModelTest(unittest.TestCase):
    def setUp(self):
        self.m = hybrid.NormalModel(PRIOR).fit({40: rows()})

    def test_normal_sample_scores_low(self):
        zs = self.m.z(rows(1, seed=9)[0], 40)
        self.assertLess(self.m.pct(zs), 60.0)

    def test_heated_ambient_sensor_is_the_top_deviation(self):
        x = rows(1, seed=9)[0]
        x['bme_t'] += 15.0
        zs = self.m.z(x, 40)
        self.assertGreater(self.m.pct(zs), 100.0)
        top = self.m.explain(zs, x, 40)[0]
        self.assertEqual((top['feature'], top['category']), ('bme_t', 'ambient'))
        self.assertIn('ortam sıcaklığı', top['text'])

    def test_categories_follow_the_sign(self):
        self.assertEqual(hybrid.category('cur_std', -9), 'current_frozen')
        self.assertEqual(hybrid.category('cur_std', 9), 'current_ripple')
        self.assertEqual(hybrid.category('adxl_rms_y', -9), 'vib_lost')
        self.assertEqual(hybrid.category('ntc', -9), 'ntc_low')

    def test_scale_never_below_the_floor(self):
        flat = [dict(volt=12.68) for _ in range(20)]               # zero spread in commissioning
        m = hybrid.NormalModel(dict(features={}, tau=6.0)).fit({60: flat})
        self.assertGreaterEqual(m.scale[60]['volt'], hybrid.AI_SPEC['volt'][1])

    def test_missing_channel_is_skipped_not_alarmed(self):
        x = rows(1, seed=9)[0]
        x.pop('bme_h')
        self.assertNotIn('bme_h', self.m.z(x, 40))

    def test_state_round_trip(self):
        m2 = hybrid.NormalModel(PRIOR).load(self.m.state())
        x = rows(1, seed=3)[0]
        self.assertAlmostEqual(self.m.pct(self.m.z(x, 40)), m2.pct(m2.z(x, 40)))


class PriorTest(unittest.TestCase):
    def test_prior_learns_drift_and_threshold(self):
        rng = random.Random(5)
        runs = []
        for k in range(4):
            center = {40: dict(ntc=28.0)}
            ticks = [(40, dict(ntc=28.0 + 0.5 * k + rng.gauss(0, 0.8))) for _ in range(300)]
            runs.append(dict(center=center, s_comm={40: dict(ntc=0.1)}, ticks=ticks))
        prior = hybrid.fit_prior(runs)
        self.assertGreater(prior['features']['ntc'], 0.5)
        self.assertGreaterEqual(prior['tau']['ntc'], hybrid.TAU_MIN)       # one threshold per feature
        self.assertEqual(prior['tau']['bme_h'], 2 * hybrid.TAU_MIN)         # no data -> conservative default
        self.assertEqual(len(prior['run_max']), 4)

    def test_quiet_board_adxl_drops_the_spectrum_shape_features(self):
        quiet = [dict(adxl_rms_x=1.4, adxl_rms_y=1.3, adxl_rms_z=2.0, vib_kurt=3.0, vib_centroid=20.0)] * 20
        m = hybrid.NormalModel(PRIOR).fit({40: quiet})
        self.assertNotIn('vib_kurt', m.center[40])
        self.assertIn('adxl_rms_x', m.center[40])


class MonitorOnSimulator(unittest.TestCase):
    """End to end: simulated commissioning, then healthy / ambient change / overload."""

    @classmethod
    def setUpClass(cls):
        from App.AI import virtual_speed
        from App.AI.synthetic.motor_sim import Bench
        from App.AI.fazd_v3 import core
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        vs = virtual_speed.load(root / 'App/AI/work/virtual-speed/model.json')
        rules = core.RulesV2(1.30, 3.0, math.log(1.77), math.log(1.25), True, True, True)
        rules.tone_log = math.log(2.7)
        day = dict(day_id='T', setup='S4', boot=900007777, seed=3,
                   environment=dict(ambient_c=25.0, humidity_pct=35.0, pressure_pa=89450.0, supply_v=12.68))
        bench = Bench(day, 3)
        phases = ((40, 30.0), (60, 30.0), (80, 30.0))
        mon = hybrid.Monitor(rules, vs, PRIOR, use_encoder=False)
        samples, ph = bench.run(phases, {}, False)
        hybrid.feed(mon, samples, ph, monitoring=False)
        cls.problems = mon.finish_commissioning()
        cls.runs = {}
        for name, faults in (('healthy', {}), ('sun', dict(ambient_step=dict(at_s=5.0, delta_c=12.0, tau_s=5.0))),
                             ('load', dict(load=dict(torque_nm=0.022, stick_slip=0.25)))):
            bench.idle(20.0)
            samples, ph = bench.run(phases, faults, False)
            cls.runs[name] = hybrid.feed(mon, samples, ph, monitoring=True)

    def labels(self, name):
        out = set()
        for d in self.runs[name]:
            if d['status'] == 'anomaly':
                out.update(d['labels'] + d['ai_labels'])
        return out

    def test_commissioning_is_valid(self):
        self.assertEqual(self.problems, [])

    def test_healthy_run_has_no_anomaly(self):
        self.assertEqual(self.labels('healthy'), set())

    def test_ambient_change_is_found_by_the_ai_or_the_ambient_rule(self):
        self.assertTrue(self.labels('sun') & {'ai:ambient', 'ambient'}, self.labels('sun'))

    def test_overload_is_named_by_the_rules(self):
        self.assertIn('overload', self.labels('load'))


class FalseAlarmGuards(unittest.TestCase):
    """Behaviour fixed after the false-alarm analysis on the real healthy pairs."""

    def test_a_cooler_motor_is_not_an_anomaly_but_a_hotter_one_is(self):
        m = hybrid.NormalModel(PRIOR).fit({40: rows(ntc=32.0)})
        cool, hot = rows(1, seed=4, ntc=32.0)[0], rows(1, seed=4, ntc=32.0)[0]
        cool['ntc'] -= 4.5                  # cooled down between the recordings (healthy-09 -> imbalance-04-pre)
        hot['ntc'] += 4.5
        self.assertLess(m.pct(m.z(cool, 40)), 100.0)
        self.assertGreater(m.pct(m.z(hot, 40)), 100.0)

    def test_current_ripple_ignores_a_single_spike(self):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        rng = random.Random(2)
        for k in range(40):
            t = 1_000_000 + k * 100_000
            c = 0.110 + rng.gauss(0, 0.0005) + (0.006 if k == 35 else 0.0)
            pipe.push(dict(boot=1, record=k, flags=1, timestamp_us=t, sensor=2, status=0, sequence=k,
                           values=dict(current_a=c, voltage_v=12.67, power_w=1.4)))
        f = hybrid.fast_features(pipe)
        self.assertLess(f['cur_std'], 0.0009)            # pstdev with the spike would be ~0.0014

    def test_fast_vibration_rule_ignores_quantisation_noise(self):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        pipe.fast_base = dict(ntc=None, bme=None, vib={60: 1.4})
        pipe.begin_phase(60, 0)
        rng = random.Random(3)
        for k in range(1000):                            # 10 s of board-level noise, ~2.9 counts RMS
            pipe.push(dict(boot=1, record=k, flags=1, timestamp_us=k * 10_000, sensor=1, status=0, sequence=k,
                           values=dict(x_raw=int(round(rng.gauss(29, 2.9))), y_raw=-16, z_raw=-217)))
        labels = [lab for lab, _, _ in pipe.fast_checks()]
        self.assertNotIn('vibration', labels)            # x2 of 1.4 counts but only +1.5 counts absolute


class OneSidedButFrozenStillAlarms(unittest.TestCase):
    def setUp(self):
        base = [dict(cur_std=0.0005 * (1 + 0.05 * math.sin(k)), adxl_rms_x=10.0 * (1 + 0.03 * math.cos(k)))
                for k in range(40)]
        self.m = hybrid.NormalModel(PRIOR).fit({80: base})

    def test_calmer_current_is_normal(self):
        self.assertLess(self.m.pct(self.m.z(dict(cur_std=0.00012, adxl_rms_x=10.0), 80)), 100.0)

    def test_frozen_current_alarms(self):
        zs = self.m.z(dict(cur_std=0.0, adxl_rms_x=10.0), 80)
        self.assertGreater(self.m.pct(zs), 100.0)
        self.assertEqual(self.m.explain(zs, dict(cur_std=0.0, adxl_rms_x=10.0), 80)[0]['category'], 'current_frozen')

    def test_frozen_adxl_alarms_but_calmer_vibration_does_not(self):
        self.assertGreater(self.m.pct(self.m.z(dict(cur_std=0.0005, adxl_rms_x=0.0), 80)), 100.0)
        self.assertLess(self.m.pct(self.m.z(dict(cur_std=0.0005, adxl_rms_x=4.5), 80)), 100.0)


class QuietAdxl(unittest.TestCase):
    def test_board_noise_doubling_is_normal_but_shaking_alarms(self):
        quiet = [dict(adxl_rms_x=1.4 * (1 + 0.1 * math.sin(k))) for k in range(40)]
        m = hybrid.NormalModel(PRIOR).fit({60: quiet})
        self.assertLess(m.pct(m.z(dict(adxl_rms_x=2.8), 60)), 100.0)       # x2 of quantisation noise
        self.assertGreater(m.pct(m.z(dict(adxl_rms_x=30.0), 60)), 100.0)    # a real shake


class MultipleAnomalies(unittest.TestCase):
    def test_two_simultaneous_anomalies_are_both_reported(self):
        from App.AI.fazd_v3 import core
        rules = core.RulesV2(1.30, 3.0, math.log(1.77), math.log(1.25), True, True, True)
        rules.tone_log = math.log(2.7)
        mon = hybrid.Monitor(rules, None, PRIOR)
        mon.model.fit({40: rows()})
        mon.ready, mon.monitoring = True, True
        mon.pipe.base, mon.pipe.fast_base = {}, dict(ntc=None, bme=None, vib={})
        mon.pipe.begin_phase(40, 0)
        mon.pipe.latest_us = 10_000_000
        x = rows(1, seed=9)[0]
        x['bme_h'] += 25.0
        x['volt'] -= 0.5
        import unittest.mock as mock
        with mock.patch.object(hybrid, 'fast_features', return_value=x), \
                mock.patch.object(hybrid.Pipeline, 'sensor_faults', return_value=[]), \
                mock.patch.object(hybrid.Pipeline, 'fast_checks', return_value=[]):
            dec = None
            for _ in range(3):
                dec = mon.tick()
        self.assertEqual(dec['status'], 'anomaly')
        self.assertEqual(set(dec['ai_labels']), {'ai:humidity', 'ai:voltage'})


def _stream(pipe, seconds, adxl_hz, adxl_lag_us=0, gap_every=0, current=0.062, t0=0, seed=4):
    """ADXL + INA226 samples in ARRIVAL order: the ADXL arrives adxl_lag_us late (congested UART)."""
    rng = random.Random(seed)
    events = []
    for k in range(int(seconds * adxl_hz)):
        t = t0 + int(k * 1e6 / adxl_hz)
        flags = 3 if gap_every and k % gap_every == 0 else 1
        events.append((t + adxl_lag_us, dict(boot=1, record=0, flags=flags, timestamp_us=t, sensor=1, status=0,
                                             sequence=k, values=dict(x_raw=int(round(rng.gauss(136, 10))),
                                                                     y_raw=-4, z_raw=258))))
    for k in range(int(seconds * 10)):
        t = t0 + k * 100_000
        events.append((t, dict(boot=1, record=0, flags=1, timestamp_us=t, sensor=2, status=0, sequence=k,
                               values=dict(current_a=current * (1 + rng.gauss(0, 0.004)), voltage_v=12.68,
                                           power_w=0.8))))
    events.sort(key=lambda e: e[0])
    events = [e for e in events if e[0] <= t0 + seconds * 1e6]   # what has ARRIVED by the end
    for i, (_, smp) in enumerate(events):
        smp['record'] = i + 1
        pipe.push(smp)


class DegradedStream(unittest.TestCase):
    """Live run 19 Nov 22:25: the UART congested, the ADXL came ~1 s late at ~60 Hz with GAP flags and the
    window builder rejected every window; the AI had silently lost its vibration features."""

    def test_late_slow_adxl_still_gives_the_vibration_features(self):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        _stream(pipe, 8.0, 60.0, adxl_lag_us=1_000_000, gap_every=4)
        f = hybrid.fast_features(pipe)
        self.assertIn('adxl_rms_x', f)
        self.assertIn('adxl_mean_x', f)
        self.assertAlmostEqual(f['adxl_rms_x'], 10.0, delta=2.5)
        self.assertIn('cur_med', f)

    def test_stream_problem_is_reported_but_a_healthy_stream_is_quiet(self):
        bad = hybrid.Pipeline(None, None, use_encoder=False)
        _stream(bad, 8.0, 60.0, adxl_lag_us=1_000_000, gap_every=4)
        codes = {c for c, _ in bad.quality()}
        self.assertTrue({'adxl_rate', 'adxl_lag'} <= codes, codes)
        good = hybrid.Pipeline(None, None, use_encoder=False)
        _stream(good, 8.0, 96.5)
        self.assertEqual(good.quality(), [])

    def test_overload_from_the_raw_current_while_no_window_is_built(self):
        from App.AI.fazd_v3 import core
        rules = core.RulesV2(1.30, 3.0, math.log(1.77), math.log(1.25), True, True, True)
        for factor, expected in ((1.40, True), (1.02, False)):
            pipe = hybrid.Pipeline(rules, None, use_encoder=False)
            pipe.fast_base = dict(ntc=None, bme=None, vib={}, cur={60: 0.086}, cur_std={60: 0.0005})
            pipe.begin_phase(60, 0)
            _stream(pipe, 30.0, 60.0, gap_every=1, current=0.086 * factor)    # every ADXL sample GAP-flagged
            self.assertTrue(pipe.windows_stale())
            self.assertIn('windows', {c for c, _ in pipe.quality()})
            labels = [lab for lab, _, _ in pipe.fast_checks()]
            self.assertEqual('overload' in labels, expected, (factor, labels))

    def test_windows_are_not_stale_on_a_healthy_stream(self):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        _stream(pipe, 30.0, 96.5)
        self.assertFalse(pipe.windows_stale())


class SpeedChange(unittest.TestCase):
    def test_humidity_anomaly_stays_reported_through_a_speed_change(self):
        import unittest.mock as mock
        from App.AI.fazd_v3 import core
        rules = core.RulesV2(1.30, 3.0, math.log(1.77), math.log(1.25), True, True, True)
        rules.tone_log = math.log(2.7)
        mon = hybrid.Monitor(rules, None, PRIOR)
        mon.model.fit({40: rows(), 80: rows(seed=2)})
        mon.ready, mon.monitoring = True, True
        mon.pipe.base, mon.pipe.fast_base = {}, dict(ntc=None, bme=None, vib={})
        x = rows(1, seed=9)[0]
        x['bme_h'] += 25.0                                   # breath on the BME280
        with mock.patch.object(hybrid, 'fast_features', side_effect=lambda pipe: dict(x)), \
                mock.patch.object(hybrid.Pipeline, 'sensor_faults', return_value=[]), \
                mock.patch.object(hybrid.Pipeline, 'fast_checks', return_value=[]):
            mon.begin_phase(40, 0, True)
            mon.pipe.latest_us = 10_000_000
            for _ in range(3):
                dec = mon.tick()
            self.assertEqual(dec['status'], 'anomaly')
            mon.begin_phase(80, 10_000_000, True)            # the other AI features wait SETTLE_US
            mon.pipe.latest_us = 10_500_000
            dec = mon.tick()
        self.assertEqual(dec['status'], 'anomaly')
        self.assertEqual(dec['ai_labels'], ['ai:humidity'])
        self.assertTrue(dec['ai']['partial'])


class LiveDisplay(unittest.TestCase):
    def test_a_new_label_during_an_ongoing_anomaly_is_printed_at_once(self):
        import contextlib
        import io
        from App.AI.tools import fazd_v3_live as live
        disp = live.Display(io.StringIO())
        base = dict(t_us=0, duty=40, ai=None, reasons={}, suspect=[], quality=[],
                    snapshot=dict(cur_ma=62.0, volt=12.68, ntc=27.0, bme=28.0, hum=34.0, vib=1.0))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            disp.show(dict(base, status='anomaly', labels=[], ai_labels=['ai:vibration_shape'], wall='22:25:33'))
            disp.show(dict(base, status='anomaly', labels=['supply'], ai_labels=['ai:vibration_shape'],
                           wall='22:25:37'))                 # 2nd tick: not a periodic line, still printed
            for k in range(3):
                disp.show(dict(base, status='normal', labels=[], ai_labels=[], wall='22:25:4%d' % k))
        self.assertIn('BESLEME KESİLDİ', out.getvalue())
        summary = '\n'.join(disp.summary())
        self.assertIn('BESLEME KESİLDİ (22:25:37)', summary)

    def test_stream_warning_is_printed_once_with_new_problems_added(self):
        import contextlib
        import io
        from App.AI.tools import fazd_v3_live as live
        disp = live.Display(io.StringIO())
        base = dict(t_us=0, duty=40, ai=None, reasons={}, suspect=[], status='normal', labels=[], ai_labels=[],
                    snapshot=dict(cur_ma=62.0, volt=12.68, ntc=27.0, bme=28.0, hum=34.0, vib=None))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            disp.show(dict(base, quality=[['adxl_lag', 'ADXL verisi 0.8 s geriden geliyor']], wall='a'))
            disp.show(dict(base, quality=[['adxl_lag', 'ADXL verisi 0.9 s geriden geliyor']], wall='b'))
            disp.show(dict(base, quality=[['adxl_lag', 'x'], ['windows', '10 s pencereler oluşmuyor']], wall='c'))
            disp.show(dict(base, quality=[], wall='d'))
        text = out.getvalue()
        self.assertEqual(text.count('VERİ AKIŞI BOZUK'), 1)
        self.assertIn('ayrıca: 10 s pencereler', text)
        self.assertIn('normale döndü', text)


class LateSamples(unittest.TestCase):
    """Record order != time order: the ADXL queue lagging the slow sensors (congested UART, 26 Nov: ~4 s) or
    fast-queue leftovers after stop/start (20 Nov: 170 s).  Not a new boot: no stream-time rewind, the lag is
    reported, the arriving ADXL is not a sensor fault."""

    @staticmethod
    def stream(lag_us, boot=7):
        out = []
        for t in range(0, 30_000_000, 100_000):
            out.append((t, dict(sensor=2, values=dict(current_a=0.1, voltage_v=12.6, power_w=1.2))))
            if t % 1_000_000 == 0:
                out.append((t, dict(sensor=4, values=dict(temperature_c=24.0, pressure_pa=90000,
                                                           humidity_percent=40.0))))
            if t % 200_000 == 0:
                out.append((t, dict(sensor=3, values=dict(temperature_c=30.0, adc_code=2000, resistance_ohm=9000))))
        last = 0
        for t in range(0, 30_000_000, 10_000):
            arrive = last = max(last, t + (lag_us if t >= 10_000_000 else 0))
            out.append((arrive, dict(sensor=1, values=dict(x_raw=1, y_raw=2, z_raw=250), t=t)))
        out.sort(key=lambda x: x[0])
        return [dict(boot=boot, record=i, sensor=v['sensor'], flags=1, timestamp_us=v.get('t', a), sequence=i,
                     status=0, values={k: x for k, x in v['values'].items()}) for i, (a, v) in enumerate(out)]

    def run_pipe(self, samples):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        latest, faults, quality = [], [], []
        for s in samples:
            pipe.push(s)
            latest.append(pipe.latest_us)
            if s['sensor'] == 2 and s['timestamp_us'] >= 20_000_000:
                faults.append(tuple(pipe.sensor_faults()))
                quality.append(tuple(c for c, _ in pipe.quality()))
        return pipe, latest, faults, quality

    def test_lagging_adxl_is_reported_not_a_fault(self):
        pipe, latest, faults, quality = self.run_pipe(self.stream(4_000_000))
        self.assertEqual(latest, sorted(latest))                 # stream time never rewinds
        self.assertTrue(faults and all(f == () for f in faults), set(faults))
        self.assertTrue(all('adxl_lag' in q for q in quality), set(quality))

    def test_in_order_stream_unchanged(self):
        _, latest, faults, quality = self.run_pipe(self.stream(0))
        self.assertTrue(all(f == () for f in faults) and all('adxl_lag' not in q for q in quality))

    def test_new_boot_still_resets(self):
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        for s in self.stream(0)[:2000]:
            pipe.push(s)
        before = pipe.latest_us
        s = dict(self.stream(0, boot=8)[0])
        pipe.push(s)
        self.assertLess(pipe.latest_us, before)
        self.assertEqual(pipe.first_us, s['timestamp_us'])


class LiveToolHeartbeat(unittest.TestCase):
    """The live tool polls the UART (= board heartbeat, 500 ms) only between drains: nothing slow may happen
    inside one.  scipy.ndimage was imported lazily by the first order-1x result during the calibration (330-430 ms
    without a poll, FAULT(2) on the board); warm_up() loads it before the motor is armed."""

    def test_warm_up_loads_scipy_before_the_motor_runs(self):
        import subprocess
        code = ('import sys; from App.AI.tools import fazd_v3_live as L; '
                'assert "scipy.ndimage" not in sys.modules; L.warm_up(); assert "scipy.ndimage" in sys.modules')
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=300,
                           cwd=str(Path(__file__).resolve().parents[2]))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
