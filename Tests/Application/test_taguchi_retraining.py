import json
import subprocess
import tempfile
import unittest
from pathlib import Path
import joblib
import numpy as np
from App.AI.tools.taguchi_retraining import calibration_splits, split_day, fit_indices, acceptance
from App.AI.tools.taguchi_model import ScaledSVC


class TaguchiRetrainingTest(unittest.TestCase):
    def test_day_excludes_baseline_and_targets_together(self):
        rows = [dict(session='BASE27', day='2026-11-27'), dict(session='fault27', day='2026-11-27'),
                dict(session='fault26', day='2026-11-26')]
        train, test = split_day(rows, '2026-11-27')
        self.assertEqual(train, {'fault26'})
        self.assertEqual(test, {'BASE27', 'fault27'})

    def test_internal_calibration_has_no_shared_session(self):
        groups = np.repeat(np.arange(12), 10)
        y = np.tile([0, 1], 60)
        for a, b in calibration_splits(y, groups):
            self.assertFalse(set(groups[a]) & set(groups[b]))
            self.assertEqual(set(y[a]), {0, 1})
            self.assertEqual(set(y[b]), {0, 1})

    def test_missing_class_does_not_fall_back_to_window_split(self):
        with self.assertRaises(ValueError):
            calibration_splits(np.zeros(60), np.repeat(np.arange(6), 10))

    def test_sampling_excludes_ambiguous_labels_and_test_session(self):
        rows = [dict(session='train', y=[i % 2, 0]) for i in range(100)]
        rows += [dict(session='train', y=[-1, 0]), dict(session='test', y=[1, 0])]
        idx = fit_indices(rows, {'train'}, 0)
        self.assertEqual(len(idx), 20)
        self.assertTrue(all(i < 100 for i in idx))

    def test_acceptance_requires_gain_and_no_lost_baseline_targets(self):
        baseline = dict(target_hits=23, missed_targets=[['a','imbalance']], false_class=2, healthy_alarm=1)
        good = dict(target_hits=25, missed_targets=[], false_class=2, healthy_alarm=1)
        self.assertTrue(acceptance(good, baseline)['passed'])
        self.assertFalse(acceptance(dict(good, target_hits=24), baseline)['passed'])
        self.assertFalse(acceptance(dict(good, false_class=3), baseline)['passed'])
        self.assertFalse(acceptance(dict(good, healthy_alarm=2), baseline)['passed'])
        self.assertFalse(acceptance(dict(good, missed_targets=[['b','overload']]), baseline)['passed'])

    def test_estimator_can_load_in_another_python_process(self):
        x = np.array([[0.,0.],[1.,0.],[2.,0.],[3.,0.]])
        model = ScaledSVC().fit(x, [0,0,1,1], sample_weight=np.ones(4))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'model.joblib'
            joblib.dump(model, path)
            code = 'import joblib,json; print(json.dumps(joblib.load(__import__("sys").argv[1]).predict([[0,0],[3,0]]).tolist()))'
            output = subprocess.check_output([str(Path('Backend/.venv/bin/python').absolute()), '-c', code, str(path)], text=True)
            self.assertEqual(json.loads(output), [0,1])
        self.assertEqual(model.imputer_.statistics_[0], 1.5)
