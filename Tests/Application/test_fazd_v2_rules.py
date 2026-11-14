import unittest

from App.AI.fazd_v2.evaluate import baseline_pairs
from App.AI.fazd_v2.rules import RuleEngine

BASE = {40: dict(current_mean=0.0616, current_std=0.00045, speed_rpm_mean=42.8, thermal_rise=3.0)}


def window(**kw):
    f = dict(voltage_mean=12.68, current_mean=0.0616, current_std=0.00045,
             speed_rpm_mean=42.8, thermal_rise=3.0)
    f.update(kw)
    return f


class SessionBaselineRules(unittest.TestCase):
    def setUp(self):
        self.rules = RuleEngine(BASE, session_baseline=True)

    def test_healthy_window_raises_nothing(self):
        out = self.rules.assess(window(), 40)
        self.assertFalse(any(out[k] for k in ('supply', 'encoder', 'current', 'thermal')))

    def test_warm_up_mean_shift_without_ripple_is_not_overload(self):
        # healthy-03 vs healthy-02: mean x1.25, std x1.2
        out = self.rules.assess(window(current_mean=0.0616 * 1.25, current_std=0.00045 * 1.2), 40)
        self.assertAlmostEqual(out['current_ratio'], 1.25)
        self.assertFalse(out['current'])

    def test_friction_raises_mean_and_ripple(self):
        # overload-01 at 40 %: mean x1.18, std x2.9
        out = self.rules.assess(window(current_mean=0.0616 * 1.18, current_std=0.00045 * 2.9), 40)
        self.assertTrue(out['current'])

    def test_ripple_alone_is_not_overload(self):
        out = self.rules.assess(window(current_std=0.00045 * 4), 40)
        self.assertFalse(out['current'])

    def test_severe_mean_alone_is_overload(self):
        out = self.rules.assess(window(current_mean=0.0616 * 2.1), 40)
        self.assertTrue(out['current'])

    def test_supply_loss_is_not_an_encoder_fault(self):
        out = self.rules.assess(window(voltage_mean=2.0, current_mean=0.0, speed_rpm_mean=0.0), 40)
        self.assertTrue(out['supply'])
        self.assertFalse(out['encoder'])
        self.assertFalse(out['current'])

    def test_encoder_fault_needs_a_driven_motor(self):
        self.assertTrue(self.rules.assess(window(speed_rpm_mean=0.0), 40)['encoder'])
        self.assertFalse(self.rules.assess(window(speed_rpm_mean=0.0, current_mean=0.001), 40)['encoder'])

    def test_missing_speed_is_not_an_encoder_fault(self):
        self.assertFalse(self.rules.assess(window(speed_rpm_mean=None), 40)['encoder'])

    def test_zero_duty_has_no_supply_alarm(self):
        self.assertFalse(self.rules.assess(window(voltage_mean=0.0), 0)['supply'])


class ReferenceBaselineRules(unittest.TestCase):
    def test_pooled_reference_never_flags_current(self):
        rules = RuleEngine(BASE, session_baseline=False)
        out = rules.assess(window(current_mean=0.0616 * 2.5, current_std=0.00045 * 5), 40)
        self.assertFalse(out['current'])


class BaselinePairing(unittest.TestCase):
    def sessions(self):
        mk = lambda sid, cls, boot, setup='S1', base=None: dict(
            session_id=sid, **{'class': cls}, boot=boot,
            setup=dict(setup_id=setup, **({'baseline': base} if base else {})))
        return [mk('h1', 'healthy', 1), mk('h2', 'healthy', 2), mk('h3', 'healthy', 2),
                mk('f1', 'imbalance', 3),
                mk('a', 'healthy', 4, 'S4'), mk('o', 'overload', 4, 'S4', 'a (before)'),
                mk('p', 'healthy', 5, 'S4')]

    def test_same_boot_only_for_s1(self):
        pairs = baseline_pairs(self.sessions())
        self.assertIsNone(pairs['h1'])          # alone in its boot
        self.assertEqual(pairs['h3'], 'h2')
        self.assertEqual(pairs['h2'], 'h3')
        self.assertIsNone(pairs['f1'])          # no healthy session in boot 3

    def test_named_baseline_and_cross_boot_for_bench_setups(self):
        pairs = baseline_pairs(self.sessions())
        self.assertEqual(pairs['o'], 'a')
        self.assertEqual(pairs['p'], 'a')        # S4 allows another boot


if __name__ == '__main__':
    unittest.main()
