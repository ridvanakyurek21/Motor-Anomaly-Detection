"""Checks that prevent load-label leakage and misleading separation statistics."""
import unittest
from App.AI.tools.imbalance_diag import segment, separation, describe


class DiagnosisTests(unittest.TestCase):
    def test_tail_needs_documented_release(self):
        metric = dict(start_us=0, end_us=120e6, load_window_s=[5, 117], tail_unloaded_evidence='Son 60 s için doğrulanmış yük bırakışı yok')
        self.assertEqual(segment({'load_level':'light'},metric,65e6,75e6),'loaded')
        self.assertEqual(segment({'load_level':'light'},metric,110e6,120e6),'mixed_or_unknown')
        metric.update(load_window_s=[5,25],tail_unloaded_evidence='RUN_LOG/notlar: yük bitişi 25 s')
        self.assertEqual(segment({'load_level':'light'},metric,60e6,70e6),'released_tail')
        self.assertEqual(segment({'load_level':'light'},metric,20e6,30e6),'mixed_or_unknown')

    def test_auc_direction_and_ties(self):
        self.assertEqual(separation([1,1],[1,1])['auc_larger'],.5)
        self.assertEqual(separation([3,4],[1,2])['cliffs_delta'],1)
        self.assertEqual(separation([1,2],[3,4])['auc_larger'],0)
        self.assertIsNone(separation([None],[1]))
        self.assertEqual(describe([None])['n'],0)

if __name__ == '__main__':
    unittest.main()
