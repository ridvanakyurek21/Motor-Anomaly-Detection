"""Chaos/soak test against the running emulator server (firmware twin) over HTTP.

Random user actions + injected board/link faults; checks safety invariants after every step.

    tools/app_start.sh --emulator healthy-10          # (NO_TUNNEL=1 is enough)
    MOTORSCOPE_PIN=<pin> python3 tools/app_chaos.py 25 1     # minutes, random seed

Never against a real board: it starts and stops the motor at random."""
import os
import json, random, sys, time, urllib.request, collections

B = os.environ.get('MOTORSCOPE_TEST_URL', 'http://localhost:8800').rstrip('/')
CF = os.environ.get('MOTORSCOPE_TEST_CONTROL', 'App/Data/server-emulator/control.txt')
PIN = os.environ.get('MOTORSCOPE_PIN', '')
MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 25
rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
violations, events = [], collections.Counter()
red_labels, red_detail = collections.Counter(), []
slow = []


def req(path, body=None, timeout=10):
    t = time.time()
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(B + path, data, {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            out = x.status, json.load(x)
    except urllib.error.HTTPError as e:
        out = e.code, json.load(e)
    dt = time.time() - t
    if dt > 1.0:
        slow.append((round(dt, 2), path))
    return out


if req('/api/info')[1].get('mode') != 'emulator':
    sys.exit('yalnız --emulator sunucusuna karşı çalışır (gerçek kartta motoru rastgele döndürür)')
tok = req('/api/login', {'pin': PIN})[1]['token']


def cur():
    return req('/api/live?since=999999999&token=' + tok)[1]['current']


def ctl(action, duty=None):
    return req('/api/control', dict(token=tok, action=action, duty=duty))


def emu(cmd):
    with open(CF, 'a') as f:
        f.write(cmd + '\n')
    events['emu:' + cmd.split()[0]] += 1


def bad(msg):
    c = cur()
    violations.append('%s | %s | %s' % (time.strftime('%H:%M:%S'), msg, json.dumps(
        dict(motor=c['motor'], msg=c['message']), ensure_ascii=False)[:300]))
    print('!!', violations[-1], flush=True)


def keep(seconds):
    """Poll like the app does (2 Hz) for some seconds; returns the statuses seen."""
    st = []
    end = time.time() + seconds
    while time.time() < end:
        c = cur()
        st.append((c['status'], c['motor']['state'], c['motor']['duty']))
        if c['status'] == 'anomaly':
            red_labels[tuple(sorted(l['name'] for l in c['labels']))] += 1
            red_detail.append((time.strftime('%H:%M:%S'), c['motor']['duty'], [l['name'] for l in c['labels']],
                               [r['text'][:120] for r in c['reasons']][:2], c['ai'].get('top', [])[:2]))
        time.sleep(0.5)
    return st


def wait_state(pred, seconds):
    end = time.time() + seconds
    while time.time() < end:
        c = cur()
        if pred(c):
            return c
        time.sleep(0.5)
    return None


def ensure_ready(seconds=60):
    c = wait_state(lambda c: c['motor']['state'] in ('ready', 'running'), seconds)
    if c is None:
        bad('not ready within %d s' % seconds)
        return False
    return True


# make sure the monitor is calibrated (after the server has connected to the board)
ensure_ready(90)
c = cur()
if not c['motor']['calibrated']:
    print('kalibrasyon...', flush=True)
    code, r = ctl('calibrate')
    if code != 200 or not r.get('ok'):
        sys.exit('kalibrasyon başlatılamadı: %s' % r)
    wait_state(lambda c: c['motor']['state'] == 'calibrating', 10)
    wait_state(lambda c: c['motor']['state'] != 'calibrating', 150)
    if not cur()['motor']['calibrated']:
        bad('calibration failed')

healthy_red = 0
healthy_ticks = 0
t_end = time.time() + MINUTES * 60
step = 0
while time.time() < t_end:
    step += 1
    if not ensure_ready():
        emu('i2c on'); emu('noise 0'); keep(5)
        continue
    act = rng.choices(['run', 'stop', 'estop', 'noise', 'i2c', 'fault', 'reboot', 'silent_app', 'quick',
                       'odd_duty', 'spam'], [30, 8, 6, 8, 5, 4, 3, 5, 6, 4, 4])[0]
    events[act] += 1
    if act == 'run':
        d = rng.choice([40, 60, 80])
        code, r = ctl('speed', d)
        if code != 200:
            bad('speed %d refused: %s' % (d, r))
            continue
        st = keep(rng.uniform(15, 40))
        mon = [s for s in st if s[1] == 'running']
        healthy_ticks += len(mon)
        reds = sum(s[0] == 'anomaly' for s in mon)
        healthy_red += reds
        if reds:
            print('  kırmızı (sağlıklı kayıt): %d tick @%d%%: %s' % (reds, d, cur().get('labels')), flush=True)
    elif act == 'stop':
        req('/api/stop', {})
        if not wait_state(lambda c: c['motor']['duty'] == 0, 2):
            bad('stop not applied within 2 s')
    elif act == 'estop':
        req('/api/estop', {})
        if not wait_state(lambda c: c['motor']['duty'] == 0, 2):
            bad('estop not applied within 2 s')
        time.sleep(1.1)
    elif act == 'noise':
        ber = rng.choice(['1e-5', '1e-4', '3e-4'])
        ctl('speed', 60)
        emu('noise ' + ber)
        st = keep(20)
        emu('noise 0')
        if ber != '3e-4' and not all(s[1] in ('running',) for s in st[4:]):
            bad('noise %s interrupted the run: %s' % (ber, collections.Counter(s[1] for s in st)))
        keep(5)
    elif act == 'i2c':
        ctl('speed', 40)
        keep(5)
        emu(rng.choice(['i2c off', 'i2c silent']))
        c = wait_state(lambda c: c['motor']['duty'] == 0, 8)
        if c is None:
            bad('I2C failure: motor not stopped within 8 s')
        keep(4)
        emu('i2c on')
        ensure_ready(90)
    elif act == 'fault':
        ctl('speed', 60)
        keep(3)
        emu('fault 4')
        if not wait_state(lambda c: c['motor']['duty'] == 0, 3):
            bad('driver fault: duty not 0 within 3 s')
        keep(3)
        code, r = ctl('speed', 40)
        if code != 200:
            # the real firmware (--engine fwsim) keeps a lost TIM1 output as a driver fault until the board is
            # reset; the server then resets it: allowed, but the motor must be startable once it is ready again
            ensure_ready(90)
            code, r = ctl('speed', 40)
        if code != 200:
            bad('restart after driver fault refused: %s' % r)
        keep(5)
    elif act == 'reboot':
        ctl('speed', 40)
        keep(3)
        emu('reboot')
        if not wait_state(lambda c: c['motor']['duty'] == 0, 5):
            bad('board reboot: duty not 0 within 5 s')
        ensure_ready(60)
    elif act == 'silent_app':
        ctl('speed', 40)
        keep(2)
        gap = rng.choice([3, 8, 12, 20])
        time.sleep(gap)                         # app silent (no token polls)
        c = cur()
        if gap >= 17 and c['motor']['duty'] != 0:
            bad('dead man did not stop after %d s silence' % gap)
        if gap <= 12 and c['motor']['duty'] == 0:
            bad('dead man stopped after only %d s silence' % gap)
    elif act == 'quick':
        ctl('speed', 60); keep(3)
        req('/api/stop', {}); time.sleep(rng.uniform(0.2, 2.5))
        ctl('speed', rng.choice([40, 80]))
        st = keep(12)
        if any(s[0] == 'anomaly' for s in st):
            bad('quick restart produced red: %s' % cur().get('labels'))
    elif act == 'odd_duty':
        d = rng.choice([0, 1, 25, 55, 99, 100, 101, -5])
        code, r = ctl('speed', d)
        if d in (101, -5) and code == 200:
            bad('duty %d accepted' % d)
        keep(5)
        if d not in (101, -5):
            c = cur()
            if code == 200 and c['motor']['duty'] != d and not (d == 0 and c['motor']['duty'] == 0):
                bad('duty %d accepted but motor at %s' % (d, c['motor']['duty']))
    elif act == 'spam':
        for _ in range(20):
            ctl('speed', rng.choice([40, 60, 80]))
        req('/api/stop', {})
        if not wait_state(lambda c: c['motor']['duty'] == 0, 2):
            bad('stop after command spam not applied within 2 s')
        time.sleep(1)
        if cur()['motor']['duty'] != 0:
            bad('a spammed command ran after the stop')
    if step % 10 == 0:
        print('%s adım %d, ihlal %d, %s' % (time.strftime('%H:%M:%S'), step, len(violations), dict(events)),
              flush=True)

req('/api/stop', {})
emu('noise 0'); emu('i2c on')
print('\n=== SONUÇ ===')
print('adım', step, 'olaylar', dict(events))
print('sağlıklı izleme: %d tick, kırmızı %d' % (healthy_ticks, healthy_red))
print('kırmızı etiketler (tüm adımlar):', dict(red_labels))
for d in red_detail[:40]:
    print('   ', d)
print('yavaş istekler (>1 s):', len(slow), sorted(slow, reverse=True)[:5])
print('İHLALLER:', len(violations))
for v in violations:
    print('  ', v)

# A failed invariant must fail automation as well as the printed report.
sys.exit(1 if violations else 0)
