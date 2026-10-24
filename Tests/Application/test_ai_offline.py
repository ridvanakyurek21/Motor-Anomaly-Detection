import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from sklearn.neighbors import KNeighborsClassifier
from App.AI.offline_knn import fit, score, save, load, vector
from App.AI.tools.finish_offline_candidate import calibrate, CANDIDATES


def rows():
    rng = np.random.default_rng(342)
    return [dict(record_id=f'r{i}', label=i % 2, group=i // 6,
                 load=(19, 64, 128)[i % 3], low=rng.normal(size=(8, 18)).tolist(),
                 source_sha256='a' * 64) for i in range(18)]


class OfflineTests(unittest.TestCase):
    def test_portable_all_candidates_match_sklearn(self):
        data = rows(); train = data[:12]; held = data[12:]
        for c in CANDIDATES:
            m = fit(train, c, .5)
            ref = KNeighborsClassifier(n_neighbors=c['k'], weights='distance', metric=c['metric'], algorithm='brute')
            ref.fit(m['X'], m['y'])
            X = (np.array([vector(r) for r in held]) - m['center']) / m['scale']
            np.testing.assert_allclose(score(m, held), ref.predict_proba(X)[:, 1], rtol=1e-10, atol=1e-10)

    def test_roundtrip_and_corruption(self):
        data = rows(); m = fit(data[:12], CANDIDATES[1], .5)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'model.json'; save(m, p)
            np.testing.assert_array_equal(score(m, data[12:]), score(load(p), data[12:]))
            envelope = json.loads(p.read_text()); envelope['model']['threshold'] = .7
            p.write_text(json.dumps(envelope))
            with self.assertRaises(ValueError): load(p)

    def test_no_target_label_or_batch_dependency(self):
        data = rows(); m = fit(data[:12], CANDIDATES[1], .5)
        original = score(m, data[12:]); changed = copy.deepcopy(data[12:])
        for r in changed: r['label'] = 1 - r['label']
        np.testing.assert_array_equal(original, score(m, changed))
        np.testing.assert_array_equal(original[:1], score(m, changed[:1]))

    def test_duplicate_zero_distance_and_tie(self):
        data = rows(); data[1]['low'] = copy.deepcopy(data[0]['low']); data[1]['load'] = data[0]['load']
        m = fit(data, CANDIDATES[1], .5)
        self.assertEqual(score(m, [data[0]])[0], .5)

    def test_bad_input_rejected(self):
        data = rows(); m = fit(data, CANDIDATES[1], .5)
        for patch in ({'load': 96}, {'low': []}, {'low': [[0] * 17]}, {'low': [[float('nan')] * 18]}):
            with self.assertRaises(ValueError): score(m, [dict(data[0], **patch)])
        for field, value in [('scale', [0] * 13), ('deployment_approved', True), ('threshold', float('nan'))]:
            bad = dict(m, **{field: value})
            with self.assertRaises(ValueError): score(bad, data[:1])

    def test_nested_calibration_excludes_outer(self):
        data = rows(); train = [r for r in data if r['group'] != 2]
        _, _, pred = calibrate(train, CANDIDATES[1])
        self.assertEqual({r['record_id'] for r in pred}, {r['record_id'] for r in train})
        self.assertFalse({r['record_id'] for r in pred} & {r['record_id'] for r in data if r['group'] == 2})

    def test_reserved_test_not_consumed(self):
        from App.AI.offline import predict_record
        m = fit(rows(), CANDIDATES[1], .5)
        with self.assertRaises(ValueError): predict_record(m, 'reserved-test-96mA')


if __name__ == '__main__':
    unittest.main()
