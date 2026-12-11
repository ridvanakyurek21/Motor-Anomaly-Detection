import unittest
from App.AI.claude_v3b import monitors as M


class Persistence(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(M.IMB_PERSIST_US, 15_000_000)
        self.assertLess(M.ORDER_P, 1e-3)


class ImpulseRegression(unittest.TestCase):
    """A 1 s x1.5 INA impulse on a clean healthy record must not produce an imbalance name (v3 gave 16 ticks)."""
    def test_impulse_no_imbalance(self):
        from App.AI.tools import claude_v3b_eval as B
        B._patch()
        c, samples, ph, rules, model = B.E.real_context('tg-R1-a')
        s = B.E.perturb(samples, ph, 'impulse', 1.5)
        decs = B.E.D.H.feed(B.build('A1.15BD', rules, c['state'], model), s, ph, True)
        self.assertEqual(sum('imbalance' in d['labels'] for d in decs), 0)


if __name__ == '__main__':
    unittest.main()
