import unittest
from App.AI.tools.decision_review import dev_only, recount
from App.AI.tools.offline_model_research import conformal_p


class ReviewTest(unittest.TestCase):
    def test_protected_day_excluded(self):
        rows = [{'day': '2026-11-26'}, {'day': '2026-11-27'}]
        self.assertEqual(dev_only(rows), rows[:1])
        self.assertEqual(len(rows), 2)

    def test_multilabel_denominator_and_false_name(self):
        sessions = [dict(session='fault', target=True, source='taguchi-l9', day='2026-11-26',
                         truth=['overload', 'imbalance'], healthy=False),
                    dict(session='healthy', target=True, source='faz-c-v1', day='2026-11-14', truth=[], healthy=True)]
        result = recount({'test': {'fault': ['overload'], 'healthy': ['imbalance']}}, sessions)['test']['all']
        self.assertEqual((result['target_hits'], result['targets'], result['false_class'], result['healthy_alarm']), (1, 2, 1, 1))

    def test_conformal_resolution_is_records(self):
        self.assertEqual(conformal_p(10, [0]*3), .25)
        self.assertEqual(conformal_p(10, [0]*9), .1)
        self.assertEqual(conformal_p(10, [0]*29), 1/30)
