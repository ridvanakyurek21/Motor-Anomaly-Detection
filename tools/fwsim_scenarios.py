"""Recorded fault sessions played live through the REAL firmware (fwsim) -> UART -> App.Server RealWorker -> v3.1.

For each pair (calibration session a, test session b): calibration state from a (as the evaluation's commissioning),
the virtual board plays b at each recorded 40/60/80 % segment, the server drives the motor exactly as the app does
and the live decisions are collected.  Reports per scenario: first red decision with an expected label, wrong red
labels, data-stream warnings.  Simulated replay of real recordings - not a new accuracy figure.

  PYTHONPATH=. Backend/.venv/bin/python -W ignore tools/fwsim_scenarios.py [--seconds 150] [pair-name ...]
"""
import argparse
import json
import os
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'Tests/Application')]
sys.setswitchinterval(0.001)

from App.Server import core, device                      # noqa: E402
from tools.board_emulator import RemoteBoard, load_scenario   # noqa: E402

OVER = {'overload', 'possible_overload', 'ai:current'}
PAIRS = [  # name, calibration, played, expected red labels (None = healthy: no red expected)
    ('overload-01', 'healthy-11', 'overload-01', OVER),
    ('overload-02', 'healthy-12', 'overload-02', OVER),
    ('overload-04', 'overload-02-post', 'overload-04', OVER),
    ('imbalance-04', 'imbalance-04-pre', 'imbalance-04', {'imbalance'}),
    ('imbalance-05', 'imbalance-05-post', 'imbalance-05', {'imbalance'}),
    ('imbalance-06', 'imbalance-06-pre', 'imbalance-06', {'imbalance'}),
    ('healthy-11', 'healthy-11', 'healthy-11', None),
    ('healthy-12', 'healthy-12', 'healthy-12', None),
]


def wait(cond, timeout, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


def run_pair(name, cal_sid, sid, expected, seconds, sequence=False):
    from App.AI.tools import fazd_v3_hybrid_eval as E
    tmp = tempfile.mkdtemp(prefix='fwsc-')
    cal = os.path.join(tmp, 'cal.json')
    st = E.commission(cal_sid)
    if st['state'] is None:
        return dict(name=name, error='calibration invalid: %s' % st['problems'])
    json.dump(dict(saved='test ' + cal_sid, state=st['state']), open(cal, 'w'), default=float)
    duties = sorted(load_scenario(sid))
    log0 = BOARD_LOG.stat().st_size if BOARD_LOG.exists() else 0
    board = RemoteBoard(sid, engine='fwsim')
    live = core.Live()
    control = core.Control(os.path.join(tmp, 'pin.json'), pin='2468')
    token = control.login('2468')[0]
    worker = device.RealWorker(live, control, port=board.port, db=os.path.join(tmp, 'live.sqlite'),
                               calibration_file=cal, board_reset=board.reboot)
    worker.start()
    alive = [True]

    def keep():
        while alive[0]:
            control.check(token)
            time.sleep(0.5)
    threading.Thread(target=keep, daemon=True).start()
    out = dict(name=name, cal=cal_sid, played=sid, duties={})
    try:
        if not wait(lambda: worker.motor['state'] == 'ready', 90):
            out['error'] = 'not ready: %s' % worker.message
            return out
        seq_t0 = time.time()
        for d in duties:
            if sequence:                                 # as the recording: 40 -> 60 -> 80 without stopping
                seconds = 60.0
            ok, msg = worker.submit('speed', d, owner=token)[:2]
            if not ok:
                out['duties'][d] = dict(error=msg)
                continue
            t0, ticks = time.time(), Counter()
            first_ok, wrong, quality = None, Counter(), Counter()
            last = None
            while time.time() - t0 < seconds:
                time.sleep(0.25)
                dec = worker.dec
                if dec is None or dec is last:
                    continue
                last = dec
                ticks[dec['status']] += 1
                labs = set(dec['labels']) | set(dec['ai_labels'])
                out.setdefault('timeline', []).append((round(time.time() - seq_t0, 2), d, dec['status'],
                                                       sorted(labs)))
                for q in dec.get('quality') or []:
                    quality[q[0]] += 1
                if dec['status'] == 'anomaly':
                    if expected and labs & expected:
                        if first_ok is None:
                            first_ok = round(time.time() - t0, 1)
                    else:
                        wrong.update(labs or {'?'})
            out['duties'][d] = dict(ticks=dict(ticks), first_expected_s=first_ok, wrong_red=dict(wrong),
                                    quality=dict(quality), state=worker.motor['state'], message=worker.message)
            print('  %s %%%d: %s' % (name, d, json.dumps(out['duties'][d], ensure_ascii=False)), flush=True)
            if not sequence:
                worker.submit('stop', owner=token)
                wait(lambda: worker.motor['duty'] == 0, 10)
                time.sleep(3)
        fs = board.state()
        out['board'] = {k: fs.get(k) for k in ('faults', 'resets', 'retransmits', 'invalid_frames', 'fast_pauses')}
        t1 = time.time()
        board.sim('devstats')
        time.sleep(0.5)
        dev = [x for t, x in list(board.reports) if t >= t1 and x.startswith('DEV')]
        if dev:
            out['board']['adxl_feed_skips'] = int(dev[-1].split('skips=')[1].split()[0])
        out['board']['sim_ticks_lost_pct'] = sim_ticks_lost(log0)
    finally:
        alive[0] = False
        worker.submit('estop')
        time.sleep(0.5)
        worker.shutdown()
        worker.join(5)
        board.close()
    return out


def offline(cal_sid, sid, expected):
    """The same pair through the offline evaluation path (session fed directly into the v3.1 monitor)."""
    from App.AI.tools import fazd_v3_hybrid_eval as E
    from App.AI.fazd_v3 import v31, hybrid
    import App.AI.tools.fazd_v3_live as L
    from App.AI import virtual_speed
    st = E.commission(cal_sid)['state']
    prior = json.loads((ROOT / 'App/AI/work/faz-d-v3/hybrid_prior.json').read_text())
    mon = v31.make_monitor('v31', L.fit_rules(), virtual_speed.load(device.VS), prior, use_encoder=False, state=st)
    samples, phases = E.session_samples(sid)
    decs = hybrid.feed(mon, samples, phases, monitoring=True)
    t0 = phases[0][1]
    first = None
    stat = Counter(d['status'] for d in decs if d)
    for d in decs:
        if d and d['status'] == 'anomaly' and expected and (set(d['labels']) | set(d['ai_labels'])) & expected:
            first = d
            break
    keys = [k for k in (first or {}) if 'us' in k or k == 't']
    return dict(ticks=dict(stat), first_expected=None if first is None else {k: first[k] for k in keys},
                t0_us=t0)


BOARD_LOG = ROOT / 'App/Data/fwsim/server-board.log'
MAX_TICKS_LOST_PCT = 1.0


def sim_ticks_lost(offset):
    """Worst share of SysTicks the simulator could not deliver on time (its periodic stats lines in the board
    log since `offset`).  The simulated MCU runs on the host's wall clock: a host overloaded by other work starves
    it, and then UART DMA / task deadlines fail in ways a real STM32 never shows (a dedicated CPU)."""
    worst = 0.0
    try:
        with open(BOARD_LOG, 'rb') as f:
            f.seek(offset)
            for line in f.read().decode('utf-8', 'replace').splitlines():
                if '[FWSIM] stats' in line and ' ticks=' in line:
                    ticks = int(line.split(' ticks=')[1].split()[0])
                    lost = int(line.split(' lost=')[1].split()[0])
                    if ticks > 1000:
                        worst = max(worst, 100.0 * lost / (ticks + lost))
    except OSError:
        return None
    return round(worst, 2)


def verdict(r, expected):
    if 'error' in r:
        return 'HATA'
    lost = (r.get('board') or {}).get('sim_ticks_lost_pct')
    if lost is not None and lost > MAX_TICKS_LOST_PCT:
        return 'GEÇERSİZ: simülatör gerçek zamanı tutamadı (SysTick kaybı %%%.1f; host aşırı yüklü)' % lost
    reds = [v for v in r['duties'].values() if 'ticks' in v]
    wrong = sum(sum(v['wrong_red'].values()) for v in reds)
    hit = [v['first_expected_s'] for v in reds if v['first_expected_s'] is not None]
    if expected is None:
        return 'OK (0 kırmızı)' if wrong == 0 else 'YANLIŞ ALARM %d tick' % wrong
    return ('YAKALADI %.1f s' % min(hit) if hit else 'KAÇIRDI') + ('' if wrong == 0 else ', yanlış etiket %d tick' % wrong)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=float, default=150)
    ap.add_argument('--out', default=str(ROOT / 'App/Data/fwsim/scenarios.json'))
    ap.add_argument('--sequence', action='store_true', help='40->60->80 without stops, 60 s each (as recorded); '
                    'prints the offline evaluation of the same pair for comparison')
    ap.add_argument('names', nargs='*')
    a = ap.parse_args()
    results = []
    for name, cal, sid, exp in PAIRS:
        if a.names and name not in a.names:
            continue
        print('== %s (kalibrasyon %s, oynatılan %s)' % (name, cal, sid), flush=True)
        r = run_pair(name, cal, sid, exp, a.seconds, a.sequence)
        r['verdict'] = verdict(r, exp)
        if a.sequence:
            r['offline'] = offline(cal, sid, exp)
            print('   çevrimdışı (aynı çift, aynı v3.1): %s' % r['offline'], flush=True)
        print('   -> %s %s' % (r['verdict'], r.get('board', r.get('error'))), flush=True)
        results.append(r)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str))
    print('\n=== ÖZET')
    for r in results:
        print('%-14s %s' % (r['name'], r['verdict']))


if __name__ == '__main__':
    main()
