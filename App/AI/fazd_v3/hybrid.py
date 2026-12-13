"""Hybrid motor monitor: learned normal-behaviour model (AI) + physics rules (diagnosis).

Layer 1 - AI, one-class and unsupervised ("normal davranış modeli").
  * During commissioning it learns, for every duty, the normal value of 17
    signal features (robust median / MAD): ADXL vibration per axis and
    orientation (gravity vector), motor current, current ripple, 12 V bus,
    motor temperature (NTC) and its slope, ambient temperature / humidity /
    pressure (BME280), encoder speed, vibration spectrum centroid and
    impulsiveness.
  * How much each feature drifts on a HEALTHY motor between a calibration and
    the following minutes is learned from the historical healthy recordings
    (hybrid_prior.json, App/AI/tools/fazd_v3_hybrid_eval.py --train).
  * Every 0.5 s: robust z of every feature; each feature has its own alarm
    threshold tau_f, learned from the healthy recordings (features that drift
    on a healthy motor - warm-up current, motor temperature - get a wide band,
    stable ones - bus voltage, humidity, sensor orientation - a narrow one).
    Score = max_f |z_f| / tau_f (100 % = threshold), 3 consecutive ticks over
    100 % = anomaly.  The explanation lists the features that deviate most,
    in plain Turkish, with before/now values.
  It needs no description of any fault, so it also reports things nobody
  wrote a rule for (a heated ambient sensor, breath on the humidity sensor, a
  tilted or frozen sensor, a weaker adapter).

Layer 2 - physics rules (named diagnosis): sensor fault / I2C lock, NTC
  fault, supply loss, overheating, fast temperature rise, overload (rough /
  smooth / rubbing), imbalance (order-tracked 1x current), encoder fault,
  loose mount, external vibration, ambient anomaly.

Fusion: a named rule gives the name; when only the AI fires, the anomaly is
reported as AI-detected with the category of its top feature.

Hardware-free: the same Monitor runs live (fazd_v3_live), on recorded
sessions and on the simulator (fazd_v3_hybrid_eval).
"""
import math
import statistics
from bisect import bisect_left
from collections import defaultdict, deque

import numpy as np

from App.AI import virtual_speed
from App.AI.features import extract_features
from App.AI.fazd_v3 import core
from App.AI.fazd_v3.extra import current_amp_1x
from App.AI.fazd_v3.order1x import window_results
from App.AI.fazd_v3.vibtach import TONE_HISTORY, causal_order1x
from App.AI.timebase import TimeBasePolicy, TimeBaseWindows

DEVICE = '004100173235510c36363436'
SPINUP_US = 3_000_000
SETTLE_US = 5_000_000          # AI and fast features start this long after a duty change
OPEN_END = 1 << 62
TICK_US = 500_000
BUFFER_US = 140_000_000        # raw ADXL / INA / encoder kept for the 1x tests (120 s span)
SENSOR_NAMES = {1: 'ADXL345', 2: 'INA226', 3: 'NTC', 4: 'BME280', 5: 'enkoder'}
I2C_SENSORS = (1, 2, 4)

# fast named rules
VIB_FAST_RATIO = 2.0           # 2 s ADXL RMS vs the commissioning value of the same duty
AMBIENT_STEP_C = 5.0           # BME280 vs commissioning
AMBIENT_CORR_MAX_C = 2.0       # room drift removed from the NTC at most this much
NTC_RATE_C_MIN = 6.0           # real motor <= 0.86 C/min on the bench
NTC_CODE_OK = (4, 4091)        # 12-bit ADC: 0 / 4095 = short / open circuit
NTC_PLAUSIBLE_C = (-20.0, 150.0)
AI_PERSIST_TICKS = 3           # 1.5 s over the threshold
QUIET_ADXL_COUNTS = 3.0        # below this RMS the ADXL is at its quantisation floor (board-mounted, S1):
SHAPE_FEATURES = ('vib_centroid', 'vib_kurt')   # ... and the spectrum shape features mean nothing
TAU_MIN = 4.0
# one-sided tolerance: a cooler motor, a calmer current or less vibration than at commissioning is not a
# fault (healthy pairs: -4.5 C after 23 min, ripple 1.4 -> 0.3 mA, board ADXL 3.9 -> 1.6 counts).  Negative
# deviations get this factor on the threshold; a FROZEN signal still alarms (its spread goes to ~0, -30 sigma).
NEGATIVE_FACTOR = {'ntc': 3.0, 'cur_std': 3.0, 'adxl_rms_x': 2.0, 'adxl_rms_y': 2.0, 'adxl_rms_z': 2.0}
VIB_FAST_MIN_COUNTS = 3.0      # the fast vibration rule also needs this absolute rise (board ADXL noise ~1-2)
FAST_PERSIST_TICKS = 2
# data stream: every sensor's features are taken over ITS OWN newest samples (a congested UART delivers the
# ADXL ~1 s later than the INA226; live run 19 Nov 22:25); a sensor this far behind the stream has none.
STALE_US = 3_000_000
ADXL_MIN_2S, ADXL_MIN_4S = 60, 120   # >= 30 Hz still gives the RMS / gravity vector (nominal 96.5 Hz)
ADXL_NOMINAL_HZ = 96.5
ADXL_MIN_RATE_FRAC = 0.8       # stream warning: ADXL median sample rate < 80 % of nominal ...
ADXL_GAP_FRAC = 0.10           # ... or >= 10 % of its samples flagged GAP by the firmware (acquisition paused)
ADXL_LAG_US = 700_000          # ... or the ADXL arrives this far behind the newest sensor
WINDOW_STALE_US = 8_000_000    # no 10 s window for this long: window rules + spectrum blind, raw-current overload
ENV_FEATURES = ('ntc', 'ntc_slope', 'bme_t', 'bme_h', 'bme_p')   # duty-independent: also watched while the
                                                                  # speed changes (the other AI features wait)

LABEL_TR = dict(sensor='SENSÖR ARIZASI', ntc_fault='NTC SENSÖR ARIZASI', supply='BESLEME KESİLDİ',
                thermal='AŞIRI ISINMA', thermal_rate='ANİ SICAKLIK ARTIŞI', overload='AŞIRI YÜK',
                imbalance='DENGESİZLİK', encoder='ENKODER ARIZASI', loose_mount='GEVŞEK MONTAJ',
                vibration='AŞIRI TİTREŞİM', ambient='ORTAM SICAKLIĞI ANORMAL')
PRIORITY = ('sensor', 'ntc_fault', 'supply', 'thermal', 'thermal_rate', 'overload', 'imbalance', 'encoder',
            'loose_mount', 'vibration', 'ambient')

# AI features: transform, floor of the scale (transformed units), eps (log), display factor, unit, text
AI_SPEC = {
    'adxl_rms_x': ('log', 0.10, 0.01, 1.0, 'sayım', 'ADXL titreşimi (x)'),
    'adxl_rms_y': ('log', 0.10, 0.01, 1.0, 'sayım', 'ADXL titreşimi (y)'),
    'adxl_rms_z': ('log', 0.10, 0.01, 1.0, 'sayım', 'ADXL titreşimi (z)'),
    'adxl_mean_x': ('lin', 3.0, 0, 1.0, 'sayım', 'ADXL yönü / yerçekimi (x)'),
    'adxl_mean_y': ('lin', 3.0, 0, 1.0, 'sayım', 'ADXL yönü / yerçekimi (y)'),
    'adxl_mean_z': ('lin', 3.0, 0, 1.0, 'sayım', 'ADXL yönü / yerçekimi (z)'),
    'cur_med': ('log', 0.03, 1e-4, 1000.0, 'mA', 'motor akımı (INA226)'),
    'cur_std': ('log', 0.25, 1e-7, 1000.0, 'mA', 'akım dalgalanması (INA226)'),
    'volt': ('lin', 0.02, 0, 1.0, 'V', '12 V besleme (INA226)'),
    'ntc': ('lin', 0.6, 0, 1.0, '°C', 'motor sıcaklığı (NTC)'),
    'ntc_slope': ('lin', 1.5, 0, 1.0, '°C/dk', 'motor ısınma hızı (NTC)'),
    'bme_t': ('lin', 0.5, 0, 1.0, '°C', 'ortam sıcaklığı (BME280)'),
    'bme_h': ('lin', 2.0, 0, 1.0, '%RH', 'ortam nemi (BME280)'),
    'bme_p': ('lin', 40.0, 0, 1.0, 'Pa', 'hava basıncı (BME280)'),
    'enc_rpm': ('log', 0.03, 0.5, 1.0, 'rpm', 'enkoder hızı'),
    'vib_centroid': ('lin', 1.5, 0, 1.0, 'Hz', 'titreşim spektrum merkezi'),
    'vib_kurt': ('log', 0.15, 0.5, 1.0, '', 'titreşim darbeliliği (kurtosis)'),
}
AI_CATEGORY_TR = dict(
    vibration='TİTREŞİM ARTTI', vib_lost='TİTREŞİM SİNYALİ KAYBOLDU / DONDU',
    orientation='SENSÖR / MONTAJ YÖNÜ DEĞİŞTİ', vibration_shape='TİTREŞİM KARAKTERİ DEĞİŞTİ',
    overload='AKIM ARTTI (YÜK)', current_low='AKIM DÜŞTÜ', current_ripple='AKIM DALGALANMASI ARTTI',
    current_frozen='AKIM SİNYALİ DONDU', voltage='BESLEME GERİLİMİ DEĞİŞTİ', thermal='MOTOR SICAKLIĞI ARTTI',
    ntc_low='MOTOR SICAKLIĞI DÜŞTÜ / NTC ŞÜPHELİ', thermal_rate='ANİ SICAKLIK DEĞİŞİMİ',
    ambient='ORTAM SICAKLIĞI DEĞİŞTİ', humidity='ORTAM NEMİ DEĞİŞTİ', pressure='HAVA BASINCI DEĞİŞTİ',
    speed='HIZ DEĞİŞTİ')


def category(name, z):
    if name.startswith('adxl_rms'):
        return 'vibration' if z > 0 else 'vib_lost'
    if name.startswith('adxl_mean'):
        return 'orientation'
    if name in ('vib_centroid', 'vib_kurt'):
        return 'vibration_shape'
    if name == 'cur_med':
        return 'overload' if z > 0 else 'current_low'
    if name == 'cur_std':
        return 'current_ripple' if z > 0 else 'current_frozen'
    if name == 'ntc':
        return 'thermal' if z > 0 else 'ntc_low'
    return dict(volt='voltage', ntc_slope='thermal_rate', bme_t='ambient', bme_h='humidity', bme_p='pressure',
                enc_rpm='speed')[name]


def transform(name, v):
    if v is None:
        return None
    tr, _, eps = AI_SPEC[name][:3]
    return math.log(max(float(v), eps)) if tr == 'log' else float(v)


def untransform(name, v):
    return math.exp(v) if AI_SPEC[name][0] == 'log' else v


def sample_from_row(boot, row):
    record, sensor, flags, t, seq, status, v0, v1, v2 = row[:9]
    values = None
    if not status:
        if sensor == 1:
            values = dict(x_raw=v0, y_raw=v1, z_raw=v2)
        elif sensor == 2:
            values = dict(current_a=v0 / 1e6, voltage_v=v1 / 1000, power_w=v2 / 1000)
        elif sensor == 3:
            values = dict(temperature_c=v0 / 1000, adc_code=v1, resistance_ohm=v2)
        elif sensor == 4:
            values = dict(temperature_c=v0 / 1000, pressure_pa=v1, humidity_percent=v2 / 1000)
        else:
            p = ((v2 & 0xffffffff) << 32) | (v1 & 0xffffffff)
            values = dict(rpm=v0 / 1000, position_counts=p - (1 << 64) if p & (1 << 63) else p)
    return dict(boot=boot, record=record, sensor=sensor, flags=flags, timestamp_us=t, sequence=seq,
                status=status, raw_values=[v0, v1, v2], values=values)


def _t(s):
    return s[0]


def ntc_ok(temp, code):
    return (NTC_PLAUSIBLE_C[0] <= temp <= NTC_PLAUSIBLE_C[1]
            and (code is None or NTC_CODE_OK[0] <= code <= NTC_CODE_OK[1]))


# ---------------------------------------------------------------------------
# window rules: score / reasons
# ---------------------------------------------------------------------------
def rule_scores(rec, res, base, rules):
    """Per-rule level: 0 % = like the baseline, 100 % = alarm threshold of that rule."""
    f, e = rec['features'], rec['extra']
    out = {}
    v, vb = f.get('voltage_mean'), (base.get(rec['pwm_percent']) or {}).get('voltage_mean')
    if v is not None and vb and vb > 11.0:
        out['supply'] = max(0.0, 100.0 * (vb - v) / (vb - 11.0))
    cr, sr = res.get('current_mean'), res.get('current_std')
    if cr is not None:
        ratio = math.exp(cr)
        std = math.exp(sr) if sr is not None else 1.0
        rough = min((ratio - 1) / 0.15, (std - 1) / 1.0)
        smooth = (ratio - 1) / (rules.overload_b_ratio - 1)
        out['overload'] = max(0.0, 100.0 * max(rough, smooth))
    if res.get('thermal_rise') is not None:
        out['thermal'] = 100.0 * max(0.0, res['thermal_rise']) / 10.0
    p = e.get('order1x_p', e.get('vib1x_p'))
    if p is not None:
        out['imbalance'] = 100.0 * (-math.log10(max(p, 1e-300))) / 3.0
    if res.get('_tone') is not None:
        out['loose_mount'] = max(0.0, 100.0 * (math.exp(res['_tone']) - 1) / (math.exp(rules.tone_log) - 1))
    return out


def rule_reasons(rec, rules):
    f, e, res, fired = rec['features'], rec['extra'], rec['residual'], rec['fired']
    out = []
    if 'supply' in fired:
        out.append('12 V besleme %.2f V (eşik 11 V)' % f['voltage_mean'])
    if any(k in fired for k in ('overload_a', 'overload_b', 'overload_rub')):
        cr = math.exp(res['current_mean'])
        sr = math.exp(res['current_std']) if res.get('current_std') is not None else float('nan')
        kind = ('pürüzlü yük (akım ↑ ve dalgalanma ↑)' if 'overload_a' in fired else
                'pürüzsüz yük (akım ↑)' if 'overload_b' in fired else 'mile sürtünme (tur senkron, akım ↑)')
        out.append('%s: akım ×%.2f, dalgalanma ×%.1f' % (kind, cr, sr))
    if 'thermal' in fired:
        out.append('motor sıcaklığı kalibrasyondan +%.1f °C fazla (eşik +10)' % res['thermal_rise'])
    if 'encoder' in fired or 'encoder_partial' in fired:
        out.append('enkoder %.1f rpm okuyor, motor akım çekiyor' % (f.get('speed_rpm_mean') or 0))
    if 'imbalance_order' in fired:
        src = 'enkoder açısı' if 'order1x_p' in e else 'titreşimden açı'
        out.append('akımda tur başına dalga (1×), p = %.1e (%s); ortalama akım artmadı' %
                   (e.get('order1x_p', e.get('vib1x_p')), src))
    if 'loose_vib' in fired:
        out.append('motor mili titreşim tonu ×%.2f (eşik ×%.2f), titreşim RMS ↑' %
                   (math.exp(res['_tone']), math.exp(rules.tone_log)))
    return out


# ---------------------------------------------------------------------------
# pipeline: raw samples -> windows (+ window rules), raw buffers for the fast layer
# ---------------------------------------------------------------------------
class Pipeline:
    def __init__(self, rules, vs_model, use_encoder=True):
        self.builder = TimeBaseWindows(TimeBasePolicy())
        self.rules, self.vs = rules, vs_model
        self.use_encoder = use_encoder
        self.phases = []                       # [duty, start_us, end_us]
        self.adxl, self.ina, self.enc = [], [], []
        self.volt, self.ntc, self.bme = deque(), deque(), deque()
        self.health = {k: deque() for k in SENSOR_NAMES}
        self.adxl_q = deque()                  # (t, GAP flag) of the ADXL samples of the last 3 s
        self.last_window_us = None             # end of the newest 10 s window the builder produced
        self.tone_hist = {}
        self.base = None
        self.fast_base = None
        self.latest_us = 0
        self.first_us = None
        self._n = 0
        self.boot = None
        self.last_t = {}                       # sensor -> its newest sample time (each sensor's stream is in order)
        self.seen_at = {}                      # sensor -> stream time (latest_us) when its newest sample arrived

    def begin_phase(self, duty, t_us):
        if self.phases and self.phases[-1][2] == OPEN_END:
            self.phases[-1][2] = t_us
        self.phases.append([duty, t_us, OPEN_END])

    def current_phase(self):
        return self.phases[-1] if self.phases else None

    def push(self, s):
        t = s['timestamp_us']
        sen = s['sensor']
        boot = s.get('boot')
        prev = self.last_t.get(sen)
        # A LATE sample: older than the stream by > 3 s but in order within its own sensor (the ADXL queue lagging
        # behind the slow sensors on a congested UART, or fast-queue leftovers after a stop/start).  It is not a new
        # boot: the stream time must not jump back (that blinded the lag report and raised false sensor faults).
        late = (self.first_us is not None and t < self.latest_us - 3_000_000 and prev is not None and t >= prev
                and boot == self.boot)
        if not late and (self.first_us is None or boot != self.boot or t < self.latest_us - 3_000_000):
            self.first_us = t                  # start or a new boot (or an earlier recording): no sensor history
            for h in self.health.values():
                h.clear()
            self.last_t, self.seen_at, self.boot = {}, {}, boot
            self.latest_us = t
        elif t - self.latest_us > 3_000_000:
            self.first_us = t                  # a gap without samples: no sensor history
            for h in self.health.values():
                h.clear()
        self.latest_us = max(self.latest_us, t)
        self.last_t[sen] = t
        self.seen_at[sen] = self.latest_us
        ok = s['status'] == 0 and bool(s['values'])
        h = self.health.get(sen)
        if h is not None:
            h.append((t, ok))
            while h and h[0][0] < t - 3_000_000:
                h.popleft()
        if ok:
            v = s['values']
            if sen == 1:
                self.adxl.append((t, s['sequence'], v['x_raw'], v['y_raw'], v['z_raw']))
                self.adxl_q.append((t, bool(s.get('flags', 0) & 2)))
                while self.adxl_q and self.adxl_q[0][0] < t - 3_000_000:
                    self.adxl_q.popleft()
            elif sen == 2:
                self.ina.append((t, v['current_a']))
                self.volt.append((t, v['voltage_v']))
                while self.volt and self.volt[0][0] < t - 5_000_000:
                    self.volt.popleft()
            elif sen == 3:
                self.ntc.append((t, v['temperature_c'], v.get('adc_code')))
                while self.ntc and self.ntc[0][0] < t - 12_000_000:
                    self.ntc.popleft()
            elif sen == 4:
                self.bme.append((t, v['temperature_c'], v.get('humidity_percent'), v.get('pressure_pa')))
                while self.bme and self.bme[0][0] < t - 6_000_000:
                    self.bme.popleft()
            elif sen == 5 and self.use_encoder:
                self.enc.append((t, v['position_counts']))
        self._n += 1
        if self._n % 4000 == 0:
            lo = self.latest_us - BUFFER_US
            for name in ('adxl', 'ina', 'enc'):
                buf = getattr(self, name)
                k = bisect_left(buf, lo, key=_t)
                if k:
                    del buf[:k]
        if sen == 5 and not self.use_encoder:
            return []
        out = []
        for w in self.builder.push(DEVICE, s):
            self.last_window_us = w['end_us']
            r = self.process(w)
            if r:
                out.append(r)
        return out

    def phase_of(self, w):
        for d, a, b in self.phases:
            if a + SPINUP_US <= w['start_us'] and w['end_us'] <= b:
                return d, a, b
        return None

    def process(self, w):
        ph = self.phase_of(w)
        if ph is None:
            return None
        d, a, b = ph
        f = extract_features(w)['features']
        rec = dict(start_us=w['start_us'], end_us=w['end_us'], pwm_percent=d, features=f, extra={},
                   null_reasons={})
        if f.get('speed_rpm_mean') is None and self.vs:
            virtual_speed.apply_to_record(rec, self.vs)
        ina_w = (w.get('channels') or {}).get(2) or []
        pts = [(x['timestamp_us'] / 1e6, x['values']['current_a']) for x in ina_w if x['values']]
        rec['extra']['current_amp_1x'] = current_amp_1x(pts, f.get('speed_rpm_mean'))
        b_eff = b if b != OPEN_END else w['end_us'] + 1
        phase = (d, a, b_eff)
        if self.use_encoder and len(self.enc) > 100:
            lo = max(a, w['end_us'] - 123_000_000)
            o = window_results([(d, lo, b_eff)], self.enc, self.ina, [(w['start_us'], w['end_us'])])[0]
            if o:
                rec['extra']['order1x_p'] = o['p']
        coarse = virtual_speed.estimate(self.vs['coefficients'], d, f.get('voltage_mean'), f.get('current_mean'))
        v = causal_order1x([phase], self.adxl, self.ina, [(w['start_us'], w['end_us'])], {d: coarse})[0]
        if v:
            hist = self.tone_hist.setdefault((d, a), [])
            if v['tone_amp'] is not None:
                hist.append(v['tone_amp'])
            rec['extra'].update(vib_tone_amp=v['tone_amp'], vib_alias_hz=v['alias_hz'], vib1x_rpm=v['vib_rpm'],
                                vib_tone_med=(statistics.median(hist[-TONE_HISTORY:])
                                              if len(hist) >= TONE_HISTORY // 2 else None))
            if v['p'] is not None:
                rec['extra']['vib1x_p'] = v['p']
        kurts = [f.get(k) for k in ('vib_kurtosis_x', 'vib_kurtosis_y', 'vib_kurtosis_z') if f.get(k) is not None]
        rec['ai_window'] = dict(vib_centroid=f.get('vib_spectral_centroid'), vib_kurt=max(kurts) if kurts else None)
        if self.base is not None:
            res = core.residual(rec, self.base, True)
            rec['fired'] = self.rules.fired(rec, res, self.base)
            rec['label'] = core.rule_label(rec['fired'])
            rec['residual'] = {k: v for k, v in res.items() if k not in ('_sid', '_pwm')}
            rec['scores'] = rule_scores(rec, res, self.base, self.rules)
        return rec

    # ---- raw-stream helpers --------------------------------------------------
    def sensor_faults(self):
        """Sensors (encoder excluded) with errors or no data in the last 3 s."""
        out = []
        if self.first_us is None or self.latest_us - self.first_us < 3_500_000:
            return out                         # a fresh stream (start / after a reset) has no history yet
        for k in (1, 2, 3, 4):
            # a sensor still arriving but late (UART congestion) is judged on its own newest 3 s, its lag is a
            # data-stream problem (quality), not a sensor fault; a silent sensor stops arriving -> fault
            arriving = self.latest_us - self.seen_at.get(k, -STALE_US - 1) <= STALE_US
            ref = min(self.latest_us, self.last_t[k]) if arriving and k in self.last_t else self.latest_us
            recent = [ok for t, ok in self.health[k] if t >= ref - 3_000_000]
            if not recent or sum(recent) < 0.5 * len(recent):
                out.append(k)
        return out

    def ntc_good(self):
        return [(t, temp) for t, temp, code in self.ntc if ntc_ok(temp, code)]

    def windows_stale(self):
        """True when the window builder has produced no 10 s window for WINDOW_STALE_US (ADXL gaps)."""
        if self.first_us is None or self.latest_us - self.first_us < 10_000_000 + WINDOW_STALE_US:
            return False
        return self.last_window_us is None or self.latest_us - self.last_window_us > WINDOW_STALE_US

    def quality(self):
        """Data-stream problems that blind part of the analysis (not motor anomalies): [(code, text)]."""
        out = []
        if self.adxl and self.latest_us - self.seen_at.get(1, -STALE_US - 1) <= STALE_US:   # ADXL still arriving
            ta = self.adxl[-1][0]
            q = [x for x in self.adxl_q if x[0] >= ta - 3_000_000]
            if len(q) >= 20:
                dts = [b[0] - a[0] for a, b in zip(q, q[1:])]
                med = statistics.median(dts)
                rate = 1e6 / med if med > 0 else 0.0
                gapf = sum(g for _, g in q) / len(q)
                if rate < ADXL_MIN_RATE_FRAC * ADXL_NOMINAL_HZ or gapf >= ADXL_GAP_FRAC:
                    out.append(('adxl_rate', 'ADXL %.0f Hz (normal ~%.0f), boşluklu örnek %%%.0f (kart ölçümü '
                                             'bekletiyor)' % (rate, ADXL_NOMINAL_HZ, 100 * gapf)))
            lag = self.latest_us - ta
            if lag >= ADXL_LAG_US:
                out.append(('adxl_lag', 'ADXL verisi %.1f s geriden geliyor' % (lag / 1e6)))
        if self.windows_stale():
            out.append(('windows', '10 s pencereler oluşmuyor: dengesizlik / gevşek montaj / enkoder kuralları ve '
                                   'titreşim spektrumu kapalı (aşırı yük ham akımdan izleniyor)'))
        return out

    def raw_vib_rms(self, span_us=2_000_000):
        ta = _anchor(self.adxl, self.latest_us)
        if ta is None:
            return None
        k = bisect_left(self.adxl, ta - span_us, key=_t)
        seg = self.adxl[k:]
        if len(seg) < 50:
            return None
        arr = np.array([s[2:5] for s in seg], dtype=float)
        return float(arr.std(axis=0).max())

    def fast_checks(self):
        """Window-independent named checks: [(label, score %, reason)]."""
        out = []
        T = self.latest_us
        ph = self.current_phase()
        fb = self.fast_base or {}
        tn = _anchor(self.ntc, T)
        recent_ntc = [(t, temp, code) for t, temp, code in self.ntc if tn is not None and t >= tn - 2_000_000]
        if recent_ntc and sum(not ntc_ok(temp, code) for _, temp, code in recent_ntc) > len(recent_ntc) / 2:
            t, temp, code = recent_ntc[-1]
            out.append(('ntc_fault', 100.0, 'NTC okuması imkânsız (%.1f °C, ADC kodu %s): kablo kopuk veya kısa '
                                            'devre' % (temp, code)))
        ti = _anchor(self.volt, T)
        last = [v for t, v in self.volt if ti is not None and t >= ti - 1_000_000]
        if last:                               # no INA data (I2C lock) -> no supply verdict, the watchdog reports it
            v = statistics.median(last)
            if v < 11.0:
                out.append(('supply', 100.0 * (12.68 - v) / (12.68 - 11.0), '12 V besleme %.2f V (eşik 11 V)' % v))
        settled = ph is not None and T - ph[1] >= SETTLE_US
        vb = (fb.get('vib') or {}).get(ph[0]) if ph else None
        rms = self.raw_vib_rms() if settled and vb else None
        if rms is not None and rms >= VIB_FAST_RATIO * vb and rms - vb >= VIB_FAST_MIN_COUNTS:
            out.append(('vibration', 100.0 * (rms / vb - 1) / (VIB_FAST_RATIO - 1),
                        'titreşim (ADXL, son 2 s) kalibrasyonun ×%.1f katı (eşik ×%.1f): dış sarsıntı/darbe '
                        'veya mekanik sorun' % (rms / vb, VIB_FAST_RATIO)))
        bme_now = None
        if self.bme and self.bme[-1][0] >= T - 3_000_000:
            bme_now = statistics.mean(x[1] for x in self.bme)
        if bme_now is not None and fb.get('bme') is not None:
            d = bme_now - fb['bme']
            if abs(d) >= AMBIENT_STEP_C:
                out.append(('ambient', 100.0 * abs(d) / AMBIENT_STEP_C,
                            'ortam sensörü (BME280) %.1f °C, kalibrasyondan %+.1f °C: dış ısı kaynağı veya sensör '
                            'arızası (eşik ±%.0f)' % (bme_now, d, AMBIENT_STEP_C)))
        good = self.ntc_good()
        if good and T - good[-1][0] > STALE_US:
            good = []
        if fb.get('ntc') is not None and len(good) >= 10:
            recent = [x for t, x in good if t >= good[-1][0] - 5_000_000]
            ntc = statistics.mean(recent) if recent else None
            amb = 0.0
            if bme_now is not None and fb.get('bme') is not None:
                amb = max(-AMBIENT_CORR_MAX_C, min(AMBIENT_CORR_MAX_C, bme_now - fb['bme']))
            slope = _slope(good)
            if ntc is not None:
                rise = ntc - fb['ntc']
                if slope is not None and slope >= NTC_RATE_C_MIN and rise >= 3.0:
                    out.append(('thermal_rate', 100.0 * slope / NTC_RATE_C_MIN,
                                'motor sıcaklığı dakikada %.0f °C artıyor (+%.1f °C; motorun kendi ısınması en fazla '
                                '~1 °C/dk): dış ısı kaynağı' % (slope, rise)))
                excess = rise - amb
                if excess >= 10.0:
                    out.append(('thermal', 100.0 * excess / 10.0,
                                'motor sıcaklığı %.1f °C, kalibrasyondan +%.1f °C (eşik +10, ortam düzeltmesi %+.1f)'
                                % (ntc, excess, amb)))
        ov = self.raw_overload(settled) if self.windows_stale() else None
        if ov:
            out.append(ov)
        return out

    def raw_overload(self, settled):
        """Overload rule on the raw INA226 stream, used only while no 10 s window is produced.

        Same thresholds as the window rule: current >= x1.15 with ripple >= x2 (rough), or current >=
        overload_b_ratio (smooth); 4 s median / MAD against the commissioning values of the duty."""
        fb = self.fast_base or {}
        ph = self.current_phase()
        ti = _anchor(self.ina, self.latest_us)
        if not settled or ph is None or ti is None or not fb.get('cur'):
            return None
        base_c, base_s = fb['cur'].get(ph[0]), (fb.get('cur_std') or {}).get(ph[0])
        k = bisect_left(self.ina, ti - 4_000_000, key=_t)
        seg = [c for _, c in self.ina[k:]]
        if not base_c or len(seg) < 25:
            return None
        med = statistics.median(seg)
        mad = 1.4826 * statistics.median(abs(c - med) for c in seg)
        ratio, sratio = med / base_c, (mad / base_s if base_s else 0.0)
        ob = getattr(self.rules, 'overload_b_ratio', 1.30)
        if (ratio >= 1.15 and sratio >= 2.0) or ratio >= ob:
            kind = 'pürüzsüz yük (akım ↑)' if ratio >= ob else 'pürüzlü yük (akım ↑ ve dalgalanma ↑)'
            return ('overload', 100.0 * (ratio - 1.0) / (ob - 1.0),
                    '%s: akım ×%.2f, dalgalanma ×%.1f (10 s pencere yok: ham akımdan)' % (kind, ratio, sratio))
        return None


def _slope(points, min_points=20, min_span_us=8_000_000):
    """Least-squares slope [unit/min] of (t_us, value) points."""
    if len(points) < min_points or points[-1][0] - points[0][0] < min_span_us:
        return None
    t0 = points[0][0]
    xs = np.array([(t - t0) / 6e7 for t, _ in points])
    ys = np.array([v for _, v in points])
    xm = xs - xs.mean()
    den = float((xm ** 2).sum())
    return float((xm * (ys - ys.mean())).sum() / den) if den > 0 else None


def _anchor(buf, T):
    """Newest timestamp of a sensor buffer, None when that sensor is STALE_US behind the stream."""
    if not buf:
        return None
    t = buf[-1][0]
    return t if T - t <= STALE_US else None


def fast_features(pipe):
    """The AI's raw-stream features, each over its own sensor's newest samples (missing channels left out)."""
    T = pipe.latest_us
    out = {}
    a = pipe.adxl
    ta = _anchor(a, T)
    if ta is not None:
        k2 = bisect_left(a, ta - 2_000_000, key=_t)
        if len(a) - k2 >= ADXL_MIN_2S:
            arr = np.array([s[2:5] for s in a[k2:]], dtype=float)
            std = arr.std(axis=0)
            out.update(adxl_rms_x=float(std[0]), adxl_rms_y=float(std[1]), adxl_rms_z=float(std[2]))
        k4 = bisect_left(a, ta - 4_000_000, key=_t)
        if len(a) - k4 >= ADXL_MIN_4S:
            mean = np.array([s[2:5] for s in a[k4:]], dtype=float).mean(axis=0)
            out.update(adxl_mean_x=float(mean[0]), adxl_mean_y=float(mean[1]), adxl_mean_z=float(mean[2]))
    i = pipe.ina
    ti = _anchor(i, T)
    if ti is not None:
        k1 = bisect_left(i, ti - 1_000_000, key=_t)
        if len(i) - k1 >= 5:
            out['cur_med'] = statistics.median(c for _, c in i[k1:])
        k2 = bisect_left(i, ti - 2_000_000, key=_t)
        if len(i) - k2 >= 12:
            seg = [c for _, c in i[k2:]]
            med = statistics.median(seg)
            out['cur_std'] = 1.4826 * statistics.median(abs(c - med) for c in seg)   # robust: single spikes ignored
        v = [x for t, x in pipe.volt if t >= ti - 1_000_000]
        if len(v) >= 5:
            out['volt'] = statistics.median(v)
    good = pipe.ntc_good()
    if good and T - good[-1][0] <= STALE_US:
        last = [x for t, x in good if t >= good[-1][0] - 3_000_000]
        if len(last) >= 5:
            out['ntc'] = statistics.mean(last)
        slope = _slope(good)
        if slope is not None:
            out['ntc_slope'] = slope
    bme = [x for x in pipe.bme if x[0] >= pipe.bme[-1][0] - 3_000_000] if pipe.bme and \
        T - pipe.bme[-1][0] <= STALE_US else []
    if bme:
        out['bme_t'] = statistics.mean(x[1] for x in bme)
        hs = [x[2] for x in bme if x[2] is not None]
        ps = [x[3] for x in bme if x[3] is not None]
        if hs:
            out['bme_h'] = statistics.mean(hs)
        if ps:
            out['bme_p'] = statistics.mean(ps)
    if pipe.use_encoder:
        e = pipe.enc
        te = _anchor(e, T)
        ke = bisect_left(e, (te if te is not None else T) - 2_000_000, key=_t)
        seg = e[ke:] if te is not None else []
        if len(seg) >= 10 and seg[-1][0] > seg[0][0]:
            out['enc_rpm'] = abs(seg[-1][1] - seg[0][1]) / ((seg[-1][0] - seg[0][0]) / 6e7) / 3960.0
    return out


# ---------------------------------------------------------------------------
# AI: normal-behaviour model
# ---------------------------------------------------------------------------
def quiet_adxl(center_d):
    """True when the commissioning ADXL RMS (max axis) sits at the quantisation floor."""
    rms = [untransform(n, center_d[n]) for n in ('adxl_rms_x', 'adxl_rms_y', 'adxl_rms_z') if n in center_d]
    return bool(rms) and max(rms) < QUIET_ADXL_COUNTS


class NormalModel:
    """Per-duty robust centre/scale of every AI feature; scale = commissioning noise (+) healthy drift prior.

    prior = dict(features={f: sigma_prior}, tau={f: threshold})  (hybrid_prior.json)
    """

    def __init__(self, prior=None):
        self.prior = prior or {}
        self.sigma_prior = self.prior.get('features') or {}
        tau = self.prior.get('tau')
        self.tau = tau if isinstance(tau, dict) else ({f: tau for f in AI_SPEC} if tau else None)
        self.center, self.scale, self.s_comm = {}, {}, {}

    def fit(self, rows_by_duty):
        for d, rows in rows_by_duty.items():
            c, sc, s = {}, {}, {}
            for name, spec in AI_SPEC.items():
                vals = [transform(name, r[name]) for r in rows if r.get(name) is not None]
                if len(vals) < 5:
                    continue
                med = statistics.median(vals)
                mad = 1.4826 * statistics.median(abs(x - med) for x in vals)
                c[name], s[name] = med, mad
            if quiet_adxl(c):
                for name in SHAPE_FEATURES:
                    c.pop(name, None)
                    s.pop(name, None)
            for name in c:
                sc[name] = max(AI_SPEC[name][1], math.sqrt(s[name] ** 2 + self.sigma_prior.get(name, 0.0) ** 2))
            self._quiet_floor(c, sc)
            self.center[d], self.scale[d], self.s_comm[d] = c, sc, s
        return self

    def _quiet_floor(self, c, sc):
        """An ADXL axis near its quantisation floor: a ratio means nothing (1.4 -> 2.8 counts is noise), so the
        threshold must also be an absolute rise of VIB_FAST_MIN_COUNTS (same as the fast vibration rule)."""
        if not self.tau:
            return
        for name in ('adxl_rms_x', 'adxl_rms_y', 'adxl_rms_z'):
            if name in c:
                raw = untransform(name, c[name])
                if raw < 2 * QUIET_ADXL_COUNTS:
                    need = math.log((raw + VIB_FAST_MIN_COUNTS) / max(raw, 1e-6)) / self.tau.get(name, TAU_MIN)
                    sc[name] = max(sc[name], need)

    def z(self, x, duty):
        c, sc = self.center.get(duty, {}), self.scale.get(duty, {})
        return {n: (transform(n, x[n]) - c[n]) / sc[n] for n in c if x.get(n) is not None}

    def ratio(self, name, z):
        tau = self.tau.get(name, TAU_MIN)
        if z < 0:
            tau *= NEGATIVE_FACTOR.get(name, 1.0)
        return abs(z) / tau

    def pct(self, zs):
        if not zs or not self.tau:
            return 0.0
        return 100.0 * max(self.ratio(n, v) for n, v in zs.items())

    def explain(self, zs, x, duty, n=3):
        out = []
        for name, z in sorted(zs.items(), key=lambda kv: -self.ratio(*kv) if self.tau else -abs(kv[1]))[:n]:
            _, _, _, show, unit, text = AI_SPEC[name]
            before = untransform(name, self.center[duty][name]) * show
            now = x[name] * show
            prec = 0 if abs(before) >= 1000 else (1 if abs(before) >= 10 else 2)
            pct = 100.0 * self.ratio(name, z) if self.tau else 0.0
            out.append(dict(feature=name, z=z, pct=pct, category=category(name, z),
                            text='%s: %.*f → %.*f %s (%+.0fσ, eşiğin %%%.0f)' % (text, prec, before, prec, now,
                                                                              unit, z, pct)))
        return out

    def state(self):
        return dict(center=self.center, scale=self.scale, s_comm=self.s_comm)

    def load(self, st):
        self.center = {int(k): v for k, v in st['center'].items()}
        self.s_comm = {int(k): v for k, v in st['s_comm'].items()}
        self.scale = {}
        for d, c in self.center.items():
            self.scale[d] = {n: max(AI_SPEC[n][1], math.sqrt(self.s_comm[d].get(n, 0.0) ** 2 +
                                                              self.sigma_prior.get(n, 0.0) ** 2)) for n in c}
            self._quiet_floor(c, self.scale[d])
        return self


def fit_prior(runs, quantile=0.999, margin=1.25, tau_min=TAU_MIN):
    """Learn the healthy drift and the alarm threshold of every feature from healthy runs.

    runs: [dict(center={d: {f: c}}, s_comm={d: {f: s}}, ticks=[(d, {f: transformed value})])]
          each = a commissioning followed by monitoring of the SAME, unchanged healthy motor.
    sigma_prior_f^2 = (1.4826 median |value - commissioning centre|)^2 - commissioning noise^2
    tau_f = max(tau_min, margin x the 99.9 % quantile of the 3-tick-persistent |z_f| on these runs)
    """
    res, scomm = defaultdict(list), defaultdict(list)
    for run in runs:
        for d, x in run['ticks']:
            c = run['center'].get(d, {})
            quiet = quiet_adxl(c)
            for f, v in x.items():
                if f in c and not (quiet and f in SHAPE_FEATURES):
                    res[f].append(v - c[f])
        for d, s in run['s_comm'].items():
            for f, v in s.items():
                scomm[f].append(v)
    sig = {}
    for f, spec in AI_SPEC.items():
        r = np.abs(np.array(res.get(f, [])))
        if len(r) < 50:
            sig[f] = 2 * spec[1]
            continue
        robust = 1.4826 * float(np.median(r))
        noise = float(np.median(np.square(scomm[f]))) if scomm.get(f) else 0.0
        sig[f] = math.sqrt(max(0.0, robust ** 2 - noise))
    pooled, run_max = defaultdict(list), []
    for run in runs:
        best, prev, last_d = {}, {}, None
        for d, x in run['ticks']:
            c, sc = run['center'].get(d, {}), run['s_comm'].get(d, {})
            quiet = quiet_adxl(c)
            if d != last_d:
                prev = {}
            last_d = d
            for f, v in x.items():
                if f not in c or (quiet and f in SHAPE_FEATURES):
                    continue
                z = (v - c[f]) / max(AI_SPEC[f][1], math.sqrt(sc.get(f, 0.0) ** 2 + sig[f] ** 2))
                z = max(z, 0.0) if f in NEGATIVE_FACTOR else abs(z)
                p = prev.setdefault(f, [])
                p.append(z)
                del p[:-AI_PERSIST_TICKS]
                if len(p) == AI_PERSIST_TICKS:
                    pooled[f].append(min(p))
                    best[f] = max(best.get(f, 0.0), min(p))
        run_max.append(best)
    tau = {f: (max(tau_min, margin * float(np.quantile(pooled[f], quantile))) if len(pooled.get(f, [])) >= 50
               else 2 * tau_min) for f in AI_SPEC}
    return dict(schema='hybrid-prior-v2', features=sig, tau=tau, run_max=run_max,
                ticks=sum(len(v) for v in pooled.values()))


# ---------------------------------------------------------------------------
# monitor: fusion of AI, fast rules, window rules, sensor watchdog
# ---------------------------------------------------------------------------
class Monitor:
    def __init__(self, rules, vs_model, prior=None, use_encoder=True, state=None, collect=False):
        self.rules, self.vs, self.prior = rules, vs_model, prior
        self.pipe = Pipeline(rules, vs_model, use_encoder)
        self.model = NormalModel(prior)
        self.monitoring = False
        self.comm_recs, self.comm_fast, self.comm_vib = [], defaultdict(list), defaultdict(list)
        self.collect = [] if collect else None
        self.counts = defaultdict(int)
        self.ai_count = 0
        self.env_count = 0                     # persistence of the duty-independent AI features (not reset)
        self.win_prev, self.win_active, self.win_single = None, None, None
        self.last_ai_window = None
        self.next_tick = None
        self.ready = False
        self.encoder_note = None
        self.problems = None
        if state:
            self.load_state(state)

    # ---- state ----------------------------------------------------------------
    def export_state(self):
        return dict(base=self.pipe.base, fast_base=self.pipe.fast_base, use_encoder=self.pipe.use_encoder,
                    model=self.model.state())

    def load_state(self, st):
        self.pipe.base = {int(k): v for k, v in st['base'].items()}
        fb = dict(st['fast_base'])
        for key in ('vib', 'cur', 'cur_std'):
            fb[key] = {int(k): v for k, v in (fb.get(key) or {}).items()}
        self.pipe.fast_base = fb
        self.pipe.use_encoder = st['use_encoder']
        self.model.load(st['model'])
        self.ready = True

    # ---- stream ---------------------------------------------------------------
    def begin_phase(self, duty, t_us, monitoring):
        self.pipe.begin_phase(duty, t_us)
        self.monitoring = monitoring
        self.ai_count = 0

    def push(self, s):
        recs = self.pipe.push(s)
        for rec in recs:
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

    def finish_commissioning(self):
        """Validate the commissioning, set baselines; returns a list of problems (empty = ok)."""
        recs = self.comm_recs
        problems = []
        for duty in (40, 60, 80):
            sub = [r for r in recs if r['pwm_percent'] == duty]
            volts = [r['features'].get('voltage_mean') or 0 for r in sub]
            amps = [r['features'].get('current_mean') or 0 for r in sub]
            if len(sub) < 5:
                problems.append('%%%d: yalnız %d pencere' % (duty, len(sub)))
            elif statistics.median(volts) < 11.0:
                problems.append('%%%d: 12 V yok (%.2f V)' % (duty, statistics.median(volts)))
            elif statistics.median(amps) < 0.015:
                problems.append('%%%d: motor akım çekmiyor (%.1f mA)' % (duty, 1000 * statistics.median(amps)))
            if len(self.comm_fast.get(duty, [])) < 10:
                problems.append('%%%d: AI için yetersiz örnek' % duty)
        if problems:
            return problems
        self.encoder_note = None
        if self.pipe.use_encoder:
            speeds = [r['features'].get('speed_rpm_mean') for r in recs
                      if r.get('speed_source') != 'virtual' and r['features'].get('speed_rpm_mean') is not None]
            if not speeds or statistics.median(speeds) < 5.0:
                self.encoder_note = 'enkoder sayım vermiyor (kırık/bağlı değil): titreşimden açı kullanılacak'
                self.pipe.use_encoder = False
                self.pipe.enc = []
                for r in recs:
                    r['features']['speed_rpm_mean'] = None
                    virtual_speed.apply_to_record(r, self.vs)
                for rows in self.comm_fast.values():
                    for x in rows:
                        x.pop('enc_rpm', None)
        self.pipe.base = core.baseline_stats({'commissioning': recs}, 'commissioning')
        temps = [r['features'].get('thermal_motor_mean') for r in recs]
        ambs = [r['features'].get('thermal_ambient_mean') for r in recs if r['features'].get('thermal_ambient_mean')
                is not None]
        temps = [x for x in temps if x is not None]
        curs = defaultdict(list)
        for r in recs:
            if r['features'].get('current_mean') is not None:
                curs[r['pwm_percent']].append(r['features']['current_mean'])
        ripple = {d: statistics.median(x['cur_std'] for x in rows if 'cur_std' in x)
                  for d, rows in self.comm_fast.items() if any('cur_std' in x for x in rows)}
        self.pipe.fast_base = dict(ntc=statistics.median(temps) if temps else None,
                                   bme=statistics.median(ambs) if ambs else None,
                                   vib={d: statistics.median(v) for d, v in self.comm_vib.items() if v},
                                   cur={d: statistics.median(v) for d, v in curs.items() if v},
                                   cur_std=ripple)
        self.model.fit(self.comm_fast)
        self.ready = True
        return []

    # ---- decision -------------------------------------------------------------
    def tick(self):
        pipe = self.pipe
        T = pipe.latest_us
        ph = pipe.current_phase()
        duty = ph[0] if ph else None
        settled = ph is not None and T - ph[1] >= SETTLE_US
        faults = pipe.sensor_faults()
        x = fast_features(pipe) if settled else {}
        if self.last_ai_window and T - self.last_ai_window[0] <= 4_000_000:
            x.update({k: v for k, v in self.last_ai_window[1].items() if v is not None})
        if not self.monitoring:
            if settled and duty is not None and not faults:
                self.comm_fast[duty].append(x)
                rms = pipe.raw_vib_rms()
                if rms is not None:
                    self.comm_vib[duty].append(rms)
            return None
        if not self.ready:
            return None
        if not settled:                        # speed change: only the duty-independent AI features are valid
            x = {k: v for k, v in fast_features(pipe).items() if k in ENV_FEATURES}
        named_now = {lab: (sc, reason) for lab, sc, reason in pipe.fast_checks()}
        if faults:
            names = ', '.join(SENSOR_NAMES[k] for k in faults)
            lock = sum(k in I2C_SENSORS for k in faults) >= 2
            named_now['sensor'] = (100.0, '%s hata veriyor / veri yok%s' % (
                names, ' -> I2C hattı kilitlenmiş olabilir' if lock else ''))
        active, suspect = {}, {}
        for lab in list(self.counts):
            if lab not in named_now:
                del self.counts[lab]
        for lab, val in named_now.items():
            self.counts[lab] += 1
            need = 1 if lab == 'sensor' else FAST_PERSIST_TICKS
            (active if self.counts[lab] >= need else suspect)[lab] = val
        if self.win_active and T - self.win_active[1] <= 4_500_000:
            lab, _, rec = self.win_active
            if lab not in active:
                sc = max(rec['scores'].values()) if rec.get('scores') else 100.0
                active[lab] = (sc, '; '.join(rule_reasons(rec, self.rules)))
        elif self.win_single and T - self.win_single[1] <= 2_500_000:
            suspect.setdefault(self.win_single[0], (100.0, ''))
        ai = None
        if duty in self.model.center:
            if settled and self.collect is not None:
                self.collect.append((duty, {n: transform(n, v) for n, v in x.items() if n in AI_SPEC}))
            if self.model.tau:
                zs = self.model.z(x, duty)
                pct = self.model.pct(zs)
                env = {n: v for n, v in zs.items() if n in ENV_FEATURES}
                env_over = self.model.pct(env) >= 100.0
                if settled:
                    self.ai_count = self.ai_count + 1 if pct >= 100.0 else 0
                self.env_count = self.env_count + 1 if env_over else 0
                full = settled and self.ai_count >= AI_PERSIST_TICKS
                over = sorted(((self.model.ratio(n, v), category(n, v), n) for n, v in zs.items()
                               if self.model.ratio(n, v) >= 1.0), reverse=True)
                if full:
                    cats = list(dict.fromkeys(c for _, c, _ in over))      # every category over its threshold
                elif self.env_count >= AI_PERSIST_TICKS:
                    cats = list(dict.fromkeys(c for _, c, n in over if n in ENV_FEATURES))
                else:
                    cats = []
                ai = dict(pct=pct, top=self.model.explain(zs, x, duty), active=bool(cats), categories=cats,
                          partial=not settled)
        else:
            self.ai_count = 0
            self.env_count = 0
        labels = sorted(active, key=PRIORITY.index)
        ai_labels = ['ai:' + c for c in ai['categories']] if ai and ai['active'] else []
        if labels or ai_labels:
            status = 'anomaly'
        elif suspect or (ai and ai['pct'] >= 100.0):
            status = 'suspect'
        else:
            status = 'normal'
        vb = (pipe.fast_base.get('vib') or {}).get(duty) if pipe.fast_base else None
        return dict(t_us=T, duty=duty, status=status, labels=labels, ai_labels=ai_labels, ai=ai,
                    quality=[[code, text] for code, text in pipe.quality()],
                    reasons={k: v[1] for k, v in active.items()}, suspect=sorted(suspect),
                    snapshot=dict(cur_ma=(x.get('cur_med') or 0) * 1000, volt=x.get('volt'), ntc=x.get('ntc'),
                                  bme=x.get('bme_t'), hum=x.get('bme_h'),
                                  vib=(max(x[k] for k in ('adxl_rms_x', 'adxl_rms_y', 'adxl_rms_z')) / vb
                                       if vb and 'adxl_rms_x' in x else None)))


def feed(monitor, samples, phases, monitoring, on_decision=None, walls=None):
    """Push samples (record order) into a Monitor, starting phases on time; returns the decisions.

    phases: [(duty, start_us, end_us[, monitoring])].  A 4th element overrides `monitoring` per phase; the
            first monitoring phase after commissioning phases calls finish_commissioning().
            Before the first and after the last phase the motor is stopped: a duty-0 phase is started so
            the spin-up / run-down samples are not taken for the commanded duty.
    A 0.5 s tick follows the sample clock.  walls: optional wall-clock labels aligned with samples.
    """
    out = []
    k = 0
    stopped = False

    def flag(ph):
        return ph[3] if len(ph) > 3 else monitoring

    if samples and phases and samples[0]['timestamp_us'] < phases[0][1]:
        monitor.begin_phase(0, samples[0]['timestamp_us'], flag(phases[0]))
    for i, s in enumerate(samples):
        t = s['timestamp_us']
        while k < len(phases) and t >= phases[k][1]:
            mflag = flag(phases[k])
            if mflag and not monitor.ready and monitor.comm_recs:
                monitor.problems = monitor.finish_commissioning()
            monitor.begin_phase(phases[k][0], phases[k][1], mflag)
            k += 1
        if k == len(phases) and not stopped and phases and t >= phases[-1][2]:
            monitor.begin_phase(0, phases[-1][2], flag(phases[-1]))
            stopped = True
        monitor.push(s)
        for dec in advance(monitor):
            if walls is not None:
                dec['wall'] = walls[i]
            out.append(dec)
            if on_decision:
                on_decision(dec)
    return out


def advance(monitor):
    """The 0.5 s ticks due after a push, on the stream clock (pipe.latest_us): a late sample (lagging ADXL)
    neither ticks nor rewinds; a start, a reset of the stream (new boot, earlier recording) or a gap without
    samples restarts the tick clock.  Yields every decision right after its tick.  Shared by the offline
    feed, the live tool and the app server, so all three tick alike."""
    t = monitor.pipe.latest_us
    if monitor.next_tick is None or t < monitor.next_tick - 10 * TICK_US or t > monitor.next_tick + 2_000_000:
        monitor.next_tick = t + TICK_US
    while t >= monitor.next_tick:
        monitor.next_tick += TICK_US
        dec = monitor.tick()
        if dec is not None:
            yield dec
