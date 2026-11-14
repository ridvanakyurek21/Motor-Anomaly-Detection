"""Robust statistics in pure Python (no numpy/sklearn).

MAD-based scale is used because it is outlier-robust.  Most importantly the
scale is estimated by *pooling across sessions*, so between-session healthy
drift (current 26->37 mA, ambient changes, mount settling) is absorbed into the
scale instead of being flagged as an anomaly.
"""
import math


def median(values):
    if not values:
        return None
    v = sorted(values)
    n = len(v)
    m = n // 2
    return v[m] if n % 2 else (v[m - 1] + v[m]) / 2.0


def mad(values, center):
    return median([abs(x - center) for x in values])


def robust_scale(values, floor_ratio=0.1, min_scale=1e-6):
    """Return (location, scale) with scale = max(1.4826*MAD, floor, min_scale)."""
    m = median(values)
    if m is None:
        return None, None
    scale = 1.4826 * (mad(values, m) or 0.0)
    scale = max(scale, floor_ratio * abs(m), min_scale)
    return m, scale


def percentile(values, q):
    s = sorted(values)
    if not s:
        return None
    k = int(round(q * (len(s) - 1)))
    return s[k]


def mean(values):
    return sum(values) / len(values) if values else None


def pstdev(values):
    if not values:
        return 0.0
    m = mean(values)
    return math.sqrt(sum((x - m) ** 2 for x in values) / len(values))


def standardize(value, center, scale):
    if value is None or center is None or not scale:
        return None
    return (value - center) / scale


def euclidean(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
