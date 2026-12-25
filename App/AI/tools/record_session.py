"""Record one labelled Faz C session and append it to the session registry.

Drives the motor through the requested PWM steps (default 40/60/80, 60 s each),
records to the bench history DB, and appends a registry entry with the exact
sample-timestamp interval so the Faz B/C builders can label it.

Signal quality (App/AI/signal_quality.py) is computed after recording and
stored in raw/<id>.json: encoder dropouts, 12 V supply loss and sensor errors
become marked intervals instead of discarding the whole session.  A session is
rejected only when it cannot be used: fault, reboot, motor not driven, or more
than half of a phase lost to supply loss / sensor errors.

Single UART owner: stop the edge before running this.
"""
import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from App.AI.signal_quality import load_signals, quality_block  # noqa: E402
from App.PC import DeviceClient  # noqa: E402
from App.PC.device_client import CommandError  # noqa: E402

DB = ROOT / 'App/Data/bench-history.sqlite'
REGISTRY = ROOT / 'App/AI/work/faz-c-veri-v1/sessions.json'
# samples PK is (device, boot, record): filter on device too so lookups use the
# index instead of a full table scan that can stall the heartbeat (LINK fault).
DEVICE = '004100173235510c36363436'


def sensor_health(client):
    """ADXL(1)/INA(2)/BME(4) must be initialised and returning valid samples."""
    bad = []
    for sensor in (1, 2, 4):
        try:
            d = client.diagnostics(sensor)
        except Exception:
            continue
        if d.get('init_status', 0) != 0 or d.get('last_status', 0) != 0:
            bad.append(dict(sensor=sensor, init=d.get('init_status'),
                            last=d.get('last_status'), errors=d.get('errors', 0)))
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--class', dest='class_code', default='healthy')
    parser.add_argument('--steps', default='40,60,80')
    parser.add_argument('--hold', type=float, default=60.0)
    parser.add_argument('--registry', type=Path, default=REGISTRY)
    parser.add_argument('--notes', default='')
    parser.add_argument('--setup', default='{"mount": "free_standing", "load": "none"}',
                        help='JSON object stored as the session setup (mount, ADXL placement, mass, ...)')
    parser.add_argument('--no-encoder', action='store_true',
                        help='disable the encoder channel for this boot (sensor_mask=15) when the '
                             'encoder is absent or broken; speed features are then missing')
    parser.add_argument('--max-lost-fraction', type=float, default=0.5,
                        help='reject when supply loss + sensor errors cover more than this '
                             'fraction of any phase')
    args = parser.parse_args()

    setup = json.loads(args.setup)
    if not isinstance(setup, dict):
        parser.error('--setup must be a JSON object')
    registry = json.loads(args.registry.read_text())
    if any(s['session_id'] == args.session_id for s in registry['sessions']):
        print('session id already exists:', args.session_id, flush=True)
        return 2

    steps = [int(x) for x in args.steps.split(',') if x.strip()]
    phases = []
    with DeviceClient('/dev/ttyUSB0', str(DB), 'bench-004100173235510c36363436',
                      'motor', 'bench:v2', discovery_timeout=10) as client:
        client.request('clear')
        sensor_mask = 15 if args.no_encoder else 31
        client.configure('sensor_mask', sensor_mask)
        actual = client.configuration()['configuration']['sensor_mask']
        if actual != sensor_mask:
            print('CONFIG_ERROR: sensor_mask is', actual, 'expected', sensor_mask, flush=True)
            return 2
        client.request('start')
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            client.poll(0.1)
        boot_now = client.boot
        con = sqlite3.connect(str(DB))
        before = con.execute('select count(*) from samples where device=? and boot=?', (DEVICE, boot_now)).fetchone()[0]
        con.close()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            client.poll(0.1)
        con = sqlite3.connect(str(DB))
        after = con.execute('select count(*) from samples where device=? and boot=?', (DEVICE, boot_now)).fetchone()[0]
        con.close()
        if after <= before:
            print('NO_STREAM: yeni örnek gelmiyor; board reset gerekli', flush=True)
            return
        bad = sensor_health(client)
        if bad:
            print('SENSOR_ERROR: ADXL/INA/BME veri göndermiyor; '
                  'board reset / sensör konnektörü kontrolü gerekli:', bad, flush=True)
            return

        con = sqlite3.connect(str(DB))
        for duty in steps:
            state = client.status()
            if state['state_name'] == 'FAULTED':
                print('device FAULTED before phase', duty, '- clearing', flush=True)
                client.request('clear')
            if not client.owns_arm:
                client.request('arm')
            boot_started = client.boot
            record_start = con.execute('select coalesce(max(record),0) from samples where device=? and boot=?',
                                       (DEVICE, boot_started)).fetchone()[0]
            if duty:
                try:
                    client.request('duty', duty * 100)
                except CommandError as exc:
                    print('duty failed:', exc, '- clearing/re-arming and retrying', flush=True)
                    client.request('clear')
                    client.request('arm')
                    client.request('duty', duty * 100)
            deadline = time.monotonic() + args.hold
            while time.monotonic() < deadline:
                client.poll(0.02)   # frequent heartbeat under sample load
            end_state = client.status()
            boot_ended = client.boot
            record_end = con.execute('select coalesce(max(record),0) from samples where device=? and boot=?',
                                     (DEVICE, boot_ended)).fetchone()[0]
            times = con.execute(
                'select min(timestamp_us),max(timestamp_us) from samples '
                'where device=? and boot=? and record>? and record<=?',
                (DEVICE, boot_ended, record_start, record_end)).fetchone()
            phases.append(dict(duty=duty, start_us=times[0], end_us=times[1],
                               records=(record_start, record_end),
                               boot=boot_ended, boot_started=boot_started,
                               faults=end_state['faults']))
            print('phase', duty, 'boot', boot_started, '->', boot_ended,
                  'records', record_start, record_end, 'us', times, flush=True)
        con.close()
        try:
            client.request('duty', 0)
            client.request('stop')
        except RuntimeError:
            pass

    invalid = [dict(duty=p['duty'], reason='boot_changed') for p in phases
               if p['boot_started'] != p['boot']]
    invalid += [dict(duty=p['duty'], reason='fault', faults=p['faults']) for p in phases
                if p['faults']]
    if invalid:
        print('INVALID session (fault or boot change):', invalid, flush=True)
        print('not registered; fix the setup / reset and retry', flush=True)
        return 2

    boots = {p['boot'] for p in phases}
    if len(boots) != 1:
        print('INVALID session: device rebooted between phases', boots, flush=True)
        return 2
    boot = boots.pop()

    start_us = min(p['start_us'] for p in phases)
    end_us = max(p['end_us'] for p in phases)
    phases_meta = []
    previous_end = 0
    for p in sorted(phases, key=lambda item: item['start_us']):
        start_ms = max(p['start_us'] // 1000, previous_end)
        end_ms = max(p['end_us'] // 1000, start_ms + 1)
        phases_meta.append(dict(duty_percent=p['duty'],
                                start_device_ms=start_ms, end_device_ms=end_ms))
        previous_end = end_ms
    raw_doc = dict(
        schema='faz-c-raw-session-v1', session_id=args.session_id,
        class_code=args.class_code, pwm_steps=steps, hold_s=args.hold,
        device=registry['device'], boot=boot, phases=phases_meta,
        sensor_mask=15 if args.no_encoder else 31)

    con = sqlite3.connect(str(DB))
    raw_doc['quality'] = quality = quality_block(con, DEVICE, raw_doc)
    problems = []
    for meta, summary in zip(phases_meta, quality['phases']):
        lost = summary['supply_loss'] + summary['sensor_error']
        if lost > args.max_lost_fraction:
            problems.append(dict(duty=meta['duty_percent'], reason='supply_loss/sensor_error',
                                 fraction=round(lost, 3)))
        if meta['duty_percent']:
            _, ina, _ = load_signals(con, DEVICE, boot, meta['start_device_ms'] * 1000 + 3_000_000,
                                     meta['end_device_ms'] * 1000)
            currents = sorted(current for _, current, _ in ina)
            if not currents or currents[len(currents) // 2] < 0.015:
                problems.append(dict(duty=meta['duty_percent'], reason='motor_not_driven',
                                     median_a=currents[len(currents) // 2] if currents else None))
        flags = {k: v for k, v in summary.items() if k != 'duty_percent' and v}
        print('quality', meta['duty_percent'], '%', flags or 'ok', flush=True)
    con.close()
    if problems:
        print('INVALID session (not usable):', problems, flush=True)
        print('not registered; data stays in the bench DB', flush=True)
        return 2

    registry['sessions'].append(dict(
        session_id=args.session_id,
        **{'class': args.class_code},
        boot=boot,
        start_us=start_us,
        end_us=end_us,
        pwm_steps=steps,
        setup=setup,
        operator='RA',
        created_utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
        notes=args.notes or 'recorded by record_session.py'))
    args.registry.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + '\n')
    raw_dir = args.registry.parent / 'raw'
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / (args.session_id + '.json')).write_text(json.dumps(raw_doc, indent=2) + '\n')
    print('registered', args.session_id, 'boot', boot, 'start_us', start_us,
          'end_us', end_us, 'duration_s', round((end_us - start_us) / 1e6, 1), flush=True)


if __name__ == '__main__':
    main()
