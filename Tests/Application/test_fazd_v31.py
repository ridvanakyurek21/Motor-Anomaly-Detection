"""v3.1 (App/AI/fazd_v3/v31.py): equivalence with v3 when switched off, impulse gate, current-level hint."""
import copy
import math
import unittest

from App.AI.fazd_v3 import hybrid, v31


def strip(decs):
    return [(d['t_us'], d['status'], tuple(d['labels']), tuple(d['ai_labels']), tuple(d['suspect'])) for d in decs]


class TestCurrentLevel(unittest.TestCase):
    def run_ratio(self, r, n=30, dt=500_000, dup=False):
        c = v31.CurrentLevel()
        out = []
        for k in range(n):
            t = 6_000_000 + k * dt
            out.append(c.step(t, (60, 0), 0.08 * r, math.log(0.08), [], []))
            if dup:
                out.append(c.step(t, (60, 0), 0.08 * r, math.log(0.08), [], []))
        return out

    def test_threshold_and_persistence(self):
        self.assertFalse(any(e['active'] for e in self.run_ratio(1.14)))
        ev = self.run_ratio(1.16)
        first = next(k for k, e in enumerate(ev) if e['active'])
        self.assertEqual(first, 10)                        # 6-tick window filled + 6 ticks persistence - 1
        self.assertTrue(all(e['active'] for e in ev[first:]))

    def test_duplicates_add_no_evidence(self):
        ev = self.run_ratio(1.3, dup=True)
        first = next(k for k, e in enumerate(ev) if e['active'])
        self.assertEqual(first, 20)

    def test_blocked_and_gap_reset(self):
        c = v31.CurrentLevel()
        for k in range(20):
            e = c.step(6_000_000 + k * 500_000, (60, 0), 0.1, math.log(0.08), ['supply'], [])
        self.assertFalse(e['active'])
        for k in range(20):
            e = c.step(20_000_000 + k * 500_000, (60, 0), 0.1, math.log(0.08), [], [['gap', 'x']])
        self.assertFalse(e['active'])

    def test_clear(self):
        c = v31.CurrentLevel()
        t = 6_000_000
        for _ in range(12):
            e = c.step(t, (60, 0), 0.1, math.log(0.08), [], [])
            t += 500_000
        self.assertTrue(e['active'])
        c.step(t, (60, 0), 0.085, math.log(0.08), [], [])
        e = c.step(t + 500_000, (60, 0), 0.085, math.log(0.08), [], [])
        self.assertFalse(e['active'])


class TestRobustness(unittest.TestCase):
    def test_bad_reference_is_invalid(self):
        c = v31.CurrentLevel()
        for ref in (float('nan'), float('inf'), -1e6):
            e = c.step(6_000_000, (60, 0), 0.1, ref, [], [])
            self.assertIsNone(e['ratio'])

    def test_clock_back_resets(self):
        c = v31.CurrentLevel()
        for k in range(12):
            e = c.step(6_000_000 + k * 500_000, (60, 0), 0.1, math.log(0.08), [], [])
        self.assertTrue(e['active'])
        e = c.step(5_000_000 + 1_000_000, (60, 0), 0.1, math.log(0.08), [], [])
        self.assertFalse(e['active'])


class TestTransient(unittest.TestCase):
    def test_previous_phase_is_ignored(self):
        base = [(k * 100_000, 0.08 + (0.0005 if k % 2 else -0.0005)) for k in range(150)]
        spike = base[:20] + [(t, 0.12) for t, _ in base[20:25]] + base[25:]
        self.assertTrue(v31.current_transient(spike, 12_000_000))
        self.assertFalse(v31.current_transient(spike, 12_000_000, since_us=3_000_000))

    def test_gate(self):
        base = [(k * 100_000, 0.08 + (0.0005 if k % 2 else -0.0005)) for k in range(150)]
        self.assertFalse(v31.current_transient(base, 14_900_000))
        spike = base[:100] + [(t, 0.12) for t, _ in base[100:110]] + base[110:]
        self.assertTrue(v31.current_transient(spike, 14_900_000))
        self.assertFalse(v31.current_transient(spike, 40_000_000))       # outside the 12 s span: too few samples
        self.assertFalse(v31.current_transient(base[:10], 900_000))


class TestRealReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from App.AI.tools import claude_v3i_eval as E, v3_statefix as F
        cls.E, cls.F = E, F
        cls.ctx = E.real_context('healthy-06')

    def feed(self, mon, samples):
        c, _, ph, *_ = self.ctx
        return self.E.D.H.feed(mon, copy.deepcopy(samples), ph, True)

    def make(self, cls, **k):
        c, _, _, rules, _ = self.ctx
        E = self.E
        return cls(rules, E.D.E.ctx()['vs'], prior=E.D.S.read(E.D.E.PRIOR), state=copy.deepcopy(c['state']), **k)

    def test_load_state_resets_level(self):
        mon = self.make(v31.Monitor31)
        mon.level.active, mon.level.ratios = True, [1.5] * 6
        mon.load_state(copy.deepcopy(self.ctx[0]['state']))
        self.assertFalse(mon.level.active)
        self.assertEqual(mon.level.ratios, [])

    def test_off_equals_v3_live(self):
        s = self.ctx[1]
        a = strip(self.feed(self.make(hybrid.Monitor), s))
        b = strip(self.feed(self.make(v31.Monitor31, phase_fix=False, impulse_gate=False, level_hint=False), s))
        self.assertEqual(a, b)

    def test_phase_fix_equals_phasesafe(self):
        s = self.ctx[1]
        a = strip(self.feed(self.make(self.F.PhaseSafeMonitor), s))
        b = strip(self.feed(self.make(v31.Monitor31, impulse_gate=False, level_hint=False), s))
        self.assertEqual(a, b)

    def test_impulse_gives_no_red_imbalance(self):
        _, samples, ph, *_ = self.ctx
        s = self.E.perturb(samples, ph, 'impulse', 1.5)
        v3 = self.feed(self.make(self.F.PhaseSafeMonitor), s)
        new = self.feed(self.make(v31.Monitor31), s)
        self.assertTrue(any('imbalance' in d['labels'] for d in v3))           # the bug this fixes
        self.assertFalse(any('imbalance' in d['labels'] for d in new))
        self.assertTrue(any('imbalance' in d['hints'] for d in new))           # shown yellow, not hidden
        self.assertTrue(all(d['status'] != 'anomaly' or d['labels'] or d['ai_labels'] for d in new))

    def test_load_step_gives_yellow_hint(self):
        _, samples, ph, *_ = self.ctx
        s = self.E.perturb(samples, ph, 'step', 1.2)
        new = self.feed(self.make(v31.Monitor31), s)
        hint = [d for d in new if 'overload' in d['hints']]
        self.assertTrue(hint)
        self.assertTrue(all(d['status'] in ('suspect', 'anomaly') for d in hint))
        clean = self.feed(self.make(v31.Monitor31), samples)
        self.assertFalse(any('overload' in d['hints'] for d in clean))


if __name__ == '__main__':
    unittest.main()
