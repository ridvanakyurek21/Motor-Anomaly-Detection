"""One-class anomaly scorer over context-invariant signal features."""
from . import stats


class AnomalyScorer:
    """Per-PWM robust-z scorer.

    stats_per_pwm: {int(pwm): {feature_name: (median, scale)}}
    features:      feature names that participate in the score.
    """

    def __init__(self, stats_per_pwm, features):
        self.stats_per_pwm = stats_per_pwm
        self.features = features

    def _stat(self, pwm):
        return self.stats_per_pwm.get(int(pwm))

    def score(self, feature_dict, pwm):
        """Maximum robust |z| over the signal features; None if no data."""
        stat = self._stat(pwm)
        if not stat:
            return None
        zs = []
        for f in self.features:
            if f not in stat:
                continue
            v = feature_dict.get(f)
            if v is None:
                continue
            center, scale = stat[f]
            if not scale:
                continue
            zs.append(abs(v - center) / scale)
        return max(zs) if zs else None

    def vibration_score(self, feature_dict, pwm):
        """Robust-z ceiling restricted to vibration features (rule input)."""
        stat = self._stat(pwm)
        if not stat:
            return 0.0
        zs = [
            abs(feature_dict[f] - stat[f][0]) / stat[f][1]
            for f in self.features
            if f.startswith('vib_') and f in stat
            and feature_dict.get(f) is not None and stat[f][1]
        ]
        return max(zs) if zs else 0.0

    def top_features(self, feature_dict, pwm, k=5):
        """Explanatory top contributors (feature, value, expected, z)."""
        stat = self._stat(pwm)
        if not stat:
            return []
        rows = []
        for f in self.features:
            if f not in stat:
                continue
            v = feature_dict.get(f)
            if v is None:
                continue
            center, scale = stat[f]
            if not scale:
                continue
            rows.append((f, v, center, abs(v - center) / scale))
        rows.sort(key=lambda r: -r[3])
        return rows[:k]
