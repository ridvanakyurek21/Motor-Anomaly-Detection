"""MotorScope v3.1 = v3 hybrid monitor + three rule-only fixes (no learned layer).

Agreed in a Claude Code / Codex review (12 Dec 2026), evidence in docs/CLAUDE_DOGRULAMA_RAPORU.md:
  phase_fix    window state belongs to one duty phase (late windows of the previous phase are ignored);
               all offline v3 numbers since Nov were measured with this fix (tools/v3_statefix.py).
  impulse_gate a 1 s current impulse produced ~8 s of a false red IMBALANCE in v3 (14/16 clean recordings).
               If a raw INA sample of the last 12 s is > max(6 MAD, 10 %) from the 12 s median, the 1x evidence
               may be an artefact: IMBALANCE is moved from red to yellow ("olası, doğrulanıyor"), not hidden.
               Load and every other red label stay untouched.
  level_hint   continuous current level: median of the last 6 ticks >= x1.15 of the commissioning current of
               the same duty for 6 ticks (clear < x1.10 for 2 ticks) -> yellow "olası aşırı yük".  It never
               makes a red alarm (the v3 rules x1.30 and x1.15 + ripple x2 stay the red overload).
The original labels are kept in dec['v3_labels']; every fix can be switched off.
"""
import math
import statistics
from bisect import bisect_left, bisect_right

from App.AI.fazd_v3 import hybrid as H

LEVEL = dict(name_ratio=1.15, clear_ratio=1.10, window=6, persist=6, settle_us=5_000_000, max_gap_us=1_000_000)
BLOCKING = {'sensor', 'ntc_fault', 'supply'}
GATE_SPAN_US = 12_000_000
GATE_K = 6.0
GATE_REL = 0.10
GATE_MIN = 30


def _t(x):
    return x[0]
LEVEL_TEXT = 'akım kalibrasyonun ×%.2f katında ve kalıcı (3 s medyan): olası aşırı yük / sürtünme; doğrulanıyor'
GATE_TEXT = ('son 12 s içinde ani akım sıçraması var: tur başına akım dalgası (1×) darbe kaynaklı olabilir, '
             'dengesizlik doğrulanıyor')


class CurrentLevel:
    """Continuous current-level detector (no upper band, monotone in dose)."""

    def __init__(self, config=None):
        self.c = dict(LEVEL, **(config or {}))
        self.reset()

    def reset(self):
        self.ratios, self.count, self.low, self.active, self.phase, self.last = [], 0, 0, False, None, None

    def step(self, t, phase, cur, centre_log, labels, quality):
        c = self.c
        key = tuple(phase[:2]) if phase else None
        duplicate = self.last == t and key == self.phase
        if key != self.phase or (self.last is not None and (t < self.last or t - self.last > c['max_gap_us'])):
            self.reset()
        self.phase, self.last = key, t
        valid = (key is not None and t - key[1] >= c['settle_us'] and cur is not None and math.isfinite(cur)
                 and cur > 0 and centre_log is not None and math.isfinite(centre_log) and abs(centre_log) < 50
                 and not quality and not (set(labels) & BLOCKING))
        if not valid:
            self.ratios, self.count, self.low, self.active = [], 0, 0, False
            return dict(active=False, ratio=None, median_ratio=None)
        ratio = math.exp(math.log(cur) - centre_log)
        if duplicate:                                  # repeated timestamp adds no evidence
            return dict(active=self.active, ratio=ratio,
                        median_ratio=statistics.median(self.ratios) if self.ratios else ratio)
        self.ratios = (self.ratios + [ratio])[-c['window']:]
        med = statistics.median(self.ratios)
        self.count = self.count + 1 if (len(self.ratios) >= c['window'] and med >= c['name_ratio']) else 0
        if self.count >= c['persist']:
            self.active = True
        if self.active:
            self.low = self.low + 1 if ratio < c['clear_ratio'] else 0
            if self.low >= 2:
                self.active, self.count, self.low = False, 0, 0
        return dict(active=self.active, ratio=ratio, median_ratio=med)


def current_transient(ina, now, span_us=GATE_SPAN_US, k=GATE_K, rel=GATE_REL, min_n=GATE_MIN, since_us=None):
    """True if a raw current sample of the last span is an outlier of the span median.
    ina is the pipeline's time-sorted [(t_us, A)] list (whole session): only the last span is read (bisect)."""
    start = now - span_us if since_us is None else max(now - span_us, since_us)     # never look into the previous phase
    lo, hi = bisect_left(ina, start, key=_t), bisect_right(ina, now, key=_t)
    seg = [c for _, c in ina[lo:hi]]
    if len(seg) < min_n:
        return False
    med = statistics.median(seg)
    mad = statistics.median(abs(c - med) for c in seg) * 1.4826 or 1e-9
    lim = max(k * mad, rel * abs(med))
    return any(abs(c - med) > lim for c in seg)


class Monitor31(H.Monitor):
    VERSION = 'v3.1'

    def __init__(self, *a, phase_fix=True, impulse_gate=True, level_hint=True, **k):
        self.phase_fix, self.impulse_gate, self.level_hint = phase_fix, impulse_gate, level_hint
        self.level = CurrentLevel()
        super().__init__(*a, **k)

    def begin_phase(self, duty, t_us, monitoring):
        super().begin_phase(duty, t_us, monitoring)
        self.level.reset()
        if self.phase_fix:
            self.win_prev = self.win_active = self.win_single = None
            self.last_ai_window = None
            for label in ('overload', 'imbalance', 'loose_mount', 'vibration', 'encoder'):
                self.counts.pop(label, None)

    def load_state(self, st):
        super().load_state(st)
        self.level.reset()                     # a new reference: old ratios are meaningless

    def finish_commissioning(self):
        self.level.reset()
        return super().finish_commissioning()

    def push(self, s):
        if not self.phase_fix:
            return super().push(s)
        recs = self.pipe.push(s)
        for rec in recs:
            ph = self.pipe.current_phase()
            if self.monitoring and (not ph or rec['pwm_percent'] != ph[0] or rec['start_us'] < ph[1]):
                continue                               # late window of the closed previous phase
            self.last_ai_window = (rec['end_us'], rec['ai_window'])
            if not self.monitoring:
                self.comm_recs.append(rec)
                continue
            lab = rec.get('label')
            if lab and lab == self.win_prev:
                self.win_active = (lab, rec['end_us'], rec)
            elif lab:
                self.win_single = (lab, rec['end_us'])
            else:
                self.win_active = None
            self.win_prev = lab
        return recs

    def tick(self):
        """Note: level_hint opens at the earliest on the 11th high tick (6-tick median window + 6 ticks), ~5 s."""
        d = super().tick()
        if d is None:
            return d
        d['version'] = self.VERSION
        d['v3_labels'] = list(d['labels'])
        d['hints'] = {}
        pipe = self.pipe
        ph = pipe.current_phase()
        if self.impulse_gate and 'imbalance' in d['labels'] and current_transient(
                pipe.ina, d['t_us'], since_us=ph[1] if ph else None):
            d['labels'].remove('imbalance')
            d['gated_reason'] = d['reasons'].pop('imbalance', None)      # kept for audit
            d['suspect'] = sorted(set(d['suspect']) | {'imbalance'})
            d['hints']['imbalance'] = GATE_TEXT
        if self.level_hint:
            cur = None
            if ph is not None and d['t_us'] - ph[1] >= H.SETTLE_US:
                cur = H.fast_features(pipe).get('cur_med')
            centre = (self.model.center.get(d['duty']) or {}).get('cur_med')
            ev = self.level.step(d['t_us'], ph, cur, centre, d['labels'], d['quality'])
            d['level'] = ev
            if ev['active'] and 'overload' not in d['labels']:
                d['suspect'] = sorted(set(d['suspect']) | {'overload'})
                d['hints']['overload'] = LEVEL_TEXT % ev['median_ratio']
        if d['labels'] or d['ai_labels']:
            d['status'] = 'anomaly'
        elif d['suspect'] or (d['ai'] and d['ai']['pct'] >= 100.0):
            d['status'] = 'suspect'
        else:
            d['status'] = 'normal'
        return d


ENGINES = ('v31', 'v3')


def make_monitor(engine, rules, vs_model, prior=None, **kw):
    """Single factory for live, replay and re-run: 'v31' (default) or 'v3' (classic hybrid.Monitor)."""
    if engine == 'v31':
        return Monitor31(rules, vs_model, prior, **kw)
    if engine == 'v3':
        return H.Monitor(rules, vs_model, prior, **kw)
    raise ValueError('bilinmeyen motor: %r (v31 | v3)' % engine)
