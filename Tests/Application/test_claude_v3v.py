"""v3-verify harness: injections are physical and type-safe, scorer windows behave."""
import math
import unittest

import numpy as np

from App.AI.tools import claude_v3v_eval as V


def ina(n=600, i0=0.08, dt=100_000):
    return [dict(sensor=2, status=0, timestamp_us=k * dt, record=k, flags=0,
                 values=dict(current_a=i0, voltage_v=12.0)) for k in range(n)]


class TestInjections(unittest.TestCase):
    def test_step_keeps_python_float(self):
        s = ina()
        V.op_step(s, 10e6, 20e6, np.float64(1.3))
        v = [x['values']['current_a'] for x in s]
        self.assertIs(type(v[150]), float)
        self.assertAlmostEqual(v[150], 0.08 * 1.3)
        self.assertEqual(v[50], 0.08)

    def test_imbalance_add_then_remove(self):
        s = ina()
        fn = lambda ts: 2 * math.pi * 1.2 * np.asarray(ts, float) / 1e6       # 1.2 turns/s
        V.op_imb(s, (60, 0, 60e6), 0.004, 0.7, fn)
        x = np.array([q['values']['current_a'] for q in s])
        self.assertAlmostEqual((x.max() - x.min()) / 2 / 0.08, 0.004, places=4)
        rel = V.op_imb(s, (60, 0, 60e6), 0, 0, fn, fit=True)
        self.assertAlmostEqual(rel, 0.004, delta=0.0002)
        x = np.array([q['values']['current_a'] for q in s])
        self.assertLess(x.std(), 0.02 * 0.004 * 0.08)        # >98 % of the 1x component removed
        self.assertIs(type(s[3]['values']['current_a']), float)

    def test_profile(self):
        s = ina()
        V.op_profile(s, 10e6, [(0.0, 1.2), (10.0, 1.2)])
        self.assertAlmostEqual(s[150]['values']['current_a'], 0.096)
        self.assertEqual(s[250]['values']['current_a'], 0.08)


class TestScorer(unittest.TestCase):
    def test_windows_and_wrong(self):
        ph = [(60, 0, 100e6)]
        decs = [dict(t_us=t * 1e6, duty=60, labels=['overload'] if 30 <= t < 40 or t == 90 else [],
                     status='ok', quality=None) for t in range(0, 100)]
        r = V.score_w(decs, ph, {'overload': (30e6, 40e6)})
        self.assertTrue(r['faults']['overload']['hit'])
        self.assertEqual(r['wrong_ticks'], 1)            # t=90 is past the 15 s recovery
        r = V.score_w(decs, ph, {})
        self.assertEqual(r['wrong_ticks'], 11)


if __name__ == '__main__':
    unittest.main()
