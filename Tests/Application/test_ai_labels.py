import csv
import hashlib
import json
import random
import sqlite3
import tempfile
import unittest
from pathlib import Path

from App.AI.labels import (CLASSES, CLASS_ORDER, SessionPolicy, assign_labels,
                           load_registry, plan_splits, resolve_sessions,
                           session_quality, validate_sessions)
from App.AI.tools.build_faz_c_dataset import build_dataset

DEVICE = 'dev'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def session(session_id='healthy-01', class_code='healthy', boot=1, start_us=0,
            end_us=600_000_000, pwm_steps=(40, 60, 80), **extra):
    item = dict(session_id=session_id, **{'class': class_code}, boot=boot,
                start_us=start_us, end_us=end_us, pwm_steps=list(pwm_steps),
                setup={}, operator='test', notes='')
    item.update(extra)
    return item


def registry(sessions, device=DEVICE):
    return dict(schema='faz-c-session-registry-v1', device=device, motor='JGB37-520',
                sessions=sessions)


def write_registry(path, sessions, device=DEVICE):
    path.write_text(json.dumps(registry(sessions, device)))
    return path


def load_sessions(tmp, sessions):
    path = Path(tmp) / 'sessions.json'
    write_registry(path, sessions)
    return load_registry(path)['sessions']


def feature_row(index, start_us, end_us, rpm=100.0):
    return dict(schema='faz-b-features-v1', index=index, device=DEVICE, boot=1, run=1,
                start_us=start_us, end_us=end_us, grid_hz=100.0, samples=1000,
                native_rate_hz=96.9, max_gap_us=12000,
                channel_samples={'2': 90, '3': 45, '4': 9, '5': 180},
                missing_channels=[],
                flags=dict(standstill=False, reversed=False, low_signal=False,
                           speed_gate_ok=True),
                null_reasons={}, features={'speed_rpm_mean': rpm, 'vib_rms_x': 1.2},
                health='unknown', physical_calibration_verified=False,
                training_reference_eligible=False)


class RegistryTests(unittest.TestCase):
    def test_catalog_is_complete(self):
        self.assertEqual(CLASS_ORDER[0], 'healthy')
        self.assertIn('encoder', CLASSES)
        for code, spec in CLASSES.items():
            self.assertTrue(spec['name'] and spec['description'], msg=code)
            self.assertGreaterEqual(spec['expected_sessions'], 1, msg=code)

    def test_loads_time_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sessions = load_sessions(tmp, [session()])
        self.assertEqual(sessions[0]['interval_source'], 'time')
        self.assertEqual(sessions[0]['class_code'], 'healthy')
        self.assertEqual(sessions[0]['device'], DEVICE)
        self.assertEqual(sessions[0]['pwm_steps'], [40, 60, 80])

    def test_rejects_unknown_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                load_sessions(tmp, [session(class_code='worn_bearing')])

    def test_rejects_duplicate_identifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                load_sessions(tmp, [session(), session()])

    def test_rejects_bad_pwm_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                load_sessions(tmp, [session(pwm_steps=[40, 55])])
            with self.assertRaises(ValueError):
                load_sessions(tmp, [session(pwm_steps=[])])

    def test_rejects_mixed_interval_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = session()
            item['first_record'] = 1
            with self.assertRaises(ValueError):
                load_sessions(tmp, [item])

    def test_rejects_overlapping_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                load_sessions(tmp, [session('healthy-01', start_us=0, end_us=600_000_000),
                                    session('healthy-02', start_us=500_000_000,
                                            end_us=900_000_000)])

    def test_rejects_short_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            sessions = load_sessions(tmp, [session(end_us=10_000_000)])
        with self.assertRaises(ValueError):
            validate_sessions(sessions, SessionPolicy(min_duration_s=60))

    def test_resolves_record_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = session()
            del item['start_us'], item['end_us']
            item.update(first_record=10, last_record=100)
            sessions = load_sessions(tmp, [item])
        calls = []

        def lookup(device, boot, first, last):
            calls.append((device, boot, first, last))
            return 1_000_000, 121_000_000

        resolved = resolve_sessions(sessions, lookup)
        self.assertEqual(calls, [(DEVICE, 1, 10, 100)])
        self.assertEqual(resolved[0]['start_us'], 1_000_000)
        self.assertEqual(resolved[0]['end_us'], 121_000_000)


class LabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sessions = load_sessions(self.tmp.name,
                                      [session('healthy-01', start_us=0, end_us=10_000_000)])

    def test_containment_and_status(self):
        rows = [feature_row(0, 0, 10_000_000), feature_row(1, 2_000_000, 12_000_000),
                feature_row(2, 20_000_000, 30_000_000)]
        labels = assign_labels(rows, self.sessions, {'healthy-01': 'test'})
        self.assertEqual([label['label_status'] for label in labels],
                         ['labeled', 'boundary_partial', 'unlabeled'])
        self.assertEqual(labels[0]['session_id'], 'healthy-01')
        self.assertEqual(labels[0]['split'], 'test')
        self.assertIsNone(labels[1]['session_id'])
        self.assertIsNone(labels[2]['session_id'])

    def test_other_boot_is_unlabelled(self):
        row = feature_row(0, 0, 10_000_000)
        row['boot'] = 2
        labels = assign_labels([row], self.sessions)
        self.assertEqual(labels[0]['label_status'], 'unlabeled')


class SplitTests(unittest.TestCase):
    def test_three_sessions_per_class(self):
        sessions = [dict(session_id=code + '-' + str(index), class_code=code, device=DEVICE,
                         boot=1, start_us=index * 10**9, end_us=index * 10**9 + 10**8,
                         pwm_steps=[40], setup={}, operator='t', created_utc=None, notes='',
                         first_record=None, last_record=None, interval_source='time')
                    for code in ('healthy', 'imbalance') for index in range(3)]
        assignment, warnings = plan_splits(sessions)
        self.assertEqual(len(assignment), 6)
        for code in ('healthy', 'imbalance'):
            roles = sorted(assignment[session['session_id']] for session in sessions
                           if session['class_code'] == code)
            self.assertEqual(roles, ['development', 'test', 'train'])
        self.assertEqual(warnings, [])

    def test_split_is_deterministic_under_input_order(self):
        sessions = [dict(session_id='s' + str(index), class_code='healthy', device=DEVICE,
                         boot=1, start_us=index * 10**9, end_us=index * 10**9 + 10**8,
                         pwm_steps=[40], setup={}, operator='t', created_utc=None, notes='',
                         first_record=None, last_record=None, interval_source='time')
                    for index in range(5)]
        first, _ = plan_splits(sessions)
        shuffled = list(sessions)
        random.Random(7).shuffle(shuffled)
        second, _ = plan_splits(shuffled)
        self.assertEqual(first, second)

    def test_two_and_one_session_classes(self):
        two = [dict(session_id='t' + str(index), class_code='imbalance', device=DEVICE,
                    boot=1, start_us=index * 10**9, end_us=index * 10**9 + 10**8,
                    pwm_steps=[40], setup={}, operator='t', created_utc=None, notes='',
                    first_record=None, last_record=None, interval_source='time')
               for index in range(2)]
        assignment, _ = plan_splits(two)
        self.assertEqual(sorted(assignment.values()), ['test', 'train'])
        one = [dict(two[0], session_id='encoder-01', class_code='encoder')]
        assignment, warnings = plan_splits(one)
        self.assertEqual(assignment, {'encoder-01': 'train'})
        codes = {warning['code'] for warning in warnings}
        self.assertIn('no_test_session', codes)
        self.assertNotIn('insufficient_sessions', codes)  # encoder targets one session

    def test_six_sessions_give_majority_to_train(self):
        sessions = [dict(session_id='h' + str(index), class_code='healthy', device=DEVICE,
                         boot=1, start_us=index * 10**9, end_us=index * 10**9 + 10**8,
                         pwm_steps=[40], setup={}, operator='t', created_utc=None, notes='',
                         first_record=None, last_record=None, interval_source='time')
                    for index in range(6)]
        assignment, _ = plan_splits(sessions)
        self.assertEqual(sorted(assignment.values()),
                         ['development', 'test', 'train', 'train', 'train', 'train'])


class QualityTests(unittest.TestCase):
    def test_usable_session(self):
        session_row = dict(session_id='healthy-01', class_code='healthy', boot=1,
                           start_us=0, end_us=100_000_000, pwm_steps=[40])
        rows = [feature_row(index, index * 10**6, index * 10**6 + 10_000_000)
                for index in range(10)]
        quality = session_quality(session_row, rows)
        self.assertEqual(quality['verdict'], 'usable')
        self.assertEqual(quality['windows'], 10)

    def test_review_marks_reasons(self):
        session_row = dict(session_id='bad-01', class_code='healthy', boot=1,
                           start_us=0, end_us=10_000_000, pwm_steps=[40])
        row = feature_row(0, 0, 10_000_000)
        row['native_rate_hz'] = 300.0
        row['features'] = {'speed_rpm_mean': None, 'vib_rms_x': None}
        quality = session_quality(session_row, [row])
        self.assertEqual(quality['verdict'], 'review')
        self.assertIn('too_few_windows', quality['reasons'])
        self.assertIn('high_null_fraction', quality['reasons'])
        self.assertIn('native_rate_out_of_bounds', quality['reasons'])

    def test_policy_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            SessionPolicy(min_windows=-1)
        with self.assertRaises(ValueError):
            SessionPolicy(max_null_fraction=1.5)
        with self.assertRaises(ValueError):
            SessionPolicy(min_rate_hz=200, max_rate_hz=10)


def make_environment(root, rows):
    database = root / 'history.sqlite'
    connection = sqlite3.connect(database)
    connection.execute('CREATE TABLE streams(device TEXT NOT NULL,boot INTEGER NOT NULL,'
                       'committed INTEGER NOT NULL,PRIMARY KEY(device,boot))')
    connection.execute('CREATE TABLE samples(device TEXT NOT NULL,boot INTEGER NOT NULL,'
                       'record INTEGER NOT NULL,sensor INTEGER NOT NULL,timestamp_us INTEGER NOT NULL,'
                       'PRIMARY KEY(device,boot,record))')
    connection.execute("INSERT INTO streams VALUES(?,1,2000)", (DEVICE,))
    for number in range(2000):
        connection.execute("INSERT INTO samples VALUES(?,1,?,1,?)",
                           (DEVICE, number + 1, number * 10000))
    connection.commit()
    connection.close()
    features_dir = root / 'features'
    features_dir.mkdir()
    features_path = features_dir / 'features.jsonl'
    with features_path.open('w') as stream:
        for row in rows:
            stream.write(json.dumps(row) + '\n')
    summary = dict(schema='faz-b-features-v1', totals=dict(windows=len(rows)),
                   files=dict(jsonl=dict(sha256=digest(features_path))),
                   database=dict(sha256=digest(database)))
    (features_dir / 'summary.json').write_text(json.dumps(summary))
    return database, features_dir


class DatasetBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rows = [feature_row(index, index * 2_000_000, index * 2_000_000 + 10_000_000)
                     for index in range(3)]
        self.database, self.features = make_environment(self.root, self.rows)
        self.registry_path = self.root / 'sessions.json'
        write_registry(self.registry_path, [session('healthy-01', start_us=0,
                                                    end_us=19_000_000)])
        self.policy = SessionPolicy(min_windows=1, min_duration_s=1.0)

    def build(self, **overrides):
        arguments = dict(registry_path=self.registry_path, database_path=self.database,
                         features_dir=self.features, output_dir=self.root / 'out',
                         policy=self.policy)
        arguments.update(overrides)
        return build_dataset(**arguments)

    def test_writes_labelled_dataset(self):
        report = self.build()
        self.assertEqual(report['counts']['windows'], 3)
        self.assertEqual(report['counts']['labeled'], 3)
        self.assertEqual(report['labels']['by_class'], {'healthy': 3})
        self.assertTrue(report['integrity']['every_session_has_windows'])
        output = self.root / 'out'
        self.assertEqual(len((output / 'dataset.jsonl').read_text().splitlines()), 3)
        with (output / 'dataset.csv').open() as stream:
            self.assertEqual(len(list(csv.reader(stream))), 4)
        record = json.loads((output / 'dataset.jsonl').read_text().splitlines()[0])
        self.assertEqual(record['session_class'], 'healthy')
        self.assertEqual(record['label_status'], 'labeled')

    def test_check_only_writes_nothing(self):
        self.build(write=False)
        self.assertFalse((self.root / 'out').exists())

    def test_stale_feature_file_is_rejected(self):
        with (self.features / 'features.jsonl').open('a') as stream:
            stream.write(json.dumps(self.rows[0]) + '\n')
        with self.assertRaises(ValueError):
            self.build()

    def test_database_change_is_rejected(self):
        connection = sqlite3.connect(self.database)
        connection.execute("INSERT INTO samples VALUES(?,1,2001,1,20000000)", (DEVICE,))
        connection.commit()
        connection.close()
        with self.assertRaises(ValueError):
            self.build()

    def test_session_without_windows_is_rejected(self):
        write_registry(self.registry_path, [session('late-01', start_us=18_000_000,
                                                    end_us=19_000_000)])
        with self.assertRaises(ValueError):
            self.build()

    def test_uncommitted_record_range_is_rejected(self):
        item = session('healthy-01')
        del item['start_us'], item['end_us']
        item.update(first_record=1, last_record=2500)
        write_registry(self.registry_path, [item])
        with self.assertRaises(ValueError):
            self.build()


if __name__ == '__main__':
    unittest.main()
