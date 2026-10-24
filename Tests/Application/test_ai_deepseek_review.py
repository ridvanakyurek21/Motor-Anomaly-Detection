import json
import unittest
from App.AI.tools.deepseek_review_study import validate_review, cascade, OUT, digest


class DeepSeekReviewTests(unittest.TestCase):
    def test_valid_review(self):
        value = dict(decision='uncertain', evidence=['rms difference'], alternative_explanations=['mounting'], next_check='collect reference')
        self.assertEqual(validate_review(value), value)

    def test_schema_fails_closed(self):
        for value in (None, {}, {'decision': 'healthy'}, {'decision': 'reference_match', 'evidence': [], 'alternative_explanations': [], 'next_check': ''}):
            with self.assertRaises(ValueError): validate_review(value)

    def test_conservative_preserves_uncertain(self):
        self.assertEqual(cascade(1, 'uncertain', 'conservative'), 1)
        self.assertEqual(cascade(1, 'reference_match', 'conservative'), 0)
        self.assertEqual(cascade(1, 'anomaly_supported', 'conservative'), 1)

    def test_strict_defers_uncertain_without_claiming_healthy(self):
        self.assertEqual(cascade(1, 'uncertain', 'strict'), 0)
        self.assertEqual(cascade(1, 'anomaly_supported', 'strict'), 1)
        for d in ('anomaly_supported', 'reference_match', 'uncertain'):
            for policy in ('strict', 'conservative'): self.assertEqual(cascade(0, d, policy), 0)

    def test_frozen_packets_blinded_and_disjoint(self):
        if not (OUT / 'cases.json').exists(): self.skipTest('Study not prepared')
        cases = json.loads((OUT / 'cases.json').read_text()); truth = json.loads((OUT / 'truth.json').read_text())
        protocol = json.loads((OUT / 'protocol.json').read_text())
        self.assertEqual(digest(cases), protocol['cases_sha256'])
        self.assertEqual(digest(truth), protocol['truth_sha256'])
        self.assertEqual(len(cases), 41)
        serialized = json.dumps(cases)
        for t in truth:
            if not t['synthetic']:
                self.assertNotIn(t['record_id'], serialized)
                self.assertNotIn(t['record_id'], t['reference_ids'])
        self.assertNotIn('"label"', serialized)
        self.assertNotIn('"prediction"', serialized)
        for audit in protocol['audit']:
            self.assertFalse(set(audit['train_ids']) & set(audit['held_ids']))
            for t in truth:
                if not t['synthetic'] and t['fold'] == audit['fold']:
                    self.assertFalse(set(t['reference_ids']) & set(audit['held_ids']))


if __name__ == '__main__': unittest.main()
