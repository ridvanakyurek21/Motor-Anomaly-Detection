"""Faz D v3 live test with the HYBRID monitor (AI normal-behaviour model + physics rules).

  1. pre-check: 12 V present, every sensor streaming; a broken encoder is
     detected and ignored (shaft angle then from the ADXL motor-shaft tone);
  2. commissioning: 40/60/80 % x --commission-s - DO NOT TOUCH.  The AI learns
     the normal value of 17 features for every speed; the rules take their
     baselines.  Rejected without 12 V or motor current;
  3. monitoring for --minutes, cycling --cycle duties (--hold-s each).  Every
     0.5 s the hybrid monitor decides; a line every 2 s:
       green  NORMAL   AI score (100 % = alarm threshold)
       yellow olası    one tick / one window, being confirmed
       red    ANOMALİ  named by a rule (AŞIRI YÜK, DENGESİZLİK, ...) or by the
                       AI ("AI: ORTAM NEMİ DEĞİŞTİ") with the deviating sensors
  4. saved under App/Data/live-v3/<time>/ (decisions.jsonl, session.json);
     raw samples also go to the bench database.

I2C lock (>= 2 I2C sensors failing for 3 s): motor stopped, board reset over
ST-Link, monitoring continues with the same commissioning (max 3 resets).
SIGHUP / SIGTERM stop the motor like Ctrl+C.  Single UART owner.

    python3 -m App.AI.tools.fazd_v3_live
    python3 -m App.AI.tools.fazd_v3_live --replay healthy-11 --baseline healthy-10 --inject bme_breath
"""
import argparse
import json
import random
import signal
import sqlite3
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from App.AI import virtual_speed                                    # noqa: E402
from App.AI.fazd_v3 import core, hybrid, v31                        # noqa: E402

DB = ROOT / 'App/Data/bench-history.sqlite'
VS = ROOT / 'App/AI/work/virtual-speed/model.json'
PRIOR = ROOT / 'App/AI/work/faz-d-v3/hybrid_prior.json'
OUT = ROOT / 'App/Data/live-v3'
DEVICE = hybrid.DEVICE
STLINK = ('/opt/st/stm32cubeide_2.2.0/plugins/com.st.stm32cube.ide.mcu.externaltools.cubeprogrammer.linux64_'
          '2.2.500.202603051304/tools/bin/STM32_Programmer_CLI')
RED, GREEN, YELLOW, DIM, BOLD, RESET = '\033[91m', '\033[92m', '\033[93m', '\033[2m', '\033[1m', '\033[0m'


def fit_rules():
    from App.AI.tools.fazd_v3_compare import load_real, residual_rows
    reg, by_sid = load_real()
    anyp = core.pairs(reg, 'any')
    res = residual_rows(by_sid, reg, sorted(by_sid), anyp)
    return core.RulesV2.fit([r for _, c, _, r in res if c == 'healthy'], use_order=True, use_loose=True,
                            use_vib=True)


def label_text(dec):
    names = [hybrid.LABEL_TR.get(k, k) for k in dec['labels']]
    for k in dec['ai_labels']:
        names.append('AI: ' + hybrid.AI_CATEGORY_TR.get(k[3:], k[3:]))
    return ', '.join(names)


def snapshot_text(dec):
    s = dec['snapshot']
    parts = ['%%%-3s' % dec['duty'], 'akım %5.1f mA' % s['cur_ma'] if s['cur_ma'] else 'akım   -  ',
             '12V %5.2f' % s['volt'] if s['volt'] is not None else '12V   -  ',
             'motor %4.1f°C' % s['ntc'] if s['ntc'] is not None else 'motor  -  ',
             'ortam %4.1f°C' % s['bme'] if s['bme'] is not None else 'ortam  -  ',
             'nem %4.1f%%' % s['hum'] if s['hum'] is not None else '',
             'titreşim ×%.1f' % s['vib'] if s['vib'] is not None else 'titreşim -']
    return '  '.join(p for p in parts if p)


class Display:
    """One line every 2 s.  Printed at once: an escalation to an anomaly, a NEW label during an ongoing anomaly
    (a supply cut during an AI vibration alarm was hidden on 19 Nov), and the start / end of a data-stream
    problem.  Keeps the anomaly episodes for the end-of-run summary."""

    def __init__(self, log):
        self.log, self.n, self.prev = log, 0, 'normal'
        self.prev_labels, self.quality = set(), None
        self.episodes, self.episode, self.calm = [], None, 0
        self.quality_episodes = []

    def _track(self, dec, stamp, labs):
        if dec['status'] == 'anomaly':
            if self.episode is None:
                self.episode = dict(start=stamp, end=stamp, labels={})
            self.episode['end'] = stamp
            for k in sorted(labs, key=lambda k: (k.startswith('ai:'), k)):
                self.episode['labels'].setdefault(k, stamp)
            self.calm = 0
        elif self.episode is not None:
            self.calm += 1
            if self.calm >= 3:                 # 1.5 s without an anomaly closes the episode
                self.episodes.append(self.episode)
                self.episode = None

    def close(self):
        if self.episode is not None:
            self.episodes.append(self.episode)
            self.episode = None
        if self.quality is not None:
            self.quality_episodes.append(self.quality)
            self.quality = None

    def summary(self):
        self.close()
        lines = []
        for ep in self.episodes:
            names = []
            for k, first in sorted(ep['labels'].items(), key=lambda kv: kv[1]):
                name = ('AI: ' + hybrid.AI_CATEGORY_TR.get(k[3:], k[3:]) if k.startswith('ai:')
                        else hybrid.LABEL_TR.get(k, k))
                names.append(name if first == ep['start'] else '%s (%s)' % (name, first))
            lines.append('  %s – %s  %s' % (ep['start'], ep['end'], ', '.join(names)))
        for q in self.quality_episodes:
            lines.append('  %s – %s  VERİ AKIŞI BOZUK: %s' % (q['start'], q['end'], '; '.join(q['texts'].values())))
        return lines

    def show(self, dec):
        stamp = dec.get('wall') or time.strftime('%H:%M:%S')
        self.log.write(json.dumps(dict(dec, wall=stamp), default=float) + '\n')
        self.n += 1
        labs = set(dec['labels']) | set(dec['ai_labels'])
        new = labs - self.prev_labels
        escalate = dec['status'] == 'anomaly' and (self.prev != 'anomaly' or bool(new))
        self.prev, self.prev_labels = dec['status'], labs
        self._track(dec, stamp, labs)
        q = {code: text for code, text in (dec.get('quality') or [])}
        if q and self.quality is None:
            self.quality = dict(start=stamp, end=stamp, texts=dict(q))
            print(f'{YELLOW}{BOLD}[{stamp}] UYARI - VERİ AKIŞI BOZUK: {"; ".join(q.values())}. AI kalan verilerle '
                  f'izlemeye devam ediyor.{RESET}', flush=True)
        elif q:
            self.quality['end'] = stamp
            fresh = {c: t for c, t in q.items() if c not in self.quality['texts']}
            if fresh:                          # a further problem appeared: say it at once
                print(f'{YELLOW}[{stamp}] UYARI - ayrıca: {"; ".join(fresh.values())}{RESET}', flush=True)
            self.quality['texts'].update(q)    # the summary shows the latest values
        elif self.quality is not None:
            print(f'{GREEN}[{stamp}] veri akışı normale döndü{RESET}', flush=True)
            self.quality_episodes.append(self.quality)
            self.quality = None
        if not escalate and self.n % 4:
            return
        ai = dec['ai']
        ai_txt = 'AI %%%3.0f' % ai['pct'] if ai else 'AI   - '
        if ai and ai.get('partial'):
            ai_txt += ' (hız değişiyor: yalnız sıcaklık/ortam)'
        if q:
            ai_txt += f'  {YELLOW}⚠ veri akışı bozuk{RESET}{RED if dec["status"] == "anomaly" else ""}'
        if dec['status'] == 'anomaly':
            print(f'{RED}{BOLD}[{stamp}] ANOMALİ: {label_text(dec)}   {ai_txt}{RESET}', flush=True)
            for k in dec['labels']:
                if dec['reasons'].get(k):
                    print(f'{RED}    • {dec["reasons"][k]}{RESET}', flush=True)
            if ai and ai['top'] and (ai['active'] or ai['pct'] >= 50):
                print(f'{RED}    • AI en çok sapan: ' + '; '.join(t['text'] for t in ai['top']) + RESET, flush=True)
            print(f'{RED}    • {snapshot_text(dec)}{RESET}', flush=True)
        elif dec['status'] == 'suspect':
            what = ', '.join(hybrid.LABEL_TR.get(k, k) for k in dec['suspect']) or 'AI skoru eşikte'
            print(f'{YELLOW}[{stamp}] olası: {what} (doğrulanıyor)   {ai_txt}   {snapshot_text(dec)}{RESET}',
                  flush=True)
        for text in (dec.get('hints') or {}).values():          # v3.1 yellow hints (never red)
            print(f'{YELLOW}    • {text}{RESET}', flush=True)
        else:
            top = ' | en çok sapan: ' + ai['top'][0]['text'] if ai and ai['top'] and ai['pct'] >= 40 else ''
            print(f'{GREEN}[{stamp}] NORMAL{RESET}   {ai_txt}   {snapshot_text(dec)}{DIM}{top}{RESET}', flush=True)


def stlink_reset():
    try:
        r = subprocess.run([STLINK, '-c', 'port=SWD', 'mode=HOTPLUG', '-rst'], capture_output=True, text=True,
                           timeout=30)
        return 'reset is performed' in r.stdout
    except Exception:
        return False


class Recoverable(Exception):
    """The board needs a reset (ST-Link) before the test can go on."""


class I2CLock(Recoverable):
    pass


class DataStall(Recoverable):
    """No sample at all for STALL_S of wall time: the stream clock stands still, so the monitor cannot notice."""


class MotorRefused(Recoverable):
    """ARM/DUTY not accepted (driver error) on the same boot."""


class BoardRebooted(Exception):
    """The board restarted (power dip, watchdog, reset button): reconnect, no reset needed."""


STALL_S = 3.0
MAX_REBOOTS = 5


def warm_up():
    """Load the lazily imported numerics before the motor is armed.  The first order-1x result (~20 shaft turns into
    the calibration) imported scipy.ndimage inside one window computation: 330-430 ms without a UART poll on the
    warm bench PC (emulator, 13 Dec), more on a cold disk; the board faults the motor after 500 ms without a
    heartbeat (the "cihaz FAULT (2)" seen during calibration)."""
    import numpy as np
    from App.AI.fazd_v3 import order1x
    order1x.clean(np.arange(64, dtype=float))


def print_commissioning(mon):
    if mon.encoder_note:
        print(f'{YELLOW}{mon.encoder_note}{RESET}', flush=True)
    for d, b in sorted(mon.pipe.base.items()):
        print(f'  normal %{d}: akım {b.get("current_mean", 0) * 1000:.1f} mA, dalg. {b.get("current_std", 0) * 1000:.2f} '
              f'mA, titreşim {mon.pipe.fast_base["vib"].get(d, 0):.1f} sayım', flush=True)
    print(f'  motor {mon.pipe.fast_base["ntc"]:.1f} °C, ortam {mon.pipe.fast_base["bme"] or 0:.1f} °C;  AI '
          f'{sum(len(c) for c in mon.model.center.values())} özellik-hız normali öğrendi', flush=True)


# ---------------------------------------------------------------------------
# live
# ---------------------------------------------------------------------------
def live(args, rules, vs_model, prior, out):
    from App.AI.tools.fazd_live_console import pump, set_duty
    from App.PC import DeviceClient
    cycle = [int(x) for x in args.cycle.split(',')]
    log = (out / 'decisions.jsonl').open('w')
    disp = Display(log)
    meta = dict(schema='fazd-v3-live-hybrid-v1', started=time.strftime('%Y-%m-%dT%H:%M:%S'), args=vars(args),
                phases=[], alarms=[], sensor_events=[], boots=[], prior_tau=prior['tau'], link=[])

    def save():
        (out / 'session.json').write_text(json.dumps(meta, indent=1, default=float) + '\n')

    def on_signal(signum, frame):
        raise KeyboardInterrupt
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, on_signal)
    state = dict(mon=None, deadline=None, resets=0, reboots=0, cycle_i=0)
    if args.use_calibration:
        from App.AI import calibration_store
        state['mon'] = calibration_store.load(args.use_calibration)['state']
        meta['commissioning'] = state['mon']  # persist the actual past reference, not only its filename
        print(f'{GREEN}kayıtlı kalibrasyon yüklendi: {args.use_calibration} (kalibrasyon atlanıyor){RESET}', flush=True)

    def session(client):
        client.request('clear')
        try:
            client.configure('sensor_mask', 31 if args.encoder else 15)    # broken encoder: not streamed
        except Exception:                      # acquisition left running (e.g. an interrupted tool): stop, retry
            client.request('stopacq')
            pump(client, 0.5)
            client.configure('sensor_mask', 31 if args.encoder else 15)
        con = sqlite3.connect(str(DB))
        boot = client.boot
        before = con.execute('select coalesce(max(record),-1) from samples where device=? and boot=?',
                             (DEVICE, boot)).fetchone()[0]
        client.request('start')
        pump(client, 2.0)
        meta['boots'].append(dict(boot=boot, wall=time.strftime('%H:%M:%S')))
        last = con.execute('select coalesce(max(record),0) from samples where device=? and boot=?',
                           (DEVICE, boot)).fetchone()[0] - 400
        precheck_from = max(last, before)           # only this acquisition: not an earlier, failed one
        mon = v31.make_monitor(args.engine, rules, vs_model, prior, use_encoder=args.encoder, state=state['mon'])
        lock_since = [None]
        fresh = [time.monotonic()]                 # wall time of the newest row: a dead stream is noticed
        link = dict(prev=None, note=None, bad=0, last_save=0.0)

        def link_check():
            """Device HEALTH (1/s): spool, retransmits, acquisition pauses; a congested UART is reported."""
            # newest row first (rowid = arrival order): an index-free scan of the whole, growing table took
            # 36-106 ms on the bench DB, inside the heartbeat budget of 500 ms
            row = con.execute('select raw from messages where device=? and boot=? and kind=131 order by '
                              'rowid desc limit 1', (DEVICE, boot)).fetchone()
            if not row or len(row[0]) != 52:
                return
            v = struct.unpack_from('<11I', bytes(row[0]), 8)
            h = dict(dev_ms=v[0], spool=v[1], pauses=v[3], retx=v[6])
            prev = link['prev']
            if prev is None or h['dev_ms'] == prev['dev_ms']:
                link['prev'] = link['prev'] or h
                return
            dt = max(0.001, (h['dev_ms'] - prev['dev_ms']) / 1000.0)
            retx_s, pause_s = (h['retx'] - prev['retx']) / dt, (h['pauses'] - prev['pauses']) / dt
            link['prev'] = h
            link['bad'] = link['bad'] + 1 if (retx_s >= 5 or pause_s >= 50) else 0
            link['note'] = ('UART: kart saniyede %.0f paketi yeniden gönderiyor, ölçümü %.0f kez bekletti '
                            '(bekleyen %d/32) -> TX/GND kablosu, ortak toprak veya besleme gürültüsü'
                            % (retx_s, pause_s, h['spool'])) if link['bad'] >= 2 else None
            ep = client.gateway.endpoint if client.gateway else None
            if time.monotonic() - link['last_save'] >= 2.0:
                link['last_save'] = time.monotonic()
                meta['link'].append(dict(wall=time.strftime('%H:%M:%S'), spool=h['spool'], retx_s=round(retx_s, 1),
                                         pause_s=round(pause_s, 1),
                                         host_invalid=(ep.invalid_frames + client.gateway.invalid) if ep else None,
                                         host_duplicates=ep.duplicates if ep else None,
                                         host_rx_drop=ep.rx_backpressure if ep else None))

        def drain(monitoring_phase):
            nonlocal last
            rows = con.execute('select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2 from '
                               'samples where device=? and boot=? and record>? order by record',
                               (DEVICE, boot, last)).fetchall()
            if client.boot != boot:
                raise BoardRebooted()
            if rows:
                fresh[0] = time.monotonic()
            elif time.monotonic() - fresh[0] > STALL_S:
                raise DataStall('%.0f s hiçbir sensörden veri gelmiyor (UART tıkandı / kart kilitlendi)'
                                % (time.monotonic() - fresh[0]))
            link_check()
            for i, row in enumerate(rows):
                if i % 200 == 199:
                    client.poll(0)                 # heartbeat: a long backlog must not starve the board
                last = row[0]
                s = hybrid.sample_from_row(boot, row)
                mon.push(s)
                for dec in hybrid.advance(mon):    # same tick clock as the offline evaluation
                    if link['note']:
                        dec['quality'] = list(dec.get('quality') or []) + [['uart', link['note']]]
                    disp.show(dec)
                    if dec['status'] == 'anomaly':
                        meta['alarms'].append(dict(wall=time.strftime('%H:%M:%S'), duty=dec['duty'],
                                                   labels=dec['labels'], ai=dec['ai_labels'],
                                                   ai_pct=dec['ai']['pct'] if dec['ai'] else None))
            faults = mon.pipe.sensor_faults()
            if faults and not monitoring_phase:
                names = ', '.join(hybrid.SENSOR_NAMES[k] for k in faults)
                print(f'{RED}{BOLD}[{time.strftime("%H:%M:%S")}] SENSÖR ARIZASI: {names}{RESET}', flush=True)
            if sum(k in hybrid.I2C_SENSORS for k in faults) >= 2:
                if lock_since[0] is None:
                    lock_since[0] = time.monotonic()
                    meta['sensor_events'].append(dict(wall=time.strftime('%H:%M:%S'),
                                                      faults=[hybrid.SENSOR_NAMES[k] for k in faults]))
                elif time.monotonic() - lock_since[0] >= 3.0:
                    raise I2CLock(', '.join(hybrid.SENSOR_NAMES[k] for k in faults))
            else:
                lock_since[0] = None

        def duty_ok(duty):
            if not set_duty(client, duty):
                if client.boot != boot:
                    raise BoardRebooted()
                raise MotorRefused('motor komutu (%%%d) kabul edilmedi' % duty)

        def run_phase(duty, seconds, monitoring):
            from App.AI import commissioning
            drain(monitoring)
            mon.begin_phase(duty, mon.pipe.latest_us, monitoring)
            meta['phases'].append(dict(boot=boot, duty=duty, start_us=mon.pipe.latest_us, monitoring=monitoring))
            duty_ok(duty)
            end = time.monotonic() + seconds
            while (time.monotonic() < end or (not monitoring and commissioning.wait_for_phase(
                    mon, duty, time.monotonic(), end, seconds))):
                pump(client, 0.5)
                st = client.status()
                if st['state_name'] == 'FAULTED':
                    print(f'{YELLOW}cihaz FAULT ({st["faults"]}); temizleniyor{RESET}', flush=True)
                    client.request('clear')
                    duty_ok(duty)
                drain(monitoring)
            save()

        drain(False)
        if state['mon'] is None or not state.get('checked'):    # also with a saved calibration (first connect)
            for _ in range(4):                   # BME280 is 1 Hz: give a slow first sample a few more seconds
                recent = con.execute('select sensor, sum(status=0), count(*), max(case when sensor=2 and status=0 '
                                     'then v1 end) from samples where device=? and boot=? and record>? group by '
                                     'sensor', (DEVICE, boot, precheck_from)).fetchall()
                seen = {r[0]: (r[1], r[2]) for r in recent}
                latest = dict(con.execute('select sensor, status from samples where device=? and boot=? and '
                                          'record>? order by record', (DEVICE, boot, precheck_from)).fetchall())
                missing = [n for k, n in hybrid.SENSOR_NAMES.items() if k != 5 and
                           (latest.get(k, 1) != 0 or seen.get(k, (0, 0))[0] < 0.8 * seen.get(k, (0, 1))[1])]
                if not missing:
                    break
                pump(client, 1.0)
                drain(False)
            volts = [r[3] for r in recent if r[0] == 2 and r[3]]
            print('sensörler: ' + ', '.join('%s %d/%d' % (n, *seen.get(k, (0, 0)))
                                             for k, n in hybrid.SENSOR_NAMES.items() if k != 5 or args.encoder)
                  + ('' if args.encoder else ', enkoder kapalı (bozuk; yenisi takılınca --encoder)'), flush=True)
            if missing:
                print(f'{RED}{BOLD}sensör sağlam veri göndermiyor: {", ".join(missing)} (I2C/ADC kablosu): motor '
                      f'çalıştırılmadı{RESET}', flush=True)
                return 'done'
            if not volts or volts[0] / 1000 < 11.0:
                print(f'{RED}12 V besleme yok (INA {volts[0] / 1000 if volts else 0:.2f} V): motor çalıştırılmadı{RESET}')
                return 'done'
            if args.precheck_only:
                print(f'{GREEN}ön kontrol tamam: 12 V {volts[0] / 1000:.2f} V; motor çalıştırılmadı (--precheck-only){RESET}')
                state['precheck_ok'] = True
                return 'done'
            state['checked'] = True
        if state['mon'] is None:
            print(f'{BOLD}Kalibrasyon: %40/%60/%80 x {args.commission_s:.0f} s - LÜTFEN MOTORA DOKUNMAYIN '
                  f'(AI normali öğreniyor){RESET}', flush=True)
            for duty in (40, 60, 80):
                print(f'{DIM}  kalibrasyon %{duty}...{RESET}', flush=True)
                run_phase(duty, args.commission_s, False)
            problems = mon.finish_commissioning()
            if problems:
                print(f'{RED}{BOLD}Kalibrasyon geçersiz: {"; ".join(problems)}. Adaptörü/motor kablosunu kontrol edip '
                      f'tekrar çalıştır.{RESET}', flush=True)
                meta['commissioning_invalid'] = problems
                return 'done'
            state['mon'] = mon.export_state()
            if args.save_calibration:
                from App.AI import calibration_store
                calibration_store.save(args.save_calibration, dict(saved=time.strftime('%Y-%m-%dT%H:%M:%S'),
                                                                  state=state['mon']))
                print(f'{GREEN}kalibrasyon kaydedildi: {args.save_calibration}{RESET}', flush=True)
            meta['commissioning'] = state['mon']
            print_commissioning(mon)
            print(f'\a{BOLD}{GREEN}=== İZLEME BAŞLADI: {args.minutes:g} dk, döngü {cycle}, her hız {args.hold_s:.0f} s. '
                  f'Şimdi anomali üretebilirsin. Durdurmak: Ctrl+C{RESET}', flush=True)
            state['deadline'] = time.monotonic() + args.minutes * 60
        else:
            print(f'{GREEN}izleme aynı kalibrasyonla sürüyor (boot {boot}){RESET}', flush=True)
            if state['deadline'] is None:
                print(f'\a{BOLD}{GREEN}=== İZLEME BAŞLADI: {args.minutes:g} dk, döngü {cycle}. Şimdi anomali '
                      f'üretebilirsin. Durdurmak: Ctrl+C{RESET}', flush=True)
                state['deadline'] = time.monotonic() + args.minutes * 60
        while time.monotonic() < state['deadline']:
            duty = cycle[state['cycle_i'] % len(cycle)]
            state['cycle_i'] += 1
            print(f'{DIM}--- motor %{duty} ---{RESET}', flush=True)
            run_phase(duty, min(args.hold_s, max(1.0, state['deadline'] - time.monotonic())), True)
        return 'done'

    try:
        while True:
            try:
                from App.Server.device import serial_port   # default: ttyUSB1.. if ttyUSB0 is missing
                with DeviceClient(serial_port(args.port_uart), str(DB), 'bench-' + DEVICE, 'motor', 'bench:v2',
                                  discovery_timeout=10) as client:
                    try:
                        result = session(client)
                    finally:
                        try:
                            if client.owns_arm:
                                client.request('duty', 0)
                                pump(client, 1.0)
                            client.request('stop')
                        except Exception as exc:
                            print('stop error', exc, flush=True)
                if result == 'done':
                    break
            except (BoardRebooted, ConnectionError):      # ConnectionError: a request saw the new boot
                stamp = time.strftime('%H:%M:%S')
                meta['sensor_events'].append(dict(wall=stamp, event='kart yeniden başladı'))
                state['reboots'] += 1
                if state['reboots'] > MAX_REBOOTS:
                    print(f'{RED}{BOLD}[{stamp}] kart {MAX_REBOOTS} kez yeniden başladı: test durduruldu. 12 V '
                          f'adaptörünü ve USB kablosunu kontrol et.{RESET}', flush=True)
                    break
                print(f'{YELLOW}{BOLD}[{stamp}] kart yeniden başladı (motor durdu): yeniden bağlanılıyor'
                      f'{" - kalibrasyon baştan" if state["mon"] is None else ""}{RESET}', flush=True)
                time.sleep(1.0)
            except (Recoverable, TimeoutError) as exc:
                stamp = time.strftime('%H:%M:%S')
                what = ('I2C kilitlendi (%s)' % exc if isinstance(exc, I2CLock) else
                        str(exc) if isinstance(exc, Recoverable) else 'kart cevap vermiyor')
                meta['sensor_events'].append(dict(wall=stamp, event=what))
                if args.no_auto_reset or state['resets'] >= 3:
                    print(f'{RED}{BOLD}[{stamp}] {what}: test durduruldu. Kartın USB kablosunu çıkarıp tak, sensör '
                          f'kablolarını kontrol et.{RESET}', flush=True)
                    break
                state['resets'] += 1
                print(f'{RED}{BOLD}[{stamp}] {what}: motor durduruldu, kart ST-Link ile resetleniyor '
                      f'({state["resets"]}/3)...{RESET}', flush=True)
                ok = stlink_reset()
                time.sleep(3.0)
                if not ok:
                    print(f'{RED}ST-Link reset başarısız; test durduruldu{RESET}', flush=True)
                    break
            except OSError as exc:                       # serial.SerialException: no USB-UART adapter
                print(f'{RED}{BOLD}USB-UART açılamadı ({exc}). USB-UART kablosu takılı mı? '
                      f'(ls /dev/ttyUSB*){RESET}', flush=True)
                break
    except KeyboardInterrupt:
        print('\ndurduruluyor...', flush=True)
    finally:
        meta['finished'] = time.strftime('%Y-%m-%dT%H:%M:%S')
        lines = disp.summary()
        meta['episodes'] = disp.episodes
        meta['quality_episodes'] = disp.quality_episodes
        save()
        log.close()
        print(f'{BOLD}ÖZET - {len(disp.episodes)} anomali olayı:{RESET}', flush=True)
        for line in lines:
            print(line, flush=True)
        print(f'motor durdu. Kayıt: {out}', flush=True)
    return state.get('precheck_ok', False)


# ---------------------------------------------------------------------------
# replay: recorded commissioning session + monitored session (+ optional injection)
# ---------------------------------------------------------------------------
def replay(args, prior, out):
    from App.AI.tools import fazd_v3_hybrid_eval as E
    c = E.commission(args.baseline)
    if c['problems']:
        print(f'{RED}kalibrasyon oturumu geçersiz: {c["problems"]}{RESET}')
        return
    rules = E.rules_excluding((args.baseline, args.replay))
    mon = v31.make_monitor(args.engine, rules, E.ctx()['vs'], prior, state=c['state'])
    samples, phases = E.session_samples(args.replay)
    if args.inject:
        events = E.INJECTIONS[args.inject](samples, phases, random.Random(zlib.crc32(args.inject.encode())))
        for ev in events or []:
            print(f'{BOLD}enjekte: {ev["name"]}  (t = {(ev["start"] - phases[0][1]) / 1e6:.0f} s .. '
                  f'{(ev["end"] - phases[0][1]) / 1e6:.0f} s){RESET}')
    t0 = phases[0][1]
    with (out / 'decisions.jsonl').open('w') as log:
        disp = Display(log)

        def show(dec):
            dec['wall'] = 't=%5.1fs' % ((dec['t_us'] - t0) / 1e6)
            disp.show(dec)
        hybrid.feed(mon, samples, phases, monitoring=True, on_decision=show)


def replay_live(args, prior, out):
    """Re-run a recorded live session (App/Data/live-v3/<time>) through the current Monitor, from the raw samples."""
    src = Path(args.replay_live)
    meta = json.loads((src / 'session.json').read_text())
    boot = meta['boots'][-1]['boot']
    ph = [p for p in meta['phases'] if p['boot'] == boot]
    decs = [json.loads(x) for x in (src / 'decisions.jsonl').read_text().splitlines() if x.strip()]
    end_us = decs[-1]['t_us'] + 500_000 if decs else ph[-1]['start_us'] + 45_000_000
    phases = [(p['duty'], p['start_us'], ph[i + 1]['start_us'] if i + 1 < len(ph) else end_us, p['monitoring'])
              for i, p in enumerate(ph)]
    from App.AI import live_recording
    explicit_db = getattr(args, 'db', None)
    if explicit_db and Path(explicit_db) == ROOT / 'App/Data/bench-history.sqlite':
        explicit_db = None
    source_db = live_recording.source_database(meta, DB, explicit_db)
    initial_state = live_recording.initial_state(meta, phases)
    con = sqlite3.connect('file:%s?mode=ro' % source_db, uri=True)
    rows = con.execute('select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,received_utc_ns '
                       'from samples where device=? and boot=? and timestamp_us between ? and ? order by record',
                       (DEVICE, boot, phases[0][1] - 6_000_000, end_us + 3_000_000)).fetchall()
    con.close()
    if not rows:
        raise ValueError('kayıt veritabanında oturum örneği bulunamadı')
    samples = [hybrid.sample_from_row(boot, r) for r in rows]
    walls = [time.strftime('%H:%M:%S', time.localtime(r[9] / 1e9)) for r in rows]
    if args.inject:
        from App.AI.tools import fazd_v3_hybrid_eval as E
        mon_ph = [p for p in phases if p[3]]
        events = E.INJECTIONS[args.inject](samples, [p[:3] for p in mon_ph],
                                           random.Random(zlib.crc32(args.inject.encode())))
        for ev in events or []:
            print(f'{BOLD}enjekte: {ev["name"]}{RESET}')
    mon = v31.make_monitor(args.engine, fit_rules(), virtual_speed.load(VS), prior, use_encoder=args.encoder,
                            state=initial_state)
    with (out / 'decisions.jsonl').open('w') as log:
        disp = Display(log)
        def show_recorded(dec, *wall):
            if decs and decs[0]['t_us'] <= dec['t_us'] <= decs[-1]['t_us']:
                disp.show(dec, *wall)
        hybrid.feed(mon, samples, phases, monitoring=False, on_decision=show_recorded, walls=walls)
    if mon.problems:
        print(f'{RED}kalibrasyon geçersiz: {mon.problems}{RESET}')
    print(f'{BOLD}ÖZET - {len(disp.episodes) + (disp.episode is not None)} anomali olayı:{RESET}')
    for line in disp.summary():
        print(line)
    (out / 'summary.json').write_text(json.dumps(dict(source=str(src), episodes=disp.episodes,
                                                      quality_episodes=disp.quality_episodes), indent=1) + '\n')


def main():
    global DB
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--minutes', type=float, default=5.0)
    p.add_argument('--commission-s', type=float, default=40.0)
    p.add_argument('--hold-s', type=float, default=45.0, help='per speed; >=35 s so the 1x test (20 turns) decides')
    p.add_argument('--cycle', default='40,60,80,60,40,80')
    p.add_argument('--encoder', action='store_true',
                   help='stream and use the encoder (off by default: it is broken; its 19.5 records/s took 13 %% of\n'
                        'the UART capacity, which ran at 88 %% with it)')
    p.add_argument('--no-encoder', action='store_true', help='(default; kept for compatibility)')
    p.add_argument('--no-auto-reset', action='store_true', help='on an I2C lock stop instead of resetting the board')
    p.add_argument('--port-uart', default='/dev/ttyUSB0', help='USB-UART (varsayılan yoksa tek /dev/ttyUSB* alınır)')
    p.add_argument('--db', default=str(DB), help='ölçüm veritabanı (emülatör denemeleri için ayrı bir dosya verin)')
    p.add_argument('--precheck-only', action='store_true', help='connect and check the sensors, do not move the motor')
    p.add_argument('--replay', help='offline: monitor a recorded session ...')
    p.add_argument('--baseline', help='... after commissioning on this recorded healthy session')
    p.add_argument('--inject', help='replay only: inject a sensor anomaly (see fazd_v3_hybrid_eval.INJECTIONS)')
    p.add_argument('--save-calibration', help='commissioning sonunda kalibrasyonu bu dosyaya kaydet')
    p.add_argument('--use-calibration', help='kayıtlı kalibrasyonu kullan, kalibrasyon yapma')
    p.add_argument('--engine', choices=v31.ENGINES, default='v31',
                   help='v31 (varsayılan: v3 + faz düzeltmesi + darbe kapısı + sarı akım seviyesi) | v3 (klasik)')
    p.add_argument('--replay-live', help='offline: re-run a recorded live session directory (App/Data/live-v3/...)')
    args = p.parse_args()
    DB = Path(args.db)                           # the bench history unless told otherwise
    if args.commission_s < 30:
        print(f'{YELLOW}UYARI: --commission-s {args.commission_s:g} < 30 s: kalibrasyon "yalnız N pencere" diye '
              f'geçersiz sayılabilir{RESET}', flush=True)
    if not PRIOR.exists():
        sys.exit('AI önbilgisi yok: önce  python3 -m App.AI.tools.fazd_v3_hybrid_eval')
    prior = json.loads(PRIOR.read_text())
    if args.replay_live:
        out = OUT / ('replay-live-%s%s-%s' % (Path(args.replay_live).name, '-' + args.inject if args.inject else '',
                                               time.strftime('%Y%m%d-%H%M%S')))
        out.mkdir(parents=True, exist_ok=True)
        replay_live(args, prior, out)
        print('kayıt:', out)
        return
    out = OUT / (('replay-%s-' % args.replay if args.replay else '') + time.strftime('%Y%m%d-%H%M%S'))
    out.mkdir(parents=True, exist_ok=True)
    if args.replay:
        replay(args, prior, out)
        print('kayıt:', out)
        return
    print(f'{DIM}kurallar ve AI hazırlanıyor...{RESET}', flush=True)
    warm_up()
    ok = live(args, fit_rules(), virtual_speed.load(VS), prior, out)
    if args.precheck_only and not ok:
        sys.exit(1)                              # tools/demo_flash.sh must not print "Hazır"


if __name__ == '__main__':
    main()
