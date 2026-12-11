import unittest
from App.AI.claude_v3i.detectors import CurrentLevel
from App.AI.claude_v3i import metrics as MT
import math

CENTRE = {'cur_med': math.log(0.1)}


def run(ratios, start=0, dt=500_000, phase=(60, 0), quality=(), labels=()):
    det = CurrentLevel()
    out = []
    t = start
    for r in ratios:
        t += dt
        out.append(det.step(t, phase, {'cur_med': 0.1 * r}, CENTRE, list(labels), list(quality))['active'])
    return out


class C1(unittest.TestCase):
    def test_monotone_in_dose(self):
        named = [sum(run([1.0] * 12 + [d] * 60)) for d in [1.0, 1.05, 1.1, 1.15, 1.2, 1.3, 1.5, 2.0]]
        self.assertEqual(named, sorted(named))
        self.assertEqual(named[:3], [0, 0, 0])
        self.assertGreater(named[4], 0)          # x1.20 (the reported gap) is named

    def test_clears_after_release(self):
        seq = run([1.0] * 12 + [1.3] * 30 + [1.0] * 10)
        self.assertTrue(any(seq))
        self.assertFalse(any(seq[-6:]))

    def test_quality_and_sensor_block(self):
        self.assertFalse(any(run([1.3] * 40, quality=['gap'])))
        self.assertFalse(any(run([1.3] * 40, labels=['supply'])))

    def test_settle_period(self):
        self.assertFalse(any(run([1.5] * 9)))     # < 5 s + persistence

    def test_duplicate_timestamp_adds_no_evidence(self):
        det = CurrentLevel()
        t = 6_000_000
        for _ in range(30):
            ev = det.step(t, (60, 0), {'cur_med': 0.13}, CENTRE, [], [])
        self.assertFalse(ev['active'])

    def test_backward_time_resets(self):
        det = CurrentLevel()
        for i in range(20):
            ev = det.step(6_000_000 + i * 500_000, (60, 0), {'cur_med': 0.13}, CENTRE, [], [])
        self.assertTrue(ev['active'])
        ev = det.step(5_000_000, (60, 0), {'cur_med': 0.13}, CENTRE, [], [])
        self.assertFalse(ev['active'])


class Metrics(unittest.TestCase):
    def test_out_of_window_overload_is_wrong(self):
        ph = [(60, 0, 100_000_000)]
        decs = [dict(t_us=t, duty=60, labels=['overload'] if 20e6 <= t <= 90e6 else [], status='anomaly', quality=[])
                for t in range(0, 100_000_000, 500_000)]
        r = MT.score(decs, ph, ['overload'], (20, 40))
        self.assertTrue(r['faults']['overload']['hit'])
        self.assertGreater(r['wrong_ticks'], 0)
        self.assertGreater(r['faults']['overload']['recovery_s'], 15)


if __name__ == '__main__':
    unittest.main()
