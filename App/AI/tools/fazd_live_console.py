"""Live Faz D console: drive the motor through several speeds and print AI alarms.

1. Baseline: by default the per-PWM medians of recorded healthy sessions of
   this setup (--baseline-sessions, from the Faz C dataset), so monitoring
   starts immediately.  --calibrate records a fresh 40/60/80 % baseline
   instead (nothing may be touched meanwhile).
2. Monitoring: cycles --cycle duties for --hold-s each, scoring every new
   10 s window (2 s hop) with the Faz D v2 model + session baseline.
   Anomalies are printed in red at once (--persistence 1, default) with a
   level in percent (100 % = alarm threshold) and the sensor(s) responsible.

Channels:
  INA226 current  - model rule: mean >= 1.15x and ripple >= 2x baseline
  INA226 12 V bus - model rule: bus < 11 V
  NTC             - model rule: thermal rise >= +10 C over baseline
  ADXL345         - EXPERIMENTAL console check: RMS / power above x1.6 of
                    the baseline (increases only: a stored baseline from an
                    earlier mount may sit above today's level)

Single UART owner: stop any edge/recorder first.  Ctrl+C stops the motor.

    python3 -m App.AI.tools.fazd_live_console --no-encoder
"""
import argparse
import json
import math
import sqlite3
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from App.AI.features import extract_features              # noqa: E402
from App.AI.timebase import TimeBasePolicy, TimeBaseWindows  # noqa: E402
from App.AI.fazd_v2.pipeline import FazDV2               # noqa: E402
from App.PC import DeviceClient                          # noqa: E402

DB = ROOT / 'App/Data/bench-history.sqlite'
DATASET = ROOT / 'App/AI/work/faz-c-veri-v1/dataset.jsonl'
DEFAULT_BASELINE = 'healthy-10,healthy-11,overload-01-post'
MODEL = ROOT / 'App/AI/work/faz-d-v2/model.json'
DEVICE = '004100173235510c36363436'
RED, GREEN, YELLOW, DIM, BOLD, RESET = '\033[91m', '\033[92m', '\033[93m', '\033[2m', '\033[1m', '\033[0m'
SETTLE_US = 3_000_000
VIB_KEYS = ('vib_rms_x', 'vib_rms_y', 'vib_rms_z', 'vib_power_total')
VIB_RATIO = 1.6
BASE_KEYS = ('current_mean', 'current_std', 'speed_rpm_mean', 'thermal_rise') + VIB_KEYS


def sample_from_row(boot, row):
    record, sensor, flags, timestamp_us, sequence, status, v0, v1, v2 = row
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
            position = ((v2 & 0xffffffff) << 32) | (v1 & 0xffffffff)
            if position & (1 << 63):
                position -= 1 << 64
            values = dict(rpm=v0 / 1000, position_counts=position)
    return dict(boot=boot, record=record, sensor=sensor, flags=flags, timestamp_us=timestamp_us,
                sequence=sequence, status=status, raw_values=[v0, v1, v2], values=values)


class Stream:
    """Pull new samples from the bench DB and turn them into Faz B windows."""

    def __init__(self, con, boot):
        self.con, self.boot = con, boot
        self.last = con.execute('select coalesce(max(record),0) from samples where device=? and boot=?',
                                (DEVICE, boot)).fetchone()[0]
        self.builder = TimeBaseWindows(TimeBasePolicy())
        self.latest_us = None

    def windows(self):
        rows = self.con.execute(
            'select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2 from samples '
            'where device=? and boot=? and record>? order by record', (DEVICE, self.boot, self.last)).fetchall()
        out = []
        for row in rows:
            self.last = row[0]
            self.latest_us = row[3]
            out.extend(self.builder.push(DEVICE, sample_from_row(self.boot, row)))
        return out


def set_duty(client, duty, abort=None):
    """abort(): checked before every attempt (a stop requested meanwhile must not wait for all retries)."""
    for _ in range(5):
        if abort is not None and abort():
            return False
        try:
            if duty and not client.owns_arm:
                client.request('arm')
            client.request('duty', int(duty * 100))
            return True
        except Exception as exc:  # REPLAY / DENIED after a fault
            if 'DENIED' in str(exc) or 'FAULT' in str(exc):
                client.request('clear')
            client.poll(0.1)
    return False


def pump(client, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        client.poll(0.02)


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def vibration_check(features, base):
    """Experimental: largest |log ratio| of RMS/power vs baseline, as % of the x1.6 limit."""
    worst, detail = 0.0, []
    for key in VIB_KEYS:
        now, ref = features.get(key), base.get(key)
        if not now or not ref or now <= 0 or ref <= 0:
            continue
        limit = math.log(VIB_RATIO ** (2 if key == 'vib_power_total' else 1))
        level = max(0.0, math.log(now / ref)) / limit * 100.0   # increases only
        detail.append((key, now / ref, level))
        worst = max(worst, level)
    return worst, detail


def describe(duty, features, decision, base, vib_level, vib_detail):
    rules = decision['rules']
    parts, sensors, level = [], [], 0.0
    if rules.get('supply'):
        v = features.get('voltage_mean') or 0.0
        lvl = 100.0 * 11.0 / max(v, 0.1)
        sensors.append('INA226 (12 V besleme)')
        parts.append(f'besleme {v:.2f} V < 11 V')
        level = max(level, lvl)
    cr, sr = rules.get('current_ratio'), rules.get('current_std_ratio')
    if cr is not None:
        lvl = min(cr / 1.15, (sr or 0.0) / 2.0) * 100.0
        if rules.get('current'):
            sensors.append('INA226 (akım)')
            parts.append(f'akım ×{cr:.2f} (eşik 1,15), dalgalanma ×{sr:.1f} (eşik 2,0)')
            level = max(level, max(lvl, 100.0))
    excess = rules.get('thermal_excess_c')
    if rules.get('thermal') and excess is not None:
        sensors.append('NTC (motor sıcaklığı)')
        parts.append(f'sıcaklık artışı +{excess:.1f} °C (eşik +10)')
        level = max(level, excess / 10.0 * 100.0)
    if vib_level >= 100.0:
        sensors.append('ADXL345 (titreşim, deneysel)')
        worst = sorted(vib_detail, key=lambda d: -d[2])[:2]
        parts.append(', '.join(f'{k.replace("vib_", "")} ×{r:.2f}' for k, r, _ in worst) + ' (sınır ×1,6)')
        level = max(level, vib_level)
    return level, sensors, parts


def status_line(duty, features, decision, vib_level):
    rules = decision['rules']
    cur = (features.get('current_mean') or 0.0) * 1000
    cr, sr = rules.get('current_ratio'), rules.get('current_std_ratio')
    v = features.get('voltage_mean')
    t = features.get('thermal_motor_mean')
    return (f'%{duty:<3} akım {cur:6.1f} mA (×{cr or 0:.2f}, dalg. ×{sr or 0:.1f})  '
            f'12V {v or 0:5.2f} V  titreşim seviyesi %{vib_level:4.0f}  '
            f'motor {t or 0:4.1f} °C')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--no-encoder', action='store_true', help='encoder absent: sensor_mask=15')
    parser.add_argument('--commission-s', type=float, default=30.0)
    parser.add_argument('--hold-s', type=float, default=40.0)
    parser.add_argument('--cycle', default='40,60,80,60')
    parser.add_argument('--minutes', type=float, default=0.0, help='stop after this many minutes (0 = Ctrl+C)')
    parser.add_argument('--calibrate', action='store_true',
                        help='record a fresh 40/60/80 %% baseline instead of using recorded sessions')
    parser.add_argument('--baseline-sessions', default=DEFAULT_BASELINE,
                        help='healthy sessions (same setup) whose medians form the baseline')
    parser.add_argument('--persistence', type=int, default=1,
                        help='consecutive anomalous windows before a red alarm (1 = instant)')
    args = parser.parse_args()
    cycle = [int(x) for x in args.cycle.split(',')]
    model = FazDV2.load(MODEL)

    with DeviceClient('/dev/ttyUSB0', str(DB), 'bench-' + DEVICE, 'motor', 'bench:v2',
                      discovery_timeout=10) as client:
        client.request('clear')
        client.configure('sensor_mask', 15 if args.no_encoder else 31)
        client.request('start')
        pump(client, 1.0)
        con = sqlite3.connect(str(DB))
        stream = Stream(con, client.boot)
        phases = []  # (duty, device_start_us)

        def phase_of(window):
            for i, (duty, start) in enumerate(phases):
                end = phases[i + 1][1] if i + 1 < len(phases) else float('inf')
                if start + SETTLE_US <= window['start_us'] and window['end_us'] <= end:
                    return duty
            return None

        def begin_phase(duty):
            stream.windows()
            phases.append((duty, stream.latest_us or 0))
            set_duty(client, duty)

        try:
            collected = {}
            if not args.calibrate:
                wanted = set(args.baseline_sessions.split(','))
                for line in open(DATASET):
                    r = json.loads(line)
                    if (r.get('session_id') in wanted and r.get('label_status') == 'labeled'
                            and r.get('pwm_percent') in (40, 60, 80)):
                        collected.setdefault(r['pwm_percent'], []).append(r['features'])
                print(f'Baseline kayıtlı oturumlardan: {sorted(wanted)}', flush=True)
            else:
                print(f'{BOLD}Kalibrasyon: %40/%60/%80 x {args.commission_s:.0f} s — LÜTFEN DOKUNMAYIN{RESET}',
                      flush=True)
            for duty in ((40, 60, 80) if args.calibrate else ()):
                begin_phase(duty)
                end = time.monotonic() + args.commission_s
                while time.monotonic() < end:
                    pump(client, 0.5)
                    for w in stream.windows():
                        d = phase_of(w)
                        if d is not None:
                            collected.setdefault(d, []).append(extract_features(w)['features'])
                print(f'  %{duty}: {len(collected.get(duty, []))} pencere', flush=True)
            baseline = {d: {k: median([f.get(k) for f in fs]) for k in BASE_KEYS}
                        for d, fs in collected.items() if fs}
            for d, b in sorted(baseline.items()):
                print(f'  baseline %{d}: akım {b["current_mean"] * 1000:.1f} mA, '
                      f'dalg. {b["current_std"] * 1000:.2f} mA, titreşim rms_y {b["vib_rms_y"]:.1f}', flush=True)
            rule_base = {d: {k: v for k, v in b.items() if k in ('current_mean', 'current_std',
                                                               'speed_rpm_mean', 'thermal_rise')
                             and v is not None} for d, b in baseline.items()}

            print(f'\a{BOLD}{GREEN}=== İZLEME BAŞLADI === {cycle} döngüsü, her hız {args.hold_s:.0f} s. '
                  f'Şimdi anomali üretebilirsiniz. Durdurmak için Ctrl+C.{RESET}', flush=True)
            deadline = time.monotonic() + args.minutes * 60 if args.minutes else None
            streak, i = 0, 0
            while deadline is None or time.monotonic() < deadline:
                duty = cycle[i % len(cycle)]
                i += 1
                print(f'{DIM}--- motor %{duty} ---{RESET}', flush=True)
                begin_phase(duty)
                end = time.monotonic() + args.hold_s
                while time.monotonic() < end:
                    pump(client, 0.5)
                    st = client.status()
                    if st['state_name'] == 'FAULTED':
                        print(f'{YELLOW}cihaz FAULT ({st["faults"]}); temizleniyor{RESET}', flush=True)
                        client.request('clear')
                        set_duty(client, duty)
                    for w in stream.windows():
                        d = phase_of(w)
                        if d is None or d not in rule_base:
                            continue
                        features = extract_features(w)['features']
                        decision = model.assess(features, d, session_baseline=rule_base)
                        vib_level, vib_detail = vibration_check(features, baseline[d])
                        level, sensors, parts = describe(d, features, decision, baseline[d],
                                                         vib_level, vib_detail)
                        anomalous = bool(sensors)
                        streak = streak + 1 if anomalous else 0
                        stamp = time.strftime('%H:%M:%S')
                        if anomalous and streak >= args.persistence:
                            print(f'{RED}{BOLD}[{stamp}] ANOMALİ %{level:.0f} — kaynak: '
                                  f'{", ".join(sensors)}{RESET}', flush=True)
                            for p in parts:
                                print(f'{RED}    • {p}{RESET}', flush=True)
                            print(f'{RED}    • {status_line(d, features, decision, vib_level)}{RESET}', flush=True)
                        elif anomalous:
                            print(f'{YELLOW}[{stamp}] olası anomali (1 pencere, doğrulanıyor) — '
                                  f'{", ".join(sensors)}{RESET}', flush=True)
                        else:
                            print(f'{GREEN}[{stamp}] normal{RESET}  {status_line(d, features, decision, vib_level)}',
                                  flush=True)
        except KeyboardInterrupt:
            print('\ndurduruluyor...', flush=True)
        finally:
            try:
                if client.owns_arm:
                    client.request('duty', 0)
                    pump(client, 1.0)
                client.request('stop')
            except Exception as exc:
                print('stop error', exc, flush=True)
            print('motor durdu.', flush=True)


if __name__ == '__main__':
    main()
