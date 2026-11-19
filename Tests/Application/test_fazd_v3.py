import cmath
import json
import math
import random
import unittest
from pathlib import Path

from App.AI.fazd_v2.evaluate import baseline_pairs
from App.AI.fazd_v3 import core
from App.AI.fazd_v3.extra import current_amp_1x

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / 'App/AI/work/faz-c-veri-v1/sessions.json'


class Causal(unittest.TestCase):
    def setUp(self):
        self.reg = json.loads(REGISTRY.read_text())['sessions']
        self.order = [s['session_id'] for s in self.reg]

    def test_causal_baseline_is_never_recorded_later(self):
        for sid, base in core.pairs(self.reg, 'causal').items():
            if base is not None:
                self.assertLess(self.order.index(base), self.order.index(sid), sid)

    def test_any_mode_reproduces_the_v2_pairing(self):
        self.assertEqual(core.pairs(self.reg, 'any'), baseline_pairs(self.reg))

    def test_overload_02_falls_back_to_the_previous_boot(self):
        causal = core.pairs(self.reg, 'causal')
        self.assertEqual(causal['overload-02'], 'healthy-12')
        self.assertIsNone(causal['healthy-02'])


class Metrics(unittest.TestCase):
    def test_clopper_pearson_three_of_three(self):
        lo, hi = core.clopper_pearson(3, 3)
        self.assertAlmostEqual(lo, 0.025 ** (1 / 3), places=4)   # 0.292
        self.assertEqual(hi, 1.0)

    def test_persistence_needs_two_consecutive_windows(self):
        starts = [i * 2_000_000 for i in range(6)]
        self.assertEqual(core.session_decision([None, 'x', None, 'x', None, None], starts)[0], None)
        label, first, events = core.session_decision([None, 'x', 'x', 'x', None, None], starts)
        self.assertEqual((label, first, events), ('x', 4.0, 1))


class Features(unittest.TestCase):
    def test_current_amp_1x_recovers_a_known_tone(self):
        rng = random.Random(3)
        rpm, amp = 60.0, 0.002          # 1 Hz, 2 mA
        t, pts = 0.0, []
        while t < 10.0:
            pts.append((t, 0.06 + amp * math.sin(2 * math.pi * rpm / 60 * t + 0.4) + rng.gauss(0, 0.0003)))
            t += 0.1 + rng.choice((0, 0.001, -0.001))
        self.assertAlmostEqual(current_amp_1x(pts, rpm * 0.97), amp, delta=0.0003)   # 3 % speed error
        self.assertIsNone(current_amp_1x(pts, None))

    def test_residual_of_the_baseline_itself_is_zero_at_the_median(self):
        rows = [dict(pwm_percent=40, features=dict(current_mean=0.06 + i * 1e-4, current_std=0.0004,
                                                     thermal_rise=1.0), extra={}) for i in range(5)]
        base = core.baseline_stats({'b': rows}, 'b')
        res = core.residual(rows[2], base, vib_ok=False)
        self.assertAlmostEqual(res['current_mean'], 0.0, places=6)
        self.assertAlmostEqual(res['thermal_rise'], 0.0)
        self.assertIsNone(res['vib_rms_x'])


class Order1x(unittest.TestCase):
    """Order-tracked 1x current test (App/AI/fazd_v3/order1x.py)."""

    @staticmethod
    def stream(amp_ma, seconds=60.0, rpm=66.0, noise_ma=0.5, seed=1):
        rng = random.Random(seed)
        enc, ina, t = [], [], 0.0
        while t <= seconds:
            enc.append((int(t * 1e6), int(rpm / 60.0 * t * 3960)))
            t += 0.0515
        t = 0.0
        while t <= seconds:
            theta = 2 * math.pi * rpm / 60.0 * t
            i = 0.08 + (amp_ma * math.sin(theta + 1.0) + rng.gauss(0, noise_ma)) * 1e-3
            ina.append((int(t * 1e6), i))
            t += 0.1
        return enc, ina

    def run_phase(self, amp_ma, seed=1):
        from App.AI.fazd_v3.order1x import window_results
        enc, ina = self.stream(amp_ma, seed=seed)
        return window_results([(60, 0, 60_000_000)], enc, ina, [(48_000_000, 58_000_000)])[0]

    def test_shaft_locked_tone_is_detected(self):
        res = self.run_phase(0.3)                 # like real imbalance-05: 0.2-0.3 mA in 0.5 mA noise
        self.assertLess(res['p'], 1e-3)
        self.assertAlmostEqual(res['amp'], 0.0003, delta=0.0001)

    def test_noise_only_rarely_crosses_the_threshold(self):
        hits = sum(self.run_phase(0.0, seed=s)['p'] < 1e-3 for s in range(40))
        self.assertLessEqual(hits, 1)

    def test_no_decision_before_twenty_turns(self):
        from App.AI.fazd_v3.order1x import window_results
        enc, ina = self.stream(0.3)
        self.assertIsNone(window_results([(60, 0, 60_000_000)], enc, ina, [(0, 10_000_000)])[0])


class VibTach(unittest.TestCase):
    """Vibration tachometer (App/AI/fazd_v3/vibtach.py): shaft angle from the aliased motor-shaft tone."""

    @staticmethod
    def adxl(rpm, seconds=50.0, fs=96.46, tone=20.0, noise=10.0, seed=2):
        rng = random.Random(seed)
        out = []
        for n in range(int(seconds * fs)):
            t = n / fs
            th_m = 2 * math.pi * 90 * rpm / 60 * t
            x = 245 + tone * math.sin(th_m + 0.3) + rng.gauss(0, noise)
            out.append((int(t * 1e6), n + 1000, int(round(x)), int(round(rng.gauss(7, noise))),
                        int(round(rng.gauss(136, noise)))))
        return out

    def test_recovers_speed_with_a_two_percent_coarse_error(self):
        from App.AI.fazd_v3.vibtach import track
        for rpm in (44.3, 67.2, 92.4):          # alias near 30 Hz, 4 Hz (mirror case) and 43 Hz
            tr = track(self.adxl(rpm), rpm * 0.98)
            self.assertIsNotNone(tr['points'], rpm)
            self.assertAlmostEqual(tr['rpm'], rpm, delta=0.15)

    def test_no_lock_without_a_tone(self):
        from App.AI.fazd_v3.vibtach import track
        self.assertIsNone(track(self.adxl(67.2, tone=0.0), 66.0)['points'])


class Robustness(unittest.TestCase):
    def test_clean_removes_spikes_and_steps_but_keeps_the_1x_tone(self):
        from App.AI.fazd_v3.order1x import clean
        rng = random.Random(4)
        t = [i * 0.1 for i in range(600)]
        tone = [0.0003 * math.sin(2 * math.pi * 1.1 * x) for x in t]
        x = [0.08 + a + rng.gauss(0, 0.0004) + (0.002 if 200 <= i < 400 else 0.0) for i, a in enumerate(tone)]
        for i in range(0, 600, 97):
            x[i] += 0.02
        y = clean(x)
        self.assertLess(max(abs(v) for v in y), 0.003)
        amp = 2 / len(y) * abs(sum(v * cmath.exp(-2j * math.pi * 1.1 * s) for v, s in zip(y, t)))
        self.assertAlmostEqual(amp, 0.0003, delta=0.0001)

    def test_session_labels_report_every_persistent_fault(self):
        starts = [i * 2_000_000 for i in range(8)]
        labels = ['encoder', 'encoder', None, 'imbalance', 'imbalance', 'imbalance', None, 'loose_mount']
        self.assertEqual(core.session_labels(labels, starts), ['encoder', 'imbalance'])

    def test_tone_threshold_covers_the_session_spread(self):
        healthy = [dict(_tone=math.log(2.2), _sid='a', _pwm=80, current_mean=0.0, current_amp_1x=None,
                        vib_rms_x=0, vib_rms_y=0, vib_rms_z=0, vib_kurtosis_x=0, vib_kurtosis_z=0)] * 20
        rules = core.RulesV2.fit(healthy, use_loose=True, use_vib=True)
        self.assertGreaterEqual(math.exp(rules.tone_log), 2.2 * 1.3 - 1e-9)


if __name__ == '__main__':
    unittest.main()
