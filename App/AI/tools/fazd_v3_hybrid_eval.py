"""Train and evaluate the hybrid monitor (AI normal-behaviour model + physics rules).

Everything runs through hybrid.Monitor, the same code as the live console.

  1. Healthy pairs: two healthy recordings of the same boot (A = commissioning,
     B = monitoring a few minutes later) - the live situation.
  2. AI prior: healthy drift per feature + alarm threshold, learned on the pairs.
     Deployed prior -> App/AI/work/faz-d-v3/hybrid_prior.json (all pairs);
     evaluation: leave-one-pair-out (the pair under test is never in its prior,
     nor in the rule thresholds).
  3. Sensor anomaly matrix: each sensor-level anomaly injected into the raw
     samples of B (real recordings), every pair; clean B runs = false alarms.
  4. Real fault recordings (overload, imbalance) with a same-boot commissioning.
  5. Simulator: every synthetic day, commissioning = its first healthy session.
  6. The two live bench runs of 19 Nov 2026 (user-made anomalies), replayed.

    python3 -m App.AI.tools.fazd_v3_hybrid_eval [--jobs 8]
"""
import argparse
import json
import math
import random
import sqlite3
import statistics
import sys
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from App.AI import virtual_speed                                    # noqa: E402
from App.AI.fazd_v3 import core, hybrid                             # noqa: E402

DB = ROOT / 'App/Data/bench-history.sqlite'
RAW = ROOT / 'App/AI/work/faz-c-veri-v1/raw'
REGISTRY = ROOT / 'App/AI/work/faz-c-veri-v1/sessions.json'
VS = ROOT / 'App/AI/work/virtual-speed/model.json'
PRIOR = ROOT / 'App/AI/work/faz-d-v3/hybrid_prior.json'
OUT = ROOT / 'App/AI/work/faz-d-v3/hybrid_eval.json'
LIVE = ROOT / 'App/Data/live-v3'
GRACE_US = 12_000_000            # a detection may come this long after an event ends (10 s windows)
TAIL_US = 30_000_000             # alarms this long after an event are not counted as false alarms

VIB = {'vibration', 'ai:vibration', 'ai:vibration_shape', 'ai:orientation'}
THERM = {'thermal', 'thermal_rate', 'ai:thermal', 'ai:thermal_rate'}
OVER = {'overload', 'ai:overload', 'ai:current_ripple'}
AMB = {'ambient', 'ai:ambient', 'ai:humidity'}


# ---------------------------------------------------------------------------
# context (per process)
# ---------------------------------------------------------------------------
_C = {}


def ctx():
    if not _C:
        from App.AI.tools.fazd_v3_compare import load_real, residual_rows
        reg, by_sid = load_real()
        anyp = core.pairs(reg, 'any')
        _C.update(reg=reg, info={s['session_id']: s for s in reg}, anyp=anyp,
                  res=residual_rows(by_sid, reg, sorted(by_sid), anyp), vs=virtual_speed.load(VS),
                  device=json.loads(REGISTRY.read_text()).get('device') or hybrid.DEVICE)
    return _C


def rules_excluding(excl=()):
    c = ctx()
    rows = [r for t, cl, _, r in c['res'] if cl == 'healthy' and t not in excl and c['anyp'].get(t) not in excl]
    return core.RulesV2.fit(rows, use_order=True, use_loose=True, use_vib=True)


def session_samples(sid):
    c = ctx()
    s = c['info'][sid]
    con = sqlite3.connect('file:%s?mode=ro' % DB, uri=True)
    rows = con.execute('select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2 from samples '
                       'where device=? and boot=? and timestamp_us >= ? and timestamp_us <= ? order by record',
                       (c['device'], s['boot'], s['start_us'] - 2_000_000, s['end_us'] + 1_000_000)).fetchall()
    raw = json.loads((RAW / ('%s.json' % sid)).read_text())
    phases = [(p['duty_percent'], p['start_device_ms'] * 1000, p['end_device_ms'] * 1000) for p in raw['phases']]
    return [hybrid.sample_from_row(s['boot'], r) for r in rows], phases


def compact(decs):
    return [(d['t_us'], d['status'], d['labels'], d['ai_labels'], round(d['ai']['pct'], 1) if d['ai'] else None,
             d['ai']['top'][0]['text'] if d['ai'] and d['ai']['top'] else None, d.get('wall'),
             [d['reasons'][k] for k in d['labels'] if d['reasons'].get(k)][:1]) for d in decs]


# ---------------------------------------------------------------------------
# sensor anomaly injections (raw samples of B; return truth events)
# ---------------------------------------------------------------------------
def _ev(name, a, b, expected):
    return dict(name=name, start=int(a), end=int(b), expected=sorted(expected))


def _in(samples, sensor, a, b):
    for s in samples:
        if s['sensor'] == sensor and a <= s['timestamp_us'] < b and s['status'] == 0 and s['values']:
            yield s


def _last_before(samples, sensor, a):
    last = None
    for s in samples:
        if s['timestamp_us'] >= a:
            break
        if s['sensor'] == sensor and s['status'] == 0 and s['values']:
            last = s
    return dict(last['values']) if last else None


def inj_adxl_shake(samples, ph, rng):
    a = ph[0][1] + 20e6
    b = a + 15e6
    comps = [(rng.uniform(2, 8), rng.uniform(0, 6.3), rng.uniform(0.3, 1)) for _ in range(6)]
    for s in _in(samples, 1, a, b):
        ts = s['timestamp_us'] / 1e6
        for k, ax in enumerate(('x_raw', 'y_raw', 'z_raw')):
            d = sum(w * math.sin(2 * math.pi * f * ts + p + k) for f, p, w in comps) / 3
            s['values'][ax] = int(round(s['values'][ax] + 60 * d))
    return [_ev('ADXL: elle sallama 15 s', a, b, VIB)]


def inj_adxl_knock(samples, ph, rng):
    a = ph[1][1] + 20e6
    b = a + 15e6
    hits, t = [], a
    while t < b:
        hits.append((t, rng.uniform(0.4, 1) * 250))
        t += rng.uniform(0.6, 1.4) * 1e6
    for s in _in(samples, 1, a, b + 0.1e6):
        t = s['timestamp_us']
        e = sum(h * math.exp(-(t - t0) / 2e4) * math.cos(2 * math.pi * 23 * (t - t0) / 1e6)
                for t0, h in hits if 0 <= t - t0 < 1e5)
        for ax in ('x_raw', 'y_raw', 'z_raw'):
            s['values'][ax] = int(round(s['values'][ax] + e))
    return [_ev('ADXL: masaya vurma 15 s', a, b, VIB)]


def inj_adxl_tilt(samples, ph, rng):
    a = ph[2][1] + 20e6
    b = a + 20e6
    for s in _in(samples, 1, a, b):
        s['values']['x_raw'] += 40
        s['values']['z_raw'] -= 20
    return [_ev('ADXL: sensör eğildi / yer değiştirdi 20 s', a, b, {'ai:orientation'})]


def inj_adxl_frozen(samples, ph, rng):
    a = ph[1][1] + 20e6
    b = a + 20e6
    last = _last_before(samples, 1, a)
    for s in _in(samples, 1, a, b):
        s['values'] = dict(last)
    return [_ev('ADXL: sinyal dondu (sabit değer) 20 s', a, b, {'ai:vib_lost'})]


def inj_adxl_dropout(samples, ph, rng):
    a = ph[0][1] + 25e6
    b = a + 4e6
    for s in samples:
        if s['sensor'] == 1 and a <= s['timestamp_us'] < b:
            s['status'], s['values'] = -5, None
    return [_ev('ADXL: I2C hatası 4 s', a, b, {'sensor'})]


def inj_ina_overload(samples, ph, rng):
    a = ph[1][1] + 20e6
    b = a + 25e6
    x = 0.0
    for s in _in(samples, 2, a, b):
        x = 0.75 * x + math.sqrt(1 - 0.75 ** 2) * rng.gauss(0, 1)
        s['values']['current_a'] = s['values']['current_a'] * 1.25 + 0.002 * x
    return [_ev('INA226: pürüzlü aşırı yük (akım x1,25, dalgalanma ↑) 25 s', a, b, OVER)]


def inj_ina_smooth(samples, ph, rng):
    a = ph[2][1] + 20e6
    b = a + 25e6
    for s in _in(samples, 2, a, b):
        s['values']['current_a'] *= 1.4
    return [_ev('INA226: pürüzsüz aşırı yük (akım x1,4) 25 s', a, b, {'overload', 'ai:overload'})]


def inj_ina_sag(samples, ph, rng):
    a = ph[0][1] + 20e6
    b = a + 25e6
    for s in _in(samples, 2, a, b):
        s['values']['voltage_v'] -= 0.6
        s['values']['current_a'] *= 0.97
    return [_ev('INA226: zayıf adaptör (12 V -0,6 V, 11 V üstü) 25 s', a, b, {'ai:voltage', 'ai:current_low'})]


def inj_ina_supply_loss(samples, ph, rng):
    a = ph[1][1] + 25e6
    b = a + 10e6
    for s in _in(samples, 2, a, b):
        s['values']['voltage_v'], s['values']['current_a'] = 0.2, 0.0
    return [_ev('INA226: adaptör çekildi (12 V -> 0,2 V) 10 s', a, b, {'supply', 'ai:voltage', 'ai:current_low'})]


def inj_ina_frozen(samples, ph, rng):
    a = ph[2][1] + 20e6
    b = a + 20e6
    last = _last_before(samples, 2, a)
    for s in _in(samples, 2, a, b):
        s['values'] = dict(last)
    return [_ev('INA226: sinyal dondu 20 s', a, b, {'ai:current_frozen'})]


def inj_ina_spikes(samples, ph, rng):
    for s in samples:
        if s['sensor'] == 2 and s['status'] == 0 and s['values'] and rng.random() < 0.005:
            s['values']['current_a'] += rng.choice((-1, 1)) * 0.020
    return []                                            # negative control: no alarm expected


def _ntc_offset(samples, a, f):
    for s in samples:
        if s['sensor'] == 3 and s['status'] == 0 and s['values'] and s['timestamp_us'] >= a:
            s['values']['temperature_c'] += f((s['timestamp_us'] - a) / 1e6)


def lighter(t, rate=3.0, peak=36.0, hold=5.0, tau=20.0):
    ramp = peak / rate
    if t < ramp:
        return rate * t
    if t < ramp + hold:
        return peak
    return peak * math.exp(-(t - ramp - hold) / tau)


def inj_ntc_lighter(samples, ph, rng):
    a = ph[1][1] + 15e6
    _ntc_offset(samples, a, lighter)
    return [_ev('NTC: çakmak (+36 °C, 3 °C/s)', a, a + (12 + 5 + 20 * math.log(12)) * 1e6, THERM)]


def inj_ntc_slow(samples, ph, rng):
    a = ph[0][1] + 20e6
    _ntc_offset(samples, a, lambda t: min(12.0, t * 5.0 / 60.0))
    return [_ev('NTC: yavaş aşırı ısınma (5 °C/dk, +12 °C)', a, ph[-1][2], {'thermal', 'ai:thermal'})]


def inj_ntc_open(samples, ph, rng):
    a = ph[2][1] + 20e6
    b = a + 15e6
    for s in _in(samples, 3, a, b):
        s['values']['temperature_c'], s['values']['adc_code'] = -40.0, 4095
    return [_ev('NTC: kablo koptu (ADC 4095) 15 s', a, b, {'ntc_fault', 'ai:ntc_low', 'ai:thermal_rate'})]


def inj_bme_lighter(samples, ph, rng):
    a = ph[0][1] + 20e6
    for s in _in(samples, 4, a, 1 << 62):
        s['values']['temperature_c'] += lighter((s['timestamp_us'] - a) / 1e6, rate=4.0, peak=40.0, hold=0.0,
                                                tau=40.0)
    return [_ev('BME280: çakmak (+40 °C)', a, min(ph[-1][2], a + (10 + 40 * math.log(40 / 3)) * 1e6), AMB)]


def inj_bme_breath(samples, ph, rng):
    a = ph[1][1] + 20e6
    for s in _in(samples, 4, a, 1 << 62):
        t = (s['timestamp_us'] - a) / 1e6
        k = min(1.0, t / 2.0) * (math.exp(-(t - 2.0) / 15.0) if t > 2.0 else 1.0)
        s['values']['humidity_percent'] += 25.0 * k
        s['values']['temperature_c'] += 1.5 * k
    return [_ev('BME280: üfleme / nefes (nem +25 %RH)', a, a + (2 + 15 * math.log(25 / 3)) * 1e6,
                {'ai:humidity', 'ambient', 'ai:ambient'})]


def inj_bme_pressure(samples, ph, rng):
    a = ph[2][1] + 20e6
    b = a + 15e6
    for s in _in(samples, 4, a, b):
        s['values']['pressure_pa'] += 500
    return [_ev('BME280: basınç okuması sıçradı (+500 Pa) 15 s', a, b, {'ai:pressure'})]


def inj_enc_dead(samples, ph, rng):
    a = ph[1][1] + 20e6
    b = a + 20e6
    last = _last_before(samples, 5, a)
    if last is None:
        return None
    for s in _in(samples, 5, a, b):
        s['values'] = dict(last, rpm=0.0)
    return [_ev('Enkoder: sayım durdu 20 s', a, b, {'encoder', 'ai:speed'})]


def inj_i2c_lock_ntc(samples, ph, rng):
    a = ph[1][1] + 10e6
    for s in samples:
        if s['sensor'] in hybrid.I2C_SENSORS and s['timestamp_us'] >= a:
            s['status'], s['values'] = -7, None
    _ntc_offset(samples, a + 20e6, lighter)
    return [_ev('I2C kilitlendi (ADXL, INA226, BME280)', a, ph[-1][2], {'sensor'}),
            _ev('I2C kilitliyken NTC çakmak', a + 20e6, a + 20e6 + (12 + 5 + 20 * math.log(12)) * 1e6,
                {'thermal', 'thermal_rate'})]


INJECTIONS = dict(
    adxl_shake=inj_adxl_shake, adxl_knock=inj_adxl_knock, adxl_tilt=inj_adxl_tilt, adxl_frozen=inj_adxl_frozen,
    adxl_dropout=inj_adxl_dropout, ina_overload=inj_ina_overload, ina_smooth=inj_ina_smooth, ina_sag=inj_ina_sag,
    ina_supply_loss=inj_ina_supply_loss, ina_frozen=inj_ina_frozen, ina_spikes=inj_ina_spikes,
    ntc_lighter=inj_ntc_lighter, ntc_slow=inj_ntc_slow, ntc_open=inj_ntc_open, bme_lighter=inj_bme_lighter,
    bme_breath=inj_bme_breath, bme_pressure=inj_bme_pressure, enc_dead=inj_enc_dead,
    i2c_lock_ntc=inj_i2c_lock_ntc)


# ---------------------------------------------------------------------------
# workers
# ---------------------------------------------------------------------------
def commission(sid):
    c = ctx()
    mon = hybrid.Monitor(rules_excluding(), c['vs'], prior=None)
    samples, phases = session_samples(sid)
    hybrid.feed(mon, samples, phases, monitoring=False)
    problems = mon.finish_commissioning()
    return dict(sid=sid, state=None if problems else mon.export_state(), problems=problems,
                encoder_note=mon.encoder_note)


def monitor_run(task):
    c = ctx()
    rules = rules_excluding(task.get('excl', ()))
    mon = hybrid.Monitor(rules, c['vs'], prior=task.get('prior'), state=task['state'],
                         collect=task.get('collect', False))
    samples, phases = session_samples(task['b'])
    events = []
    inj = task.get('injection')
    if inj:
        events = INJECTIONS[inj](samples, phases, random.Random(zlib.crc32(('%s/%s' % (task['b'], inj)).encode())))
        if events is None:
            return None
    decs = hybrid.feed(mon, samples, phases, monitoring=True)
    return dict(kind=task['kind'], pair=task.get('pair'), a=task['a'], b=task['b'], injection=inj, events=events,
                decisions=compact(decs), collect=mon.collect, center=mon.model.center, s_comm=mon.model.s_comm,
                expected=task.get('expected'))


def synthetic_day(task):
    from App.AI.synthetic.motor_sim import Bench
    from App.AI.synthetic.scenarios import DAYS
    day = next(d for d in DAYS if d['day_id'] == task['day'])
    c = ctx()
    rules = rules_excluding()
    bench = Bench(day, day['seed'])
    enc = day['setup'] == 'S5'
    mon, comm_id, out = None, None, []
    for sess in day['sessions']:
        bench.idle(sess['idle_before_s'])
        samples, phases = bench.run(sess['phases'], sess['faults'], enc)
        if mon is None:
            m = hybrid.Monitor(rules, c['vs'], prior=task['prior'], use_encoder=enc)
            hybrid.feed(m, samples, phases, monitoring=False)
            problems = m.finish_commissioning()
            if problems:
                return dict(day=task['day'], problems=problems, results=[])
            mon, comm_id = m, sess['session_id']
            continue
        decs = hybrid.feed(mon, samples, phases, monitoring=True)
        out.append(dict(session=sess['session_id'], cls=sess['cls'], notes=sess['notes'],
                        decisions=compact(decs)))
    return dict(day=task['day'], setup=day['setup'], commissioning=comm_id, results=out)


def live_run(task):
    """Replay a live bench run (phases with monitoring flags) through the monitor."""
    c = ctx()
    con = sqlite3.connect('file:%s?mode=ro' % DB, uri=True)
    rows = con.execute('select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,received_utc_ns '
                       'from samples where device=? and boot=? and timestamp_us >= ? and timestamp_us <= ? '
                       'order by record', (c['device'], task['boot'], task['from_us'], task['to_us'])).fetchall()
    samples = [hybrid.sample_from_row(task['boot'], r) for r in rows]
    walls = [datetime.fromtimestamp(r[9] / 1e9).strftime('%H:%M:%S') for r in rows]
    mon = hybrid.Monitor(rules_excluding(), c['vs'], prior=task['prior'])
    decs = hybrid.feed(mon, samples, task['phases'], monitoring=False, walls=walls)
    return dict(name=task['name'], events=task['events'], problems=getattr(mon, 'problems', None),
                decisions=compact(decs))


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------
def labels_of(d, variant):
    named, ai = set(d[2]), set(d[3])
    return named | ai if variant == 'hybrid' else (named if variant == 'rules' else ai)


def score_run(run, variant='hybrid', t_key=0):
    decs = run['decisions']
    hits = [(d[t_key], labels_of(d, variant)) for d in decs if d[1] == 'anomaly' and labels_of(d, variant)]
    ev_out = []
    for ev in run['events']:
        exp = set(ev['expected'])
        lo, hi = ev['start'], ev['end'] + GRACE_US
        win = [(t, L) for t, L in hits if lo <= t <= hi]
        good = [t for t, L in win if L & exp]
        lab = Counter(x for _, L in win for x in L).most_common(3)
        ev_out.append(dict(name=ev['name'], detected=bool(win), correct=bool(good),
                           latency_s=round((min(good) - lo) / 1e6, 1) if good else None,
                           labels=[k for k, _ in lab]))

    def covered(t):
        return any(ev['start'] - 1_000_000 <= t <= ev['end'] + TAIL_US for ev in run['events'])
    fa = sorted(t for t, _ in hits if not covered(t))
    fa_labels = Counter(x for t, L in hits if not covered(t) for x in L)
    t0 = decs[0][0] if decs else 0
    detail = [(round((d[0] - t0) / 1e6, 1), sorted(labels_of(d, variant)), d[5]) for d in decs
              if d[1] == 'anomaly' and labels_of(d, variant) and not covered(d[0])]
    events = sum(1 for i, t in enumerate(fa) if i == 0 or t - fa[i - 1] > 1_500_000)
    covered_s = sum(1 for d in decs if not covered(d[t_key])) * hybrid.TICK_US / 1e6
    return dict(events=ev_out, fa_events=events, fa_ticks=len(fa), clean_s=covered_s,
                fa_labels=dict(fa_labels.most_common(5)), fa_detail=detail)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def healthy_pairs(changed=False):
    """(A, B) healthy recordings of the same boot and setup, A the latest healthy one before B.

    changed=False: nothing else was recorded between A and B (an unchanged motor - training / false alarms).
    changed=True:  a fault experiment happened in between (mount / mechanics may have shifted).
    """
    c = ctx()
    order = [s['session_id'] for s in c['reg']]
    out = []
    for i, b in enumerate(order):
        sb = c['info'][b]
        if sb['class'] != 'healthy':
            continue
        same = [a for a in order[:i] if c['info'][a]['boot'] == sb['boot']]
        prev = [a for a in same if c['info'][a]['class'] == 'healthy']
        if not prev or not (RAW / ('%s.json' % prev[-1])).exists() or not (RAW / ('%s.json' % b)).exists():
            continue
        a = prev[-1]
        if core.setup_id(c['info'][a]) != core.setup_id(sb):
            continue                                     # re-mounted between the recordings
        between = order[order.index(a) + 1:i]
        if bool(between) == changed:
            out.append((a, b))
    return out


FAULT_RUNS = (('imbalance-04-pre', 'imbalance-04', 'imbalance', True), ('imbalance-06-pre', 'imbalance-06',
              'imbalance', True), ('imbalance-05-post', 'imbalance-05', 'imbalance', False),
              ('healthy-11', 'overload-01', 'overload', True), ('overload-02-post', 'overload-04', 'overload', True),
              ('healthy-12', 'overload-02', 'overload', True))
FAULT_EXPECTED = dict(imbalance={'imbalance'}, overload=OVER)
SYN_EXPECTED = dict(overload=OVER, imbalance={'imbalance'}, supply={'supply', 'ai:voltage', 'ai:current_low'},
                    thermal={'thermal', 'thermal_rate', 'ai:thermal'}, encoder={'encoder', 'ai:speed'},
                    loose_mount={'loose_mount'} | VIB)


def live_tasks(prior):
    tasks = []
    run2 = LIVE / '20261119-210554' / 'session.json'
    if run2.exists():
        meta = json.loads(run2.read_text())
        boot = meta['boots'][-1]['boot']
        ph = [p for p in meta['phases'] if p['boot'] == boot]
        phases = [(p['duty'], p['start_us'], (ph[i + 1]['start_us'] if i + 1 < len(ph) else p['start_us'] + 45_000_000),
                   p['monitoring']) for i, p in enumerate(ph)]
        tasks.append(dict(name='Canlı test 2 (21:05)', boot=boot, prior=prior, phases=phases,
                          from_us=ph[0]['start_us'] - 2_000_000, to_us=phases[-1][2] + 2_000_000, events=[
                              ('sallama 1', '21:09:50', '21:10:24', sorted(VIB)),
                              ('BME280 çakmak 1', '21:10:23', '21:11:15', sorted(AMB)),
                              ('NTC çakmak', '21:11:13', '21:11:50', sorted(THERM)),
                              ('mile bastırma + sallama', '21:11:57', '21:12:35', sorted(OVER | VIB)),
                              ('BME280 çakmak 2', '21:12:44', '21:14:40', sorted(AMB)),
                              ('sallama 3', '21:14:22', '21:14:40', sorted(VIB))]))
    run1 = LIVE / '20261119-205209' / 'windows.jsonl'
    if run1.exists():
        win = [json.loads(line) for line in run1.open()]
        boot = 503480085
        phases, prev = [], None
        for w in win:
            key = (w['pwm_percent'], w['monitoring'])
            if key != prev:
                phases.append([w['pwm_percent'], w['start_us'] - 3_000_000, None, w['monitoring']])
                prev = key
        mon_start = next(p[1] for p in phases if p[3])
        phases = [p for p in phases if not p[3]]
        cycle = [40, 60, 80, 60, 40, 80]
        for i in range(7):
            phases.append([cycle[i % 6], mon_start + i * 45_000_000, None, True])
        for i, p in enumerate(phases):
            p[2] = phases[i + 1][1] if i + 1 < len(phases) else p[1] + 45_000_000
        tasks.append(dict(name='Canlı test 1 (20:52)', boot=boot, prior=prior, phases=[tuple(p) for p in phases],
                          from_us=phases[0][1] - 2_000_000, to_us=phases[-1][2], events=[
                              ('I2C kilitlendi', '20:54:35', '20:59:00', ['sensor']),
                              ('NTC çakmak (I2C kilitliyken)', '20:55:25', '20:56:15', sorted(THERM))]))
    return tasks


def score_live(run):
    hits = [(d[6], set(d[2]) | set(d[3]), d) for d in run['decisions'] if d[1] == 'anomaly' and d[6]]
    out = []
    for name, a, b, exp in run['events']:
        good = [w for w, L, _ in hits if a <= w <= b and L & set(exp)]
        anyw = [L for w, L, _ in hits if a <= w <= b]
        out.append(dict(name=name, window='%s-%s' % (a, b), detected=bool(anyw), correct=bool(good),
                        first=min(good) if good else None,
                        labels=[k for k, _ in Counter(x for L in anyw for x in L).most_common(3)]))

    def covered(w):
        return any(a <= w <= b for _, a, b, _ in run['events'])
    fa = [(w, sorted(L)) for w, L, _ in hits if not covered(w)]
    return dict(events=out, fa=fa[:20], fa_ticks=len(fa))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--jobs', type=int, default=8)
    p.add_argument('--skip-synthetic', action='store_true')
    a = p.parse_args()
    t0 = time.time()
    pairs = healthy_pairs()
    changed = healthy_pairs(changed=True)
    print('healthy pairs:', pairs, '\nafter an experiment:', changed, flush=True)
    a_ids = sorted({x for x, _ in pairs + changed} | {x for x, _, _, _ in FAULT_RUNS})
    with ProcessPoolExecutor(a.jobs) as pool:
        comm = {r['sid']: r for r in pool.map(commission, a_ids)}
        for sid, r in comm.items():
            if r['problems']:
                print('  commissioning problem', sid, r['problems'])
        print('commissioning done (%.0f s)' % (time.time() - t0), flush=True)
        tasks = [dict(kind='collect', pair=(x, y), a=x, b=y, state=comm[x]['state'], collect=True,
                      excl=(x, y)) for x, y in pairs if comm[x]['state']]
        collected = [r for r in pool.map(monitor_run, tasks) if r]
        runs_by_pair = {tuple(r['pair']): dict(center=r['center'], s_comm=r['s_comm'], ticks=r['collect'])
                        for r in collected}
        prior = hybrid.fit_prior(list(runs_by_pair.values()))
        prior.update(pairs=[list(k) for k in runs_by_pair], trained_utc=datetime.now(timezone.utc).isoformat(
            timespec='seconds'))
        PRIOR.write_text(json.dumps(prior, indent=1) + '\n')
        print('prior: tau %s; %d ticks; saved %s (%.0f s)' % (
            {k: round(v, 1) for k, v in prior['tau'].items()}, prior['ticks'], PRIOR.relative_to(ROOT),
            time.time() - t0), flush=True)
        loso = {k: hybrid.fit_prior([v for kk, v in runs_by_pair.items() if kk != k]) for k in runs_by_pair}
        tasks = []
        for (x, y) in runs_by_pair:
            for inj in [None] + list(INJECTIONS):
                tasks.append(dict(kind='pair', pair=(x, y), a=x, b=y, state=comm[x]['state'], prior=loso[(x, y)],
                                  excl=(x, y), injection=inj))
        for x, y in changed:
            if comm[x]['state']:
                tasks.append(dict(kind='changed', pair=(x, y), a=x, b=y, state=comm[x]['state'], prior=prior,
                                  excl=(x, y)))
        for x, y, cls, causal in FAULT_RUNS:
            if comm[x]['state']:
                tasks.append(dict(kind='fault', a=x, b=y, state=comm[x]['state'], prior=prior, excl=(x,),
                                  expected=dict(cls=cls, causal=causal)))
        futures = [pool.submit(monitor_run, t) for t in tasks]
        syn_f = []
        if not a.skip_synthetic:
            from App.AI.synthetic.scenarios import DAYS
            syn_f = [pool.submit(synthetic_day, dict(day=d['day_id'], prior=prior)) for d in DAYS]
        live_f = [pool.submit(live_run, t) for t in live_tasks(prior)]
        results = [f.result() for f in futures]
        results = [r for r in results if r]
        print('real runs done (%.0f s)' % (time.time() - t0), flush=True)
        synthetic = [f.result() for f in syn_f]
        live = [f.result() for f in live_f]
    report = build_report(prior, loso, results, synthetic, live, pairs)
    OUT.write_text(json.dumps(report, indent=1, default=float) + '\n')
    print_report(report)
    print('saved %s (%.0f s)' % (OUT.relative_to(ROOT), time.time() - t0))


def build_report(prior, loso, results, synthetic, live, pairs):
    rep = dict(schema='fazd-v3-hybrid-eval-v2', generated_utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
               prior=dict(tau=prior['tau'], features=prior['features'], run_max=prior['run_max'],
                          loso_tau={'%s>%s' % k: v['tau'] for k, v in loso.items()}),
               pairs=[list(p) for p in pairs])
    rep['changed'] = []
    for r in results:
        if r['kind'] == 'changed':
            lab = Counter(x for d in r['decisions'] if d[1] == 'anomaly' for x in set(d[2]) | set(d[3]))
            tops = Counter(d[5].split(':')[0] for d in r['decisions'] if d[1] == 'anomaly' and d[5])
            rep['changed'].append(dict(pair='%s>%s' % (r['a'], r['b']), anomaly_ticks=sum(
                1 for d in r['decisions'] if d[1] == 'anomaly'), ticks=len(r['decisions']), labels=lab.most_common(4),
                ai_top=tops.most_common(3)))
    variants = ('hybrid', 'rules', 'ai')
    matrix = defaultdict(lambda: {v: [] for v in variants})
    fa = {v: dict(events=0, seconds=0.0, labels=Counter()) for v in variants}
    clean_fa = {v: dict(events=0, seconds=0.0, labels=Counter()) for v in variants}
    examples = {}
    for r in results:
        if r['kind'] != 'pair':
            continue
        for v in variants:
            sc = score_run(r, v)
            fa[v]['events'] += sc['fa_events']
            fa[v]['seconds'] += sc['clean_s']
            fa[v]['labels'].update(sc['fa_labels'])
            if r['injection'] is None:
                clean_fa[v]['events'] += sc['fa_events']
                clean_fa[v]['seconds'] += sc['clean_s']
                clean_fa[v]['labels'].update(sc['fa_labels'])
            for e in sc['events']:
                matrix[e['name']][v].append(e)
        sc = score_run(r, 'hybrid')
        for e, ev in zip(sc['events'], r['events']):
            if e['correct'] and e['name'] not in examples:
                d = next(d for d in r['decisions'] if d[1] == 'anomaly' and ev['start'] <= d[0] and
                         (set(d[2]) | set(d[3])) & set(ev['expected']))
                examples[e['name']] = dict(pair='%s>%s' % (r['a'], r['b']), labels=d[2] + d[3], ai_pct=d[4],
                                           ai_top=d[5], reason=d[7])
    rep['matrix'] = {}
    for name, per in matrix.items():
        row = {}
        for v, evs in per.items():
            n = len(evs)
            lat = [e['latency_s'] for e in evs if e['latency_s'] is not None]
            row[v] = dict(n=n, detected=sum(e['detected'] for e in evs), correct=sum(e['correct'] for e in evs),
                          latency_median_s=statistics.median(lat) if lat else None,
                          labels=Counter(x for e in evs for x in e['labels']).most_common(4))
        rep['matrix'][name] = row
    rep['examples'] = examples
    for name, d in (('false_alarms_all', fa), ('false_alarms_clean', clean_fa)):
        rep[name] = {v: dict(events=x['events'], hours=x['seconds'] / 3600, per_hour=x['events'] / max(
            x['seconds'] / 3600, 1e-9), labels=dict(x['labels'].most_common(6))) for v, x in d.items()}
    # documented real sensor glitches of the recordings (registry quality notes): an alarm there is a true one
    c = ctx()
    glitch = {sid: ('ai:speed', 'encoder') for sid, s_ in c['info'].items()
              if 'encoder dropout' in str((s_.get('setup') or {}).get('quality', ''))}
    rep['documented_glitches'] = {k: list(v) for k, v in glitch.items()}
    real_fa = {v: [0, 0.0] for v in variants}
    for r in results:
        if r['kind'] != 'pair' or r['injection'] is not None:
            continue
        for v in variants:
            sc = score_run(r, v)
            keep = [d for d in sc['fa_detail'] if not (r['b'] in glitch and set(d[1]) <= set(glitch[r['b']]))]
            real_fa[v][0] += sum(1 for i, d in enumerate(keep) if i == 0 or d[0] - keep[i - 1][0] > 1.5)
            real_fa[v][1] += sc['clean_s']
    rep['false_alarms_clean_excl_documented'] = {v: dict(events=x[0], hours=x[1] / 3600,
                                                         per_hour=x[0] / max(x[1] / 3600, 1e-9))
                                                 for v, x in real_fa.items()}
    rep['fa_runs'] = []
    for r in results:
        if r['kind'] == 'pair':
            sc = score_run(r, 'hybrid')
            if sc['fa_events']:
                rep['fa_runs'].append(dict(pair='%s>%s' % (r['a'], r['b']), injection=r['injection'],
                                           events=sc['fa_events'], first=sc['fa_detail'][:3]))
    rep['clean_runs'] = [dict(pair='%s>%s' % (r['a'], r['b']), **{v: score_run(r, v)['fa_events'] for v in variants})
                         for r in results if r['kind'] == 'pair' and r['injection'] is None]
    faults = []
    for r in results:
        if r['kind'] != 'fault':
            continue
        exp = FAULT_EXPECTED[r['expected']['cls']]
        start = r['decisions'][0][0] if r['decisions'] else 0
        row = dict(session=r['b'], baseline=r['a'], cls=r['expected']['cls'], causal=r['expected']['causal'])
        for v in variants:
            good = [d for d in r['decisions'] if d[1] == 'anomaly' and labels_of(d, v) & exp]
            anyl = Counter(x for d in r['decisions'] if d[1] == 'anomaly' for x in labels_of(d, v))
            row[v] = dict(detected=bool(good), first_s=round((good[0][0] - start) / 1e6, 1) if good else None,
                          labels=anyl.most_common(3))
        faults.append(row)
    rep['faults'] = faults
    syn = defaultdict(lambda: {v: [0, 0] for v in variants})
    syn_rows, syn_fa = [], {v: [0, 0.0] for v in variants}
    for day in synthetic:
        for res in day.get('results', []):
            cls = res['cls']
            name = res['session']
            cond = name.startswith('syn-d10-')
            row = dict(session=name, cls=cls, condition=cond, notes=res['notes'])
            for v in variants:
                labs = Counter(x for d in res['decisions'] if d[1] == 'anomaly' for x in labels_of(d, v))
                if cls == 'healthy':
                    ok = not labs
                    ev = sum(1 for i, d in enumerate(res['decisions']) if d[1] == 'anomaly' and labels_of(d, v) and
                             (i == 0 or res['decisions'][i - 1][1] != 'anomaly'))
                    if not cond:
                        syn_fa[v][0] += ev
                        syn_fa[v][1] += len(res['decisions']) * hybrid.TICK_US / 3.6e9
                else:
                    ok = bool(set(labs) & SYN_EXPECTED[cls])
                key = 'condition' if cond else cls
                syn[key][v][0] += ok
                syn[key][v][1] += 1
                row[v] = dict(ok=ok, labels=labs.most_common(3))
            syn_rows.append(row)
    rep['synthetic'] = dict(by_class={k: {v: dict(ok=x[0], n=x[1]) for v, x in d.items()} for k, d in syn.items()},
                            fa_per_hour={v: x[0] / max(x[1], 1e-9) for v, x in syn_fa.items()},
                            fa_hours=syn_fa['hybrid'][1], sessions=syn_rows,
                            problems={d['day']: d['problems'] for d in synthetic if d.get('problems')})
    rep['live'] = [dict(name=r['name'], problems=r['problems'], **score_live(r)) for r in live]
    return rep


def print_report(rep):
    v3 = ('hybrid', 'rules', 'ai')
    print('\n=== AI prior: tau per feature %s' % {k: round(v, 1) for k, v in rep['prior']['tau'].items()})
    print('\n=== SENSOR ANOMALY MATRIX (real recordings, injected; detected-correct / n; hybrid | rules | AI)')
    for name, row in rep['matrix'].items():
        print('  %-58s %s   lat %s s   %s' % (name[:58], ' | '.join('%d/%d' % (row[v]['correct'], row[v]['n']) for v in v3),
                                            row['hybrid']['latency_median_s'], [k for k, _ in row['hybrid']['labels']]))
    for name in ('false_alarms_clean', 'false_alarms_clean_excl_documented', 'false_alarms_all'):
        print('\n=== %s' % name)
        for v in v3:
            x = rep[name][v]
            print('  %-7s %d events / %.2f h = %.2f per hour   %s' % (v, x['events'], x['hours'], x['per_hour'],
                                                                     x.get('labels', '')))
    print('  clean runs:', rep['clean_runs'])
    print('  runs with false alarms (hybrid): pair / injection / events / first ticks (t from B start, labels, AI top)')
    for x in rep['fa_runs']:
        print('    %-32s %-16s %d  %s' % (x['pair'], x['injection'], x['events'], x['first'][:2]))
    print('\n=== HEALTHY PAIRS WITH AN EXPERIMENT IN BETWEEN (condition may have changed)')
    for r in rep['changed']:
        print('  %-36s anomaly %d/%d ticks %s  AI top %s' % (r['pair'], r['anomaly_ticks'], r['ticks'], r['labels'],
                                                            r['ai_top']))
    print('\n=== REAL FAULTS')
    for f in rep['faults']:
        print('  %-14s (%s, baseline %s%s)  ' % (f['session'], f['cls'], f['baseline'], '' if f['causal'] else ' SONRA') +
              '  '.join('%s:%s@%s' % (v, 'OK' if f[v]['detected'] else '--', f[v]['first_s']) for v in v3),
              f['hybrid']['labels'])
    print('\n=== SYNTHETIC (simulator)')
    for k, d in rep['synthetic']['by_class'].items():
        print('  %-12s ' % k + '  '.join('%s %d/%d' % (v, d[v]['ok'], d[v]['n']) for v in v3))
    print('  healthy FA per hour:', {k: round(v, 2) for k, v in rep['synthetic']['fa_per_hour'].items()},
          'over %.2f h' % rep['synthetic']['fa_hours'])
    for s in rep['synthetic']['sessions']:
        if not s['hybrid']['ok'] or s['condition']:
            print('   ', s['session'], s['cls'], 'hybrid', s['hybrid']['labels'], 'rules', s['rules']['labels'])
    print('\n=== LIVE BENCH RUNS (user-made anomalies)')
    for r in rep['live']:
        print(' ', r['name'], 'problems', r['problems'])
        for e in r['events']:
            print('    %-30s %s  %s first %s %s' % (e['name'], e['window'], 'OK' if e['correct'] else (
                'yanlış ad' if e['detected'] else 'KAÇTI'), e['first'], e['labels']))
        print('    false-alarm ticks outside the events:', r['fa_ticks'], r['fa'][:6])


if __name__ == '__main__':
    main()
