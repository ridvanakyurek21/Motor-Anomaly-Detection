"""Faz D v3 core: causal baselines, residual features, rule set v2, detectors, metrics.

Baseline modes
  causal  only a healthy session of the same setup recorded BEFORE the test
          session (same boot preferred; S1 must be the same boot, as in v2).
          This is what a live system can know.  Main result.
  any     the v2 pairing (may use a later session).  Kept for comparison and
          for building *training* residuals, where no real-time constraint holds.

Residuals (K0) per window against the baseline's per-duty medians:
  log ratio   current_*, current_amp_1x, speed_*, vib_* (vib only when the ADXL
              sits on the motor: setup S2-S4)
  difference  thermal_rise, thermal_slope
"""
import math
from collections import Counter

import numpy as np

PWM_STEPS = (40, 60, 80)
LOG_KEYS = ('current_mean', 'current_std', 'current_peak', 'current_amp_1x', 'speed_rpm_mean', 'speed_rpm_std',
            'vib_rms_x', 'vib_rms_y', 'vib_rms_z', 'vib_power_total', 'vib_amp_1x',
            'vib_kurtosis_x', 'vib_kurtosis_z')
DIFF_KEYS = ('thermal_rise', 'thermal_slope')
RES_KEYS = LOG_KEYS + DIFF_KEYS
VIB_PREFIX = 'vib_'
EPS = 1e-9
PERSISTENCE = 2

LABEL_OF_RULE = dict(supply='supply', encoder='encoder', encoder_partial='encoder', thermal='thermal',
                     overload_a='overload', overload_b='overload', imbalance_1x='imbalance',
                     imbalance_order='imbalance', loose_vib='loose_mount', overload_rub='overload')
RULE_PRIORITY = ('supply', 'encoder', 'encoder_partial', 'thermal', 'overload_a', 'overload_b', 'overload_rub',
                 'imbalance_order', 'imbalance_1x', 'loose_vib')
# A shaft-locked 1x with a raised mean current is rubbing (runout), not imbalance: a mass on the
# shaft adds a gravity torque that averages to zero over a turn (real imbalance-05/06: mean x0.98-1.01;
# real hand friction overload-01/02: shaft-locked 1x, p < 1e-8, mean x1.15-1.3).
IMBALANCE_MAX_MEAN = 1.08
ORDER_P = 1e-3          # order-tracked 1x p-value threshold (theoretical, F(2,12)); see order1x.py
VIB_RMS = ('vib_rms_x', 'vib_rms_y', 'vib_rms_z')
VIB_KURT = ('vib_kurtosis_x', 'vib_kurtosis_z')


# ---------------------------------------------------------------------------
# baselines
# ---------------------------------------------------------------------------
def setup_id(session):
    return (session.get('setup') or {}).get('setup_id', 'S1')


def adxl_on_motor(session):
    return (session.get('setup') or {}).get('adxl') == 'taped_to_motor'


def pairs(registry_sessions, mode, order_key=None):
    """session id -> baseline session id or None.  mode: 'causal' or 'any'."""
    order = [s['session_id'] for s in registry_sessions]
    by_id = {s['session_id']: s for s in registry_sessions}

    def allowed(t, c):
        a, b = by_id[t], by_id[c]
        if c == t or b['class'] != 'healthy' or setup_id(a) != setup_id(b):
            return False
        if mode == 'causal' and order.index(c) > order.index(t):
            return False
        return a['boot'] == b['boot'] or setup_id(a) != 'S1'

    out = {}
    for sid in order:
        note = (by_id[sid].get('setup') or {}).get('baseline')
        named = note.split()[0] if isinstance(note, str) and note.split() else None
        if named in by_id and allowed(sid, named):
            out[sid] = named
            continue
        cands = [c for c in order if allowed(sid, c)]
        same_boot = [c for c in cands if by_id[c]['boot'] == by_id[sid]['boot']]
        pool = same_boot or cands
        before = [c for c in pool if order.index(c) < order.index(sid)]
        if mode == 'causal':
            out[sid] = before[-1] if before else None
        else:
            out[sid] = (before[-1] if before else pool[0]) if pool else None
    return out


def baseline_stats(rows_by_session, sid):
    """Per-duty medians of every residual key and of voltage for one session."""
    out = {}
    for pwm in PWM_STEPS:
        sub = [r for r in rows_by_session.get(sid, ()) if r['pwm_percent'] == pwm]
        if not sub:
            continue
        stat = {}
        for key in RES_KEYS + ('voltage_mean', 'vib_tone_amp'):
            vals = [value(r, key) for r in sub]
            vals = [v for v in vals if v is not None]
            if vals:
                stat[key] = float(np.median(vals))
        out[pwm] = stat
    return out


EXTRA_KEYS = ('current_amp_1x', 'vib_tone_amp', 'vib_tone_med')
MIN_TONE_ALIAS_HZ = 10.0  # the tone must alias above the hand-shake band (2-8 Hz); 60 % duty lands at ~4 Hz
MIN_TONE_COUNTS = 5.0     # below this the motor-shaft tone is at the ADXL noise floor (S4 at 40 %: ~2)


def value(r, key):
    if key in EXTRA_KEYS:
        return (r.get('extra') or {}).get(key)
    return r['features'].get(key)


def residual(r, base, vib_ok):
    """Residual vector (dict) of one window vs its baseline stats; None entries are missing."""
    b = base.get(r['pwm_percent']) or {}
    out = {}
    for key in LOG_KEYS:
        v, ref = value(r, key), b.get(key)
        if key.startswith(VIB_PREFIX) and not vib_ok:
            out[key] = None
        elif v is None or ref is None or v <= 0 or ref <= 0:
            out[key] = None
        else:
            out[key] = math.log((v + EPS) / (ref + EPS))
    for key in DIFF_KEYS:
        v, ref = value(r, key), b.get(key)
        out[key] = None if v is None or ref is None else v - ref
    tone, tref = value(r, 'vib_tone_med'), b.get('vib_tone_amp')
    alias = (r.get('extra') or {}).get('vib_alias_hz')
    ok = vib_ok and tone and tref and tref >= MIN_TONE_COUNTS and alias is not None and alias >= MIN_TONE_ALIAS_HZ
    out['_tone'] = math.log(tone / tref) if ok else None   # not in the model vector
    return out


def vector(res):
    return [0.0 if res[k] is None else res[k] for k in RES_KEYS]


# ---------------------------------------------------------------------------
# rule set v2
# ---------------------------------------------------------------------------
class RulesV2:
    """Physics rules.  overload_b / imbalance_1x thresholds are learned per fold from healthy residuals."""

    def __init__(self, overload_b_ratio=1.30, imbalance_ratio=3.0, vib_log=math.log(1.6), kurt_log=math.log(1.25),
                 use_order=False, use_loose=False, use_vib=False):
        self.overload_b_ratio = overload_b_ratio
        self.imbalance_ratio = imbalance_ratio
        self.vib_log, self.kurt_log = vib_log, kurt_log
        self.use_order, self.use_loose, self.use_vib = use_order, use_loose, use_vib

    @classmethod
    def fit(cls, healthy_residuals, use_order=False, use_loose=False, use_vib=False):
        cur = [r['current_mean'] for r in healthy_residuals if r['current_mean'] is not None]
        amp = [r['current_amp_1x'] for r in healthy_residuals if r['current_amp_1x'] is not None]
        vib = [max(r[k] for k in VIB_RMS) for r in healthy_residuals if all(r[k] is not None for k in VIB_RMS)]
        kur = [max(r[k] for k in VIB_KURT) for r in healthy_residuals if all(r[k] is not None for k in VIB_KURT)]
        ob = max(1.30, math.exp(float(np.quantile(cur, 0.995))) + 0.05) if cur else 1.30
        im = max(3.0, math.exp(float(np.quantile(amp, 0.995))) * 1.1) if amp else 3.0
        vl = max(math.log(1.6), float(np.quantile(vib, 0.995)) + 0.1) if vib else math.log(1.6)
        kl = max(math.log(1.25), float(np.quantile(kur, 0.995)) + 0.05) if kur else math.log(1.25)
        rule = cls(ob, im, vl, kl, use_order, use_loose, use_vib)
        tones = [r['_tone'] for r in healthy_residuals if r.get('_tone') is not None]
        groups = {}
        for r in healthy_residuals:
            if r.get('_tone') is not None:
                groups.setdefault((r.get('_sid'), r.get('_pwm')), []).append(r['_tone'])
        # healthy sessions differ by up to x2.5 in this tone (re-taping; stress test, overload-01-post),
        # so the threshold covers the session-to-session spread, not only window noise
        session_max = max((float(np.median(v)) for v in groups.values()), default=0.0)
        rule.tone_log = max(math.log(1.5), float(np.quantile(tones, 0.995)) + 0.1 if tones else 0.0,
                            session_max + math.log(1.3))
        return rule

    def fired(self, r, res, base):
        f = r['features']
        out = []
        v = f.get('voltage_mean')
        supply = v is not None and v < 11.0
        if supply:
            return ['supply']
        cur = f.get('current_mean')
        running = cur is None or cur >= 0.015
        speed = f.get('speed_rpm_mean')
        real_speed = r.get('speed_source') != 'virtual'
        if speed is not None and real_speed and running:
            if speed < 1.0:
                out.append('encoder')
            elif res['speed_rpm_mean'] is not None and res['speed_rpm_mean'] < math.log(0.5):
                out.append('encoder_partial')
        if res['thermal_rise'] is not None and res['thermal_rise'] >= 10.0:
            out.append('thermal')
        cr, sr = res['current_mean'], res['current_std']
        if cr is not None:
            ratio = math.exp(cr)
            if ratio >= 1.15 and sr is not None and math.exp(sr) >= 2.0:
                out.append('overload_a')
            elif ratio >= self.overload_b_ratio:
                out.append('overload_b')
            amp = res['current_amp_1x']
            if amp is not None and math.exp(amp) >= self.imbalance_ratio and ratio < 1.10:
                out.append('imbalance_1x')
        extra = r.get('extra') or {}
        p = extra.get('order1x_p')
        if p is None and self.use_vib:
            p = extra.get('vib1x_p')           # shaft angle from the ADXL motor-shaft tone
        if self.use_order and p is not None and p < ORDER_P and running:
            mean_up = cr is not None and math.exp(cr) >= IMBALANCE_MAX_MEAN
            if self.use_vib and mean_up:
                out.append('overload_rub')
            elif not (self.use_vib and cr is None):
                out.append('imbalance_order')
        # loose mount: vibration RMS above the healthy session-to-session spread (threshold learned
        # from real healthy residuals).  A kurtosis condition was dropped: the simulated rattling barely
        # raises kurtosis (x1.04-1.08).  No real loose-mount recording exists - unvalidated rule.
        if self.use_loose and all(res[k] is not None for k in VIB_RMS):
            rms_up = max(res[k] for k in VIB_RMS) >= self.vib_log
            if not self.use_vib:
                if rms_up:
                    out.append('loose_vib')
            else:
                # v3: the motor-shaft tone itself must grow (mount transfer); external shaking/knocks
                # raise the broadband RMS but not this tone (stress test on real recordings)
                if res.get('_tone') is not None and res['_tone'] >= self.tone_log and \
                        max(res[k] for k in VIB_RMS) >= math.log(1.3):
                    out.append('loose_vib')
        return out


def rule_label(fired):
    for k in RULE_PRIORITY:
        if k in fired:
            return LABEL_OF_RULE[k]
    return None


# ---------------------------------------------------------------------------
# one-class detectors on residual vectors
# ---------------------------------------------------------------------------
class MADDetector:
    name = 'MAD'

    def fit(self, X):
        X = np.asarray(X)
        self.med = np.median(X, axis=0)
        mad = np.median(np.abs(X - self.med), axis=0) * 1.4826
        self.scale = np.where(mad > 1e-6, mad, 1e-6)
        return self

    def score(self, X):
        return np.max(np.abs((np.asarray(X) - self.med) / self.scale), axis=1)


class SkDetector:
    def __init__(self, name, make):
        self.name, self.make = name, make

    def fit(self, X):
        from sklearn.preprocessing import StandardScaler
        X = np.asarray(X)
        self.scaler = StandardScaler().fit(X)
        self.model = self.make().fit(self.scaler.transform(X))
        return self

    def score(self, X):
        return -self.model.score_samples(self.scaler.transform(np.asarray(X)))


class PCADetector:
    name = 'PCA-SPE'

    def fit(self, X):
        from sklearn.decomposition import PCA
        from sklearn.preprocessing import StandardScaler
        X = np.asarray(X)
        self.scaler = StandardScaler().fit(X)
        Z = self.scaler.transform(X)
        self.pca = PCA(n_components=0.90, svd_solver='full').fit(Z)
        return self

    def score(self, X):
        Z = self.scaler.transform(np.asarray(X))
        rec = self.pca.inverse_transform(self.pca.transform(Z))
        return np.sum((Z - rec) ** 2, axis=1)


def make_detectors(seed=0):
    from sklearn.ensemble import IsolationForest
    from sklearn.svm import OneClassSVM
    return [MADDetector(), PCADetector(),
            SkDetector('IsolationForest', lambda: IsolationForest(n_estimators=200, random_state=seed)),
            SkDetector('OneClassSVM', lambda: OneClassSVM(nu=0.01, gamma='scale'))]


def threshold(scores, q=0.995):
    return float(np.quantile(scores, q))


# ---------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------
def clopper_pearson(k, n, alpha=0.05):
    from scipy.stats import beta
    if n == 0:
        return (None, None)
    lo = 0.0 if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k))
    return (lo, hi)


def session_labels(labels, starts):
    """All labels that reached the persistence rule in a session (multi-fault report)."""
    found, streak, prev = [], 0, None
    for lab in labels:
        streak = streak + 1 if lab and lab == prev else (1 if lab else 0)
        prev = lab
        if streak >= PERSISTENCE and lab not in found:
            found.append(lab)
    return found


def session_decision(labels, starts):
    """labels: per-window label or None (normal).  Returns (session label or None, first alarm s, events)."""
    streak, first, events, sustained, prev_alarm = 0, None, 0, Counter(), False
    for lab, t in zip(labels, starts):
        streak = streak + 1 if lab else 0
        alarm = streak >= PERSISTENCE
        if alarm:
            sustained[lab] += 1
            if first is None:
                first = (t - starts[0]) / 1e6
        if alarm and not prev_alarm:
            events += 1
        prev_alarm = alarm
    return (sustained.most_common(1)[0][0] if sustained else None), first, events
