"""Tests for the optional local LLM explainer (no Ollama needed, fake client)."""
import copy
import json
import time
import unittest

from App.AI.llm.explainer import Explainer, validate, numbers


def decision(**over):
    base = {
        't_us': 1_000_000, 'duty': 60, 'status': 'anomaly',
        'labels': ['overload'], 'ai_labels': ['ai:current'],
        'reasons': {'overload': 'akım ×1.4'},
        'snapshot': {'cur_ma': 120.0, 'volt': 12.68, 'ntc': 31.5, 'bme': 24.0, 'hum': 40.0, 'vib': 1.1},
        'quality': [], 'ai': {'top': [['cur_med', 2.4, 'akım']]},
    }
    base.update(over)
    return base


class Fake:
    """Returns a canned answer; counts calls; can fail the first N times."""
    def __init__(self, answer=None, fail_json=0, offline=False, delay=0.0):
        self.calls = 0
        self.fail_json = fail_json
        self.offline = offline
        self.delay = delay
        self.answer = answer or {'ozet': 'Akım yükseldi', 'olasi_neden': ['Yük arttı'],
                                 'oneri': ['Mili elle çevir'], 'guven': 'orta'}

    def generate(self, payload, prompt=None):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.offline:
            raise ConnectionError('connection refused')
        if self.fail_json:
            self.fail_json -= 1
            return {'message': {'content': 'bu JSON değil'}}
        return {'message': {'content': json.dumps(self.answer, ensure_ascii=False)}}


def wait_items(explainer, timeout=2.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        items = explainer.poll()
        if items:
            return items
        time.sleep(0.01)
    return []


class ValidateTests(unittest.TestCase):
    def test_numbers_from_nested_payload_and_strings(self):
        payload = {'a': 1.5, 'b': {'c': '12 V'}, 'd': [2]}
        self.assertEqual(sorted(numbers(payload)), [1.5, 2.0, 12.0])

    def test_accepts_only_numbers_present_in_payload(self):
        ok = {'ozet': 'Akım 120 mA', 'olasi_neden': [], 'oneri': [], 'guven': 'dusuk'}
        self.assertEqual(validate(ok, {'cur_ma': 120.0}), ok)
        with self.assertRaises(ValueError):
            validate(ok, {'cur_ma': 80.0})

    def test_rejects_bad_schema(self):
        with self.assertRaises(ValueError):
            validate({'ozet': 'x'}, {'cur_ma': 1})
        with self.assertRaises(ValueError):
            validate({'ozet': 'x', 'olasi_neden': [], 'oneri': [], 'guven': 'cok'}, {'cur_ma': 1})
        with self.assertRaises(ValueError):
            validate({'ozet': '', 'olasi_neden': [], 'oneri': [], 'guven': 'orta'}, {'cur_ma': 1})


class ExplainerTests(unittest.TestCase):
    def test_observe_is_non_blocking_and_does_not_mutate(self):
        fake = Fake(delay=0.3)
        e = Explainer(client=fake)
        dec = decision()
        snapshot = copy.deepcopy(dec)
        started = time.perf_counter()
        e.observe(dec)
        self.assertLess(time.perf_counter() - started, 0.05)
        self.assertEqual(dec, snapshot)
        items = wait_items(e)
        self.assertTrue(items and items[0]['ok'])
        self.assertEqual(items[0]['result']['ozet'], 'Akım yükseldi')
        self.assertGreaterEqual(items[0]['latency_ms'], 200)
        e.close(wait=True)

    def test_retry_once_then_success(self):
        fake = Fake(fail_json=1)
        e = Explainer(client=fake)
        e.observe(decision())
        items = wait_items(e)
        self.assertTrue(items[0]['ok'])
        self.assertEqual(fake.calls, 2)
        e.close(wait=True)

    def test_offline_reports_once_and_disables(self):
        fake = Fake(offline=True)
        e = Explainer(client=fake)
        e.observe(decision())
        items = wait_items(e)
        self.assertFalse(items[0]['ok'])
        self.assertIn('LLM kapalı', items[0]['error'])
        e.observe(decision(t_us=2_000_000))
        self.assertEqual(wait_items(e, timeout=0.2), [])
        self.assertTrue(e.disabled)
        e.close(wait=True)

    def test_cache_avoids_second_call(self):
        fake = Fake()
        e = Explainer(client=fake)
        dec = decision()
        e.submit(dec, 'start')
        self.assertTrue(wait_items(e)[0]['ok'])
        e.submit(dec, 'start')
        cached = wait_items(e)
        self.assertTrue(cached[0]['ok'])
        self.assertEqual(fake.calls, 1)
        self.assertEqual(e.stats['cached'], 1)
        e.close(wait=True)

    def test_end_event_carries_window_summary(self):
        fake = Fake()
        e = Explainer(client=fake)
        e.observe(decision(t_us=1_000_000))
        wait_items(e)
        e.observe(decision(t_us=3_000_000, status='normal', labels=[], ai_labels=[]))
        e.close(wait=True)
        items = e.poll()
        self.assertTrue(any(i.get('event') == 'end' for i in items))


if __name__ == '__main__':
    unittest.main()
