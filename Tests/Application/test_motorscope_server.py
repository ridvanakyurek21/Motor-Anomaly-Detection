"""MotorScope app server: PIN/token, safety rules, API, replay, and the board worker against a FAKE board.

No test opens the UART or touches the motor.
"""
import json
import math
import os
import random
import sqlite3
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from App.Server import core, device
from App.Server.app import create_app


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeBoard:
    """Stands in for DeviceClient: writes synthetic sensor rows into the gateway schema on every poll."""

    def __init__(self, path):
        self.database = path
        self.boot = 7
        self.gateway = types.SimpleNamespace(store=types.SimpleNamespace(device_id='fake'), endpoint=None)
        self.owns_arm = False
        self.duty = 0.0
        self.log = []
        self.i2c_dead = False
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS samples(device TEXT, boot INTEGER, record INTEGER, installation '
                        'TEXT, sensor INTEGER, flags INTEGER, timestamp_us INTEGER, sensor_sequence INTEGER, status '
                        'INTEGER, v0 INTEGER, v1 INTEGER, v2 INTEGER, raw BLOB, received_utc_ns INTEGER)')
        self.db.commit()
        self.t0 = time.monotonic()
        self.next = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
        self.rec = 0
        self.seq = {1: 0, 2: 0, 3: 0, 4: 0}
        self.rng = random.Random(1)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @property
    def state(self):
        return 2 if self.duty else (1 if self.owns_arm else 0)

    def request(self, op, arg=None, timeout=3):
        self.log.append((op, arg))
        if op == 'arm':
            self.owns_arm = True
        elif op == 'duty':
            self.duty = arg / 100
        elif op in ('stop', 'estop'):
            self.duty, self.owns_arm = 0.0, False

    def configure(self, key, value):
        self.log.append(('configure', key))

    def status(self):
        return dict(state_name='RUNNING' if self.duty else 'DISARMED', faults=0)

    def poll(self, timeout):
        time.sleep(timeout)
        now = time.monotonic() - self.t0
        rows = []
        periods = {1: 0.01, 2: 0.1, 3: 0.2, 4: 1.0}
        for sen, per in periods.items():
            if self.i2c_dead and sen in (1, 2, 4):
                continue
            while self.next[sen] <= now:
                t = self.next[sen]
                self.next[sen] += per
                self.rec += 1
                self.seq[sen] += 1
                d = self.duty
                if sen == 1:
                    a = 4 + d * 0.3
                    v = (int(self.rng.gauss(0, a) + 30 * math.sin(2 * math.pi * 1.5 * d / 40 * t)),
                         int(self.rng.gauss(0, a)), int(250 + self.rng.gauss(0, a)))
                elif sen == 2:
                    cur = (0.05 + 0.0015 * d) * (1 + self.rng.gauss(0, 0.01)) if d else 0.002
                    v = (int(cur * 1e6), 12650, int(cur * 12650))
                elif sen == 3:
                    v = (int(28000 + self.rng.gauss(0, 30)), 2100, 10000)
                else:
                    v = (27500, 89300, 33000)
                rows.append(('fake', self.boot, self.rec, 'x', sen, 0, int(t * 1e6), self.seq[sen], 0, *v, b'', 0))
        if rows:
            self.db.executemany('insert into samples values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
            self.db.commit()


def wait(cond, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class TestControl(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = FakeClock()
        self.c = core.Control(os.path.join(self.dir, 'pin.json'), pin='2468', clock=self.clock)

    def test_pin_and_token(self):
        tok, err = self.c.login('2468')
        self.assertIsNone(err)
        self.assertTrue(self.c.check(tok))
        self.assertFalse(self.c.check('nope'))
        self.clock.t += core.TOKEN_S + 1
        self.assertFalse(self.c.check(tok))

    def test_lockout(self):
        for _ in range(core.PIN_TRIES):
            self.assertEqual(self.c.login('0000')[1], 'PIN yanlış')
        tok, err = self.c.login('2468')               # even the right PIN is refused while locked
        self.assertIsNone(tok)
        self.assertIn('bekleyin', err)
        self.clock.t += core.PIN_LOCK_S + 1
        self.assertIsNotNone(self.c.login('2468')[0])

    def test_generated_pin_and_bad_pin(self):
        c = core.Control(os.path.join(self.dir, 'gen.json'))
        self.assertEqual(len(c.generated_pin), 6)
        self.assertIsNotNone(c.login(c.generated_pin)[0])
        self.assertIsNone(core.Control(os.path.join(self.dir, 'gen.json')).generated_pin)   # stored, not regenerated
        with self.assertRaises(ValueError):
            core.Control(os.path.join(self.dir, 'bad.json'), pin='12a')

    def test_keepalive_only_from_the_controlling_client(self):
        a, _ = self.c.login('2468')
        b, _ = self.c.login('2468')
        self.assertTrue(self.c.keepalive_lost())
        self.c.check(a)
        self.assertTrue(self.c.keepalive_lost())          # nobody has taken control yet
        self.c.take_control(a)
        self.assertFalse(self.c.keepalive_lost())
        self.clock.t += core.KEEPALIVE_S - 1
        self.c.check(b)                                   # another viewer with a PIN does not keep it alive
        self.clock.t += 1.1
        self.assertTrue(self.c.keepalive_lost())
        self.c.check(a)
        self.assertFalse(self.c.keepalive_lost())

    def test_duty_limits(self):
        self.assertEqual(core.validate_duty('60'), (60, None))
        for bad in (-10, 101, 'x', None):
            self.assertIsNone(core.validate_duty(bad)[0])


class TestLiveAndAlarms(unittest.TestCase):
    def dec(self, status, labels=()):
        return dict(status=status, labels=list(labels), ai_labels=[], reasons={k: 'neden ' + k for k in labels},
                    hints={}, suspect=[], ai=dict(pct=50.0, partial=False, top=[]), quality=[])

    def test_episode(self):
        live = core.Live()
        m = dict(state='running', duty=60, monitored=True)
        t = 100.0
        for st, lab in [('normal', ())] * 2 + [('anomaly', ('imbalance',))] * 4 + [('normal', ())] * 10:
            pkt = live.update(m, {}, self.dec(st, lab), wall=t)
            t += 0.5
        eps = live.alarms.list()
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]['names'], ['DENGESİZLİK'])
        self.assertFalse(eps[0]['active'])
        self.assertEqual(eps[0]['reason'], 'neden imbalance')
        self.assertEqual(pkt['status_tr'], 'NORMAL')
        snap = live.snapshot(since=pkt['seq'] - 3)
        self.assertEqual(len(snap['points']), 3)

    def test_unmonitored_is_idle(self):
        live = core.Live()
        pkt = live.update(dict(state='running', duty=55, monitored=False), {}, self.dec('anomaly', ('overload',)))
        self.assertEqual(pkt['status'], 'idle')
        self.assertEqual(live.alarms.list(), [])


class FakeWorker:
    def __init__(self):
        self.calls = []

    def submit(self, action, duty=None, owner=None):
        self.calls.append((action, duty))
        return (action != 'calibrate'), 'ok'


class TestApi(unittest.TestCase):
    def setUp(self):
        self.control = core.Control(os.path.join(tempfile.mkdtemp(), 'pin.json'), pin='2468')
        self.worker = FakeWorker()
        self.api = TestClient(create_app(core.Live(), self.control, self.worker))

    def test_control_needs_pin_but_stop_does_not(self):
        self.assertEqual(self.api.post('/api/control', json=dict(action='speed', duty=60)).status_code, 401)
        self.assertEqual(self.api.post('/api/login', json=dict(pin='1111')).status_code, 401)
        self.assertEqual(self.api.post('/api/estop').json()['ok'], True)
        self.assertEqual(self.api.post('/api/stop').json()['ok'], True)
        self.assertEqual(self.api.post('/api/control', json=dict(action='stop')).status_code, 200)
        tok = self.api.post('/api/login', json=dict(pin='2468')).json()['token']
        self.assertEqual(self.api.post('/api/control', json=dict(token=tok, action='speed', duty=60)).status_code, 200)
        self.assertEqual(self.api.post('/api/control', json=dict(token=tok, action='calibrate')).status_code, 409)
        self.assertEqual(self.worker.calls, [('estop', None), ('stop', None), ('stop', None), ('speed', 60),
                                             ('calibrate', None)])
        live = self.api.get('/api/live', params=dict(token=tok)).json()
        self.assertTrue(live['control'])
        self.assertIn('current', live)
        self.assertEqual(self.api.get('/api/info').json()['monitored_duties'], [40, 60, 80])


class TestClientExit(unittest.TestCase):
    """DeviceClient as a context manager: a failing STOP in close() must not replace the exception that ended the
    session (the server picks its recovery by that cause), and the port is closed in every case."""

    def client(self, fail):
        from App.PC.device_client import DeviceClient
        c = DeviceClient.__new__(DeviceClient)
        c.closed = False
        closed = []
        c.port = types.SimpleNamespace(close=lambda: closed.append('port'))
        c.gateway = types.SimpleNamespace(store=types.SimpleNamespace(db=types.SimpleNamespace(
            close=lambda: closed.append('db'))))

        def request(op, timeout=3):
            if fail:
                raise ConnectionError('Device rebooted')
        c.request = request
        return c, closed

    def test_original_exception_kept(self):
        c, closed = self.client(fail=True)
        with self.assertRaises(device.BoardRebooted):
            with c:
                raise device.BoardRebooted()
        self.assertEqual(closed, ['db', 'port'])

    def test_close_error_raised_when_nothing_else(self):
        c, closed = self.client(fail=True)
        with self.assertRaises(ConnectionError):
            with c:
                pass
        self.assertEqual(closed, ['db', 'port'])


class TestFeedRace(unittest.TestCase):
    """The worker feeds samples without the lock; the heartbeat thread may stop the motor meanwhile and clear
    self.cal (emergency stop during calibration).  _feed must not crash the session."""

    def test_cal_cleared_during_feed(self):
        w = device.RealWorker.__new__(device.RealWorker)
        fed = []
        mon = types.SimpleNamespace(push=fed.append, next_tick=None, tick=lambda: None,
                                    pipe=types.SimpleNamespace(latest_us=1_000_000))

        class Racy(dict):
            def __bool__(self):
                w.cal = None                     # the other thread wins right after the check
                return True
        w.cal = Racy(mon=mon)
        w.mon, w.phase_on = None, False
        w._feed({'timestamp_us': 1_000_000, 'sensor': 2})
        self.assertEqual(len(fed), 1)


class TestFeedClock(unittest.TestCase):
    """The server ticks on the monitor's stream clock exactly like the offline evaluation (hybrid.advance): after
    the stream was reset to an earlier time (pipeline restart) the decisions must not freeze until the old tick
    time comes round again."""

    def test_ticks_resume_after_stream_reset(self):
        w = device.RealWorker.__new__(device.RealWorker)
        ticks = []

        class Mon:
            pipe = types.SimpleNamespace(latest_us=0)
            next_tick = None

            def push(self, s):
                self.pipe.latest_us = s['timestamp_us']      # a reset pipeline restarts at the sample time

            def tick(self):
                ticks.append(self.pipe.latest_us)

        w.cal, w.mon, w.phase_on = None, Mon(), True
        for k in range(100):                                  # 0 .. 9.9 s
            w._feed({'timestamp_us': k * 100_000, 'sensor': 2})
        before = len(ticks)
        for k in range(30):                                   # stream restarts at 1 s
            w._feed({'timestamp_us': 1_000_000 + k * 100_000, 'sensor': 2})
        self.assertGreaterEqual(before, 18)
        self.assertGreaterEqual(len(ticks) - before, 5)


class TestApiFuzz(unittest.TestCase):
    """Malformed and hostile requests against the real command validation (Worker.submit, not started: nothing
    reaches a board).  The API must never answer 5xx, never queue an out-of-range speed, and stop/estop must
    always be accepted."""

    def test_validate_duty_edges(self):
        for bad in (float('inf'), float('-inf'), float('nan'), 'abc', None, [], {}, True, -1, 101, 1e308, '1e999'):
            self.assertIsNone(core.validate_duty(bad)[0], bad)
        self.assertEqual(core.validate_duty('60')[0], 60)
        self.assertEqual(core.validate_duty(59.6)[0], 60)

    def test_random_requests(self):
        control = core.Control(os.path.join(tempfile.mkdtemp(), 'pin.json'), pin='246813')
        worker = device.Worker(core.Live(), control)
        worker.motor['state'] = 'ready'
        api = TestClient(create_app(core.Live(), control, worker), raise_server_exceptions=False)
        tok = api.post('/api/login', json=dict(pin='246813')).json()['token']
        rng = random.Random(7)
        duties = [0, 40, 100, -5, 101, 1e9, -1e9, 'NaN', 'Infinity', '-Infinity', '60', 'x', None, True, [], {}, 1e308]
        actions = ['start', 'speed', 'calibrate', 'stop', 'estop', 'scenario', '', 'DROP TABLE', 'x' * 5000, None, 3]
        raw = ['{', 'null', '[]', '{"action": "speed", "duty": Infinity, "token": "%s"}' % tok,
               '{"action": "speed", "duty": NaN, "token": "%s"}' % tok, '{"action": "speed", "duty": 1e999, '
               '"token": "%s"}' % tok, '\xff\xfe', '{"action": {"a": 1}}']
        for i in range(1500):
            k = rng.random()
            if k < 0.15:
                r = api.post('/api/control', content=rng.choice(raw), headers={'content-type': 'application/json'})
            elif k < 0.25:
                r = api.get('/api/live', params=dict(since=rng.choice(['-1', '9' * 30, 'x', '0']),
                                                      token=rng.choice([tok, '', 'x' * 3000, '\u0000'])))
            elif k < 0.32:
                r = api.post('/api/login', json=dict(pin=rng.choice(['', '0' * 10000, '246813', '\u00e7', 1, None])))
            else:
                body = dict(action=rng.choice(actions), duty=rng.choice(duties),
                            token=rng.choice([tok, tok, '', 'bad', None]))
                r = api.post('/api/control', content=json.dumps(body, allow_nan=True),
                             headers={'content-type': 'application/json'})
            self.assertLess(r.status_code, 500, (i, r.status_code, r.text[:200]))
            if worker.motor['state'] == 'ready' and time.monotonic() - worker.stop_wall < 1.0:
                worker.stop_wall = -10.0                    # keep motion commands reachable
        queued = []
        while not worker.cmds.empty():
            queued.append(worker.cmds.get_nowait())
        speeds = [arg[0] for a, arg in queued if a == 'speed']
        self.assertTrue(speeds and all(isinstance(d, int) and 1 <= d <= core.MAX_DUTY for d in speeds), speeds[:20])
        self.assertTrue(any(a == 'estop' for a, _ in queued))
        self.assertEqual(api.post('/api/estop').status_code, 200)
        self.assertEqual(api.post('/api/stop').status_code, 200)


@unittest.skip("kayıtlı bench-history arşivi depoda yok")
class TestVirtualMotor(unittest.TestCase):
    """Replay = virtual motor: the commanded speed selects the recorded segment of that speed."""

    def test_follows_commands(self):
        live = core.Live()
        w = device.ReplayWorker(live, None, 'healthy-10,overload-01', speed=100)
        w.start()
        try:
            self.assertTrue(wait(lambda: w.motor['state'] == 'replay' and w.scn, 300))
            names = {x['id']: x for x in w.scenario_list()}
            self.assertEqual(set(names), {'healthy-10', 'overload-01'})
            self.assertEqual(names['healthy-10']['duties'], [40, 60, 80])
            cur = lambda: live.snapshot()['current']
            self.assertTrue(wait(lambda: cur()['motor']['duty'] == 40 and cur()['status'] != 'idle', 10))

            def mean_current(n=10):
                vals = []
                end = time.monotonic() + 10
                last = 0
                while len(vals) < n and time.monotonic() < end:
                    c = cur()
                    if c['seq'] != last and c['sensors']['current_ma']:
                        vals.append(c['sensors']['current_ma'])
                        last = c['seq']
                    time.sleep(0.004)
                return sum(vals) / len(vals)
            i40 = mean_current()
            self.assertTrue(w.submit('speed', 80)[0])
            time.sleep(0.3)                                    # past the speed-change transient
            self.assertEqual(w.frames[w.pos - 1][0]['duty'], 80)  # playing the recorded 80 % segment
            i80 = mean_current()
            self.assertGreater(i80, i40 * 1.2)
            self.assertTrue(cur()['motor']['monitored'])
            ok, msg = w.submit('speed', 55)
            self.assertTrue(ok)
            self.assertIn('kayıtta yok', msg)
            self.assertTrue(wait(lambda: cur()['motor']['duty'] == 55 and not cur()['motor']['monitored'], 5))
            self.assertEqual(cur()['status'], 'idle')
            w.submit('estop')
            self.assertTrue(wait(lambda: cur()['motor']['duty'] == 0, 5))
            self.assertTrue(wait(lambda: (cur()['sensors']['current_ma'] or 99) < 5, 5))
            self.assertTrue(w.set_scenario('overload-01')[0])
            self.assertFalse(w.set_scenario('nope')[0])
            w.submit('speed', 60)
            self.assertTrue(wait(lambda: cur()['motor'].get('scenario') == 'overload-01'
                                 and cur()['motor']['duty'] == 60, 5))
            self.assertFalse(w.submit('calibrate')[0])
        finally:
            w.shutdown()


class BoardMixin:
    rules = None

    def make(self, cal_s=1.0, calibration_file=None):
        tmp = tempfile.mkdtemp()
        self.board = FakeBoard(os.path.join(tmp, 'live.sqlite'))
        self.live = core.Live()
        self.control = core.Control(os.path.join(tmp, 'pin.json'), pin='2468')
        self.token = self.control.login('2468')[0]
        self.control.take_control(self.token)
        w = device.RealWorker(self.live, self.control, client_factory=lambda: self.board, cal_s=cal_s,
                              calibration_file=calibration_file or os.path.join(tmp, 'cal.json'),
                              rules=types.SimpleNamespace() if self.rules is None else self.rules)
        w.vs = {'coefficients': [0, 0, 0]}
        self.worker = w
        self.addCleanup(w.shutdown)
        w.start()
        self.assertTrue(wait(lambda: w.motor['state'] == 'ready'))
        return w

    def keep(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.control.check(self.token)
            time.sleep(0.2)



class TestRealWorkerWithFakeBoard(BoardMixin, unittest.TestCase):
    def test_start_stop_estop_without_calibration(self):
        w = self.make()
        self.control.check(self.token)
        self.assertTrue(w.submit('start', 60)[0])
        self.assertTrue(wait(lambda: self.board.duty == 60))
        self.assertEqual(w.motor['state'], 'running')
        self.assertFalse(w.motor['monitored'])                     # no calibration yet: values only
        self.assertTrue(w.submit('estop')[0])
        self.assertTrue(wait(lambda: ('estop', None) in self.board.log))
        self.assertEqual(self.board.duty, 0)
        self.assertFalse(w.submit('speed', 120)[0])

    def test_motion_queued_before_a_stop_never_runs(self):
        w = self.make()
        self.control.check(self.token)
        with w.lock:                                    # worker busy: both commands wait in the queue
            self.assertTrue(w.submit('speed', 60)[0])
            self.assertTrue(w.submit('stop')[0])
        time.sleep(0.5)
        self.assertNotIn(('duty', 6000), self.board.log)
        self.assertEqual(self.board.duty, 0)
        self.assertTrue(w.submit('speed', 40)[0])       # a fresh command after the stop works
        self.assertTrue(wait(lambda: self.board.duty == 40))
        w.submit('stop')

    def test_stop_is_not_held_up_by_an_unanswered_speed_command(self):
        # the board stops answering DUTY (link half-broken): set_duty retries, but a user stop must take effect
        # after the current attempt, not after all retries (5 x timeout, ~15-30 s with a real link)
        w = self.make()
        self.control.check(self.token)
        orig = self.board.request

        def request(op, arg=None, timeout=3):
            if op == 'duty' and arg:
                self.board.log.append(('duty-timeout', arg))
                time.sleep(0.4)
                raise TimeoutError('No command result')
            return orig(op, arg, timeout)
        self.board.request = request
        self.assertTrue(w.submit('speed', 60)[0])
        self.assertTrue(wait(lambda: ('duty-timeout', 6000) in self.board.log))
        t0 = time.monotonic()
        self.assertTrue(w.submit('stop')[0])
        self.assertTrue(wait(lambda: ('stop', None) in self.board.log, 5))
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertLessEqual(sum(1 for e in self.board.log if e[0] == 'duty-timeout'), 2)

    def test_deferred_commands_keep_their_order(self):
        w = self.make()
        self.control.check(self.token)
        with w.lock:
            for d in (40, 60, 80):
                w.submit('speed', d)
        self.assertTrue(wait(lambda: self.board.duty == 80))
        duties = [a for op, a in self.board.log if op == 'duty' and a]
        self.assertEqual(duties[-3:], [4000, 6000, 8000])
        w.submit('stop')

    def test_rejected_command_does_not_take_over_the_dead_man(self):
        w = self.make()
        other = self.control.login('2468')[0]
        with mock.patch.object(core, 'KEEPALIVE_S', 1.0):
            self.control.check(self.token)
            w.submit('speed', 40, owner=self.token)
            self.assertTrue(wait(lambda: self.board.duty == 40))
            self.assertFalse(w.submit('speed', 300, owner=other)[0])   # rejected: no ownership
            end = time.monotonic() + 3
            while time.monotonic() < end and self.board.duty:
                self.control.check(other)                # only the other app keeps polling
                time.sleep(0.1)
            self.assertEqual(self.board.duty, 0)

    def test_dead_man_stops_motor(self):
        w = self.make()
        with mock.patch.object(core, 'KEEPALIVE_S', 1.0):
            self.control.check(self.token)
            w.submit('speed', 40)
            self.assertTrue(wait(lambda: self.board.duty == 40))
            self.assertTrue(wait(lambda: self.board.duty == 0, 5))
        self.assertIn('koptu', w.message)
        self.assertEqual(w.motor['duty'], 0)

    def test_unconfirmed_stop_in_heartbeat_thread_stops_heartbeats(self):
        """The heartbeat thread applies a stop the board never confirms: it must stop polling at once (no more
        heartbeats -> the firmware faults the motor within 500 ms) and flag the session as failed."""
        tmp = tempfile.mkdtemp()
        board = FakeBoard(os.path.join(tmp, 'live.sqlite'))
        polls = []

        class Deaf:
            def request(self, op, arg=None, timeout=3):
                raise TimeoutError('no reply')

            def poll(self, t):
                polls.append(time.monotonic())
                time.sleep(t)
        control = core.Control(os.path.join(tmp, 'pin.json'), pin='2468')
        w = device.RealWorker(core.Live(), control, client_factory=lambda: board, cal_s=1.0,
                              calibration_file=os.path.join(tmp, 'cal.json'), rules=types.SimpleNamespace())
        w.motor['duty'] = 40
        w.cal, w.deferred = None, []
        w.urgent.set()                                   # a stop arrived while the worker is busy
        hb = w._start_heartbeat(Deaf())
        self.addCleanup(hb.set)
        self.assertTrue(wait(lambda: w.stop_failed is not None, 10))
        n = len(polls)
        time.sleep(0.5)
        self.assertEqual(len(polls), n, 'heartbeat thread keeps polling after an unconfirmed stop')

    def test_speed_refused_while_calibration_is_queued(self):
        w = self.make(cal_s=1.0)
        self.control.check(self.token)
        with w.lock:                                     # the worker has not taken the calibration yet
            self.assertTrue(w.submit('calibrate', owner=self.token)[0])
            ok, msg = w.submit('speed', 60, owner=self.token)
            self.assertFalse(ok)
            self.assertIn('kalibrasyon', msg)
            self.assertFalse(w.submit('calibrate', owner=self.token)[0])
        self.assertTrue(wait(lambda: w.motor['state'] == 'calibrating'))
        w.submit('stop')
        self.assertTrue(wait(lambda: w.motor['state'] == 'ready'))
        self.control.check(self.token)
        self.assertTrue(w.submit('speed', 60, owner=self.token)[0])   # not refused forever
        self.assertTrue(wait(lambda: self.board.duty == 60))

    def test_rejected_command_does_not_feed_the_dead_man(self):
        w = self.make()
        with mock.patch.object(core, 'KEEPALIVE_S', 1.5):
            self.control.check(self.token)
            self.assertTrue(w.submit('speed', 40, owner=self.token)[0])
            self.assertTrue(wait(lambda: self.board.duty == 40))
            end = time.monotonic() + 4                   # the app only sends (bogus) commands, never polls
            while time.monotonic() < end and self.board.duty:
                self.assertTrue(self.control.check(self.token, keepalive=False))
                time.sleep(0.2)
            self.assertEqual(self.board.duty, 0)

    def test_dead_man_after_estop_is_a_plain_stop(self):
        """An emergency stop handled by the worker must not turn a later dead-man stop into an ESTOP."""
        w = self.make()
        with mock.patch.object(core, 'KEEPALIVE_S', 1.0):
            self.control.check(self.token)
            self.assertTrue(w.submit('speed', 40, owner=self.token)[0])
            self.assertTrue(wait(lambda: self.board.duty == 40))
            w.submit('estop')
            self.assertTrue(wait(lambda: self.board.duty == 0))
            time.sleep(1.2)                                  # estop cooldown
            self.assertFalse(w.urgent_estop)                 # the heartbeat thread would send ESTOP again
            self.control.check(self.token)
            self.assertTrue(w.submit('speed', 40, owner=self.token)[0])
            self.assertTrue(wait(lambda: self.board.duty == 40))
            n = len(self.board.log)
            self.assertTrue(wait(lambda: self.board.duty == 0, 5))   # dead man
            time.sleep(0.3)
        self.assertNotIn('estop', [x[0] if isinstance(x, tuple) else x for x in self.board.log[n:]], self.board.log[n:])

    def test_quick_restart_does_not_flag_slow_sensor(self):
        """Stop, then restart within 3 s: the 1 Hz BME280 must not look missing (stale health history)."""
        from App.AI.fazd_v3 import hybrid
        pipe = hybrid.Pipeline(None, None, use_encoder=False)
        def feed(t0, t1):
            for t in range(t0, t1, 10_000):
                pipe.push(dict(boot=1, timestamp_us=t, sensor=1, status=0, sequence=t, flags=0,
                               values=dict(x_raw=0, y_raw=0, z_raw=256)))
                if t % 1_000_000 == 500_000:
                    pipe.push(dict(boot=1, timestamp_us=t, sensor=4, status=0, sequence=t, flags=0,
                                   values=dict(temperature_c=20.0, humidity=40.0, pressure_pa=1e5)))
                if t % 100_000 == 0:
                    pipe.push(dict(boot=1, timestamp_us=t, sensor=2, status=0, sequence=t, flags=0,
                                   values=dict(current_a=0.05, voltage_v=12.0)))
                if t % 200_000 == 0:
                    pipe.push(dict(boot=1, timestamp_us=t, sensor=3, status=0, sequence=t, flags=0,
                                   values=dict(temperature_c=30.0, adc_code=2000)))
        feed(0, 10_000_010)                              # running; last BME at 9.5 s
        mon = mock.MagicMock(pipe=pipe)
        w = device.RealWorker.__new__(device.RealWorker)
        w.latest_t = 12_600_000                          # stopped 2.5 s (samples not fed), restart
        w._begin(mon, 40, True)
        feed(12_600_000, 13_400_000)                     # next BME only at 13.5 s
        self.assertEqual(pipe.sensor_faults(), [])

    def test_calibration_survives_a_short_network_stall(self):
        w = self.make(cal_s=30.0)
        self.control.check(self.token)
        with mock.patch.object(device.v31, 'make_monitor') as mk, mock.patch.object(core, 'KEEPALIVE_S', 2.0), \
                mock.patch.object(core, 'CAL_KEEPALIVE_S', 6.0):
            mon = mock.MagicMock()
            mon.pipe.latest_us = 0
            mon.next_tick = None
            mon.tick.return_value = None
            mk.return_value = mon
            self.assertTrue(w.submit('calibrate', owner=self.token)[0])
            self.assertTrue(wait(lambda: self.board.duty == 40))
            time.sleep(core.KEEPALIVE_S + 1.5)          # app silent longer than the running dead man
            self.assertEqual(self.board.duty, 40)
            self.assertEqual(w.motor['state'], 'calibrating')
            self.assertTrue(wait(lambda: self.board.duty == 0, core.CAL_KEEPALIVE_S + 3))   # but not forever
            self.assertIn('koptu', w.message)

    def test_calibration_blocks_speed_and_rejects_short_run(self):
        w = self.make(cal_s=1.0)
        self.control.check(self.token)
        with mock.patch.object(device.v31, 'make_monitor') as mk:
            mon = mock.MagicMock()
            mon.pipe.latest_us = 0
            mon.next_tick = None
            mon.tick.return_value = None
            mon.finish_commissioning.return_value = ['%40: yalnız 0 pencere']
            mk.return_value = mon
            self.assertTrue(w.submit('calibrate')[0])
            self.assertTrue(wait(lambda: w.motor['state'] == 'calibrating'))
            self.assertFalse(w.submit('speed', 60)[0])
            duties = set()
            self.assertTrue(wait(lambda: duties.add(self.board.duty) or w.motor['state'] == 'ready', 8))
        self.assertTrue({40, 60, 80} <= duties)
        self.assertIn('kalibrasyon geçersiz', w.message)
        self.assertEqual(self.board.duty, 0)
        phases = [c.args[0] for c in mon.begin_phase.call_args_list]
        self.assertEqual(phases, [40, 60, 80])
        self.assertTrue(all(c.args[1] > 0 for c in mon.begin_phase.call_args_list))   # board time, not 0

    def test_i2c_lock_stops_motor(self):
        w = self.make()
        with mock.patch('App.AI.tools.fazd_v3_live.stlink_reset', return_value=True) as reset:
            self.control.check(self.token)
            w.submit('speed', 40)
            self.assertTrue(wait(lambda: self.board.duty == 40))
            self.board.i2c_dead = True
            self.keep(0.1)
            self.assertTrue(wait(lambda: w.motor['state'] == 'error', 8))
            self.assertEqual(self.board.duty, 0)
            self.assertTrue(wait(lambda: reset.called, 3))
        self.assertIn('I2C', w.message)


class TestRealWorkerMonitoring(BoardMixin, unittest.TestCase):
    """Real v3.1 monitor with a calibration from a recorded healthy session, fed by the fake board."""

    @unittest.skip("kayıtlı bench-history arşivi depoda yok")
    def test_monitored_decisions(self):
        from App.AI.tools import fazd_v3_hybrid_eval as E
        import json
        c = E.commission('healthy-06')
        tmp = tempfile.mkdtemp()
        cal = os.path.join(tmp, 'cal.json')
        with open(cal, 'w') as f:
            json.dump(dict(saved='test', state=c['state']), f, default=float)
        self.rules = E.rules_excluding(('healthy-06',))
        t = self
        w = t.make(calibration_file=cal)
        w.vs = E.ctx()['vs']
        self.assertTrue(w.motor['calibrated'])
        t.control.check(t.token)
        w.submit('speed', 40)
        self.assertTrue(wait(lambda: w.motor['monitored'], 5))
        t.keep(6)
        cur = t.live.snapshot()['current']
        self.assertIn(cur['status'], ('normal', 'suspect', 'anomaly'))
        self.assertEqual(cur['motor']['duty'], 40)
        self.assertIsNotNone(cur['sensors']['current_ma'])
        w.submit('stop')
        self.assertTrue(wait(lambda: t.board.duty == 0))


class TestSerialPort(unittest.TestCase):
    def test_default_port_falls_back_to_the_only_usb_serial_adapter(self):
        with mock.patch.object(device.Path, 'exists', return_value=False):
            self.assertEqual(device.serial_port(device.DEFAULT_PORT, ['/dev/ttyUSB1']), '/dev/ttyUSB1')
            self.assertEqual(device.serial_port(device.DEFAULT_PORT, []), device.DEFAULT_PORT)
            self.assertEqual(device.serial_port(device.DEFAULT_PORT, ['/dev/ttyUSB1', '/dev/ttyUSB2']),
                             device.DEFAULT_PORT)              # ambiguous: no guessing
            self.assertEqual(device.serial_port('/dev/ttyUSB3', ['/dev/ttyUSB1']), '/dev/ttyUSB3')
        with mock.patch.object(device.Path, 'exists', return_value=True):
            self.assertEqual(device.serial_port(device.DEFAULT_PORT, ['/dev/ttyUSB1']), device.DEFAULT_PORT)


if __name__ == '__main__':
    unittest.main()
