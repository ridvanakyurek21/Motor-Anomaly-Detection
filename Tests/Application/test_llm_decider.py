"""Tests for the LLM decision experiment (no Ollama needed)."""
import json
import tempfile
import unittest
from pathlib import Path

from App.AI.llm.decider import CLASSES, Decider, summarise, validate


def row(session_id='s1', duty=60, n=30, cur=1.0, amp1x=1.0, volt=12.6, ntc_start=30.0, ntc_end=30.0):
    windows = []
    for i in range(n):
        windows.append({
            't_s': 20.0 + i, 'duty': duty, 'cur': cur, 'ripple': 1.0, 'amp1x_cur': amp1x,
            'amp1x_vib': 1.0, 'tone': None, 'vib_rms': 1.0,
            'thermal_rise': None, 'thermal_slope': 0.1,
            'volt': volt, 'ntc': ntc_start + (ntc_end - ntc_start) * (i / max(n - 1, 1)),
            'bme': 24.0, 'order1x_p': 0.3, 'vib1x_p': 0.3, 'fired': [], 'hybrid': [],
        })
    return {'session_id': session_id, 'duration_s': 200.0, 'windows': windows,
            'faults': [], 'hybrid_labels': [], 'class': 'healthy'}


def answer(labels=('saglikli',), guven=0.8, gerekce='ok'):
    return {'message': {'content': json.dumps({'etiketler': list(labels), 'guven': guven,
                                               'gerekce': gerekce})}}


class SummaryTests(unittest.TestCase):
    def test_startup_windows_are_ignored(self):
        data = row(n=40)
        for w in data['windows'][:15]:
            w['t_s'] = 1.0                       # ilk 20 s: ısınma/oturma
            w['cur'] = 9.0
        summary = summarise(data)
        self.assertEqual(summary['gorevler'][0]['cur']['med'], 1.0)
        self.assertEqual(summary['gorevler'][0]['cur_1.2_ustu_oran'], 0.0)

    def test_temperature_delta_in_celsius(self):
        summary = summarise(row(ntc_start=30.0, ntc_end=42.0))
        self.assertEqual(summary['gorevler'][0]['dT_C']['max'], 12.0)

    def test_missing_features_are_not_fabricated(self):
        data = row()
        for w in data['windows']:
            w['order1x_p'] = None
            w['tone'] = None
        summary = summarise(data)
        self.assertNotIn('order1x_p', summary['gorevler'][0])
        self.assertNotIn('tone', summary['gorevler'][0])


class ValidateTests(unittest.TestCase):
    def test_accepts_valid_answer(self):
        out = validate({'etiketler': ['asiri_yuk', 'dengesizlik'], 'guven': 0.7, 'gerekce': 'akım ve 1x'})
        self.assertEqual(out['etiketler'], ['asiri_yuk', 'dengesizlik'])

    def test_rejects_unknown_label(self):
        with self.assertRaises(ValueError):
            validate({'etiketler': ['bilinmeyen'], 'guven': 0.5, 'gerekce': 'x'})

    def test_rejects_bad_confidence(self):
        with self.assertRaises(ValueError):
            validate({'etiketler': ['saglikli'], 'guven': 1.5, 'gerekce': 'x'})

    def test_rejects_empty_labels(self):
        with self.assertRaises(ValueError):
            validate({'etiketler': [], 'guven': 0.5, 'gerekce': 'x'})


class DeciderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / 'calls.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def test_modes_change_the_task_but_not_the_schema(self):
        seen = []

        def transport(payload):
            seen.append(payload['_mode'])
            return answer()

        decider = Decider(transport=transport, log_path=self.log)
        summary = summarise(row())
        decider.decide(summary, 'only')
        decider.decide(summary, 'referee', ['overload'])
        decider.decide(summary, 'extra')
        self.assertIn('ozelliklerden ariza', seen[0])
        self.assertIn('overload', seen[1])
        self.assertIn('SESSIZ', seen[2])

    def test_retry_once_then_success(self):
        calls = {'n': 0}

        def transport(payload):
            calls['n'] += 1
            if calls['n'] == 1:
                return {'message': {'content': 'JSON değil'}}
            return answer(['dengesizlik'], 0.9)

        decider = Decider(transport=transport, log_path=self.log)
        record = decider.decide(summarise(row()), 'only')
        self.assertEqual(record['answer']['etiketler'], ['dengesizlik'])
        self.assertEqual(calls['n'], 2)

    def test_failure_is_recorded_not_raised(self):
        def transport(payload):
            return {'message': {'content': 'bozuk'}}

        decider = Decider(transport=transport, log_path=self.log)
        record = decider.decide(summarise(row()), 'only')
        self.assertIsNone(record['answer'])
        self.assertTrue(record['error'])
        lines = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(lines[0]['error'] is not None, True)

    def test_every_call_is_logged(self):
        decider = Decider(transport=lambda payload: answer(), log_path=self.log)
        decider.decide(summarise(row()), 'only')
        decider.decide(summarise(row()), 'referee', ['overload'])
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[1])['hybrid_labels'], ['overload'])

    def test_no_ground_truth_is_sent(self):
        captured = {}

        def transport(payload):
            captured.update(payload)
            return answer()

        data = row()
        data['faults'] = ['imbalance']
        data['session_id'] = 'imbalance-04'
        Decider(transport=transport, log_path=self.log).decide(summarise(data), 'only')
        blob = json.dumps(captured, ensure_ascii=False)
        self.assertNotIn('imbalance', blob)
        self.assertNotIn('fault', blob.lower())


if __name__ == '__main__':
    unittest.main()
