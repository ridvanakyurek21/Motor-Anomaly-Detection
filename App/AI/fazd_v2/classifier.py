"""Supervised fault-type classifier (kNN over standardized features).

Trained *session-grouped* (a held-out session never leaks into training), which
is the evaluation discipline used by real PdM projects (asset-based split).
Because class labels make the context explicit, this head may use absolute
current — imbalance is caught here, not by the one-class scorer.
"""
from . import config, stats


class FaultClassifier:
    def __init__(self, classes, features, means, scales, train_vectors, k):
        self.classes = classes
        self.features = features
        self.means = means          # list aligned with features
        self.scales = scales        # list aligned with features
        self.train_vectors = train_vectors  # list of (label, standardized_vector)
        self.k = k

    def _vector(self, feature_dict, pwm):
        out = []
        for i, f in enumerate(self.features):
            v = feature_dict.get(f)
            c = self.means[i]
            s = self.scales[i]
            out.append((v - c) / s if (v is not None and c is not None and s) else 0.0)
        out.append((pwm or 0.0) / 100.0)  # regime context
        return out

    def predict(self, feature_dict, pwm):
        vec = self._vector(feature_dict, pwm)
        if not self.train_vectors:
            return None, 0.0
        ranked = sorted(self.train_vectors,
                        key=lambda item: stats.euclidean(item[1], vec))
        k = min(self.k, len(ranked))
        votes = {}
        for label, _ in ranked[:k]:
            votes[label] = votes.get(label, 0) + 1
        best = max(votes, key=lambda c: votes[c])
        confidence = votes[best] / k
        return best, confidence

    @classmethod
    def fit(cls, rows, features, classes, k=None):
        k = k or config.CLASSIFIER_K
        classes = list(classes)
        means = []
        scales = []
        for f in features:
            vals = [r['features'][f] for r in rows if r['features'].get(f) is not None]
            m = stats.median(vals)
            s = stats.pstdev(vals) or 1.0
            means.append(m)
            scales.append(max(s, 0.1 * abs(m) if m else 1.0, 1e-6))
        train_vectors = []
        for r in rows:
            if r['pwm_percent'] is None:
                continue
            label = r['session_class']
            if label not in classes:
                label = 'healthy'
            vec = []
            for i, f in enumerate(features):
                v = r['features'].get(f)
                vec.append((v - means[i]) / scales[i] if v is not None else 0.0)
            vec.append((r['pwm_percent'] or 0.0) / 100.0)
            train_vectors.append((label, vec))
        return cls(classes, features, means, scales, train_vectors, k)

    def to_dict(self):
        return {
            'classes': self.classes,
            'features': self.features,
            'means': self.means,
            'scales': self.scales,
            'train_vectors': [[label, vec] for label, vec in self.train_vectors],
            'k': self.k,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(d['classes'], d['features'], d['means'], d['scales'],
                   [tuple(item) for item in d['train_vectors']], d['k'])
