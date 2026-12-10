"""--llm must only ADD explanation lines: decisions, log lines and summaries stay identical."""
import io
import json
import unittest
from contextlib import redirect_stdout

from App.AI.tools import fazd_v3_live as live


def dec(t, status='anomaly', labels=('overload',), ai=('ai:current',)):
    return {'t_us': t, 'wall': 'T%d' % t, 'duty': 60, 'status': status,
            'labels': list(labels), 'ai_labels': list(ai),
            'reasons': {k: 'neden' for k in labels}, 'suspect': [], 'quality': [],
            'ai': {'top': [{'feature': 'cur_med', 'z': 2.0, 'pct': 120.0, 'category': 'current',
                                   'text': 'akım: 90.0 → 120.0 mA'}],
                   'pct': 100.0, 'active': bool(ai),
                   'categories': ['current'] if ai else [], 'partial': False},
            'snapshot': {'cur_ma': 120.0, 'volt': 12.6, 'ntc': 30.0, 'bme': 24.0, 'hum': 40.0, 'vib': 1.1}}


class FakeExplainer:
    """Stands in for the Ollama worker: no threads, one ready answer per decision."""
    def __init__(self):
        self.seen, self.closed, self.ready = [], False, []

    def observe(self, decision):
        self.seen.append(json.loads(json.dumps(decision)))
        self.ready.append({'ok': True, 'event': 'start', 'latency_ms': 900.0,
                           'result': {'ozet': 'Akım arttı', 'olasi_neden': ['yük'],
                                      'oneri': ['kontrol'], 'guven': 'orta'}})

    def poll(self):
        items, self.ready = self.ready, []
        return items

    def close(self, wait=False):
        self.closed = True


def run(decisions, explainer=None):
    log = io.StringIO()
    display = live.Display(log)
    if explainer is not None:
        display.explainer = explainer
    out = io.StringIO()
    with redirect_stdout(out):
        for decision in decisions:
            display.show(decision)
        summary = display.summary()
    return out.getvalue(), log.getvalue(), summary


class LlmIntegrationTests(unittest.TestCase):
    def test_flagless_output_is_stable_and_explainer_off_by_default(self):
        decisions = [dec(1_000_000), dec(2_000_000), dec(3_000_000, status='normal', labels=(), ai=())]
        self.assertIsNone(live.Display.llm_model)          # --llm not given -> no explainer at all
        self.assertEqual(run(decisions), run(decisions))

    def test_llm_adds_only_explanation_lines(self):
        decisions = [dec(1_000_000), dec(2_000_000)]
        plain_out, plain_log, plain_summary = run(decisions)
        llm_out, llm_log, llm_summary = run(decisions, FakeExplainer())
        self.assertEqual(plain_log, llm_log)
        self.assertEqual(plain_summary, llm_summary)
        extra = [line for line in llm_out.splitlines() if line not in plain_out.splitlines()]
        self.assertEqual(len(extra), len(decisions))
        for line in extra:
            self.assertIn('LLM (0.9 s): Akım arttı', line)

    def test_explainer_receives_all_decisions_unmutated(self):
        fake = FakeExplainer()
        decisions = [dec(1_000_000), dec(2_000_000, status='normal', labels=(), ai=())]
        before = json.loads(json.dumps(decisions))
        run(decisions, fake)
        self.assertEqual(decisions, before)
        self.assertEqual([d['status'] for d in fake.seen], ['anomaly', 'normal'])


if __name__ == '__main__':
    unittest.main()
