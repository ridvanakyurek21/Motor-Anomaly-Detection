"""End-to-end: HTTP API -> MotorScope server (RealWorker) -> real DeviceClient/gateway -> PTY -> board emulator
running the real firmware state machine (App/Src/app_core.c) with recorded sensor data.

No real board or motor is used.  Takes ~4 min (calibration is 3 x 30 s like on the bench).
  PYTHONPATH=.:Tests/Application python3 -m unittest Tests/Application/test_motorscope_e2e.py
  E2E_ENGINE=fwsim ...   # the same tests against the REAL firmware on the simulated STM32F407 (tools/fwsim.py)
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from App.Server import core, device
from App.Server.app import create_app
from tools.board_emulator import RemoteBoard

DISARMED, ARMED, RUNNING, FAULTED = 0, 1, 2, 3
ENGINE = os.environ.get('E2E_ENGINE', 'twin')
HB_FAIL = []
HB_SENT = []                                             # wall times the PC queued a heartbeat (diagnosis)

from App.PC import gateway as _gw
_orig_command = _gw.Gateway.command


def _logged_command(self, op, now_ms, arg=0):
    rid = _orig_command(self, op, now_ms, arg)
    if op == 8 and rid is not None:
        HB_SENT.append(time.time())
        if os.environ.get('E2E_STACKS'):                # C-level watchdog: dumps all stacks if 400 ms pass
            import faulthandler                         # without the next heartbeat (works with the GIL held)
            faulthandler.dump_traceback_later(0.4)
    elif op == 8:
        HB_FAIL.append((time.time(), len(self.pending_commands), self.endpoint is None))
    return rid


_gw.Gateway.command = _logged_command

from App.PC import device_client as _dc
_orig_reply = _dc.DeviceClient._reply
REPLY_LOG = []


def _logged_reply(self, reply):
    before = (self.state, self.owns_arm)
    _orig_reply(self, reply)
    if (self.state, self.owns_arm) != before:
        REPLY_LOG.append((time.time(), reply.get('op'), reply.get('id'), reply.get('result'), before,
                          (self.state, self.owns_arm)))


_dc.DeviceClient._reply = _logged_reply

import collections
POLL_LOG = collections.deque(maxlen=200000)
_orig_poll = _dc.DeviceClient.poll


def _logged_poll(self, seconds=0):
    t = time.time()
    try:
        return _orig_poll(self, seconds)
    finally:
        POLL_LOG.append((t, time.time() - t, seconds, self.state, self.owns_arm,
                         self.now_ms() - self.last_heartbeat, len(self.frames)))


_dc.DeviceClient.poll = _logged_poll


def wait(cond, seconds, step=0.1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return False


DATA = Path(__file__).resolve().parents[2] / "App/Data/bench-history.sqlite"
SKIP_ARCHIVE = unittest.skipUnless(DATA.exists(), "kayıtlı bench-history arşivi depoda yok")


@SKIP_ARCHIVE
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.setswitchinterval(0.001)                       # as in App/Server/__main__.py
        cls.tmp = tempfile.mkdtemp()
        cls.board = RemoteBoard('healthy-10', engine=ENGINE)
        cls.live = core.Live()
        cls.control = core.Control(os.path.join(cls.tmp, 'pin.json'), pin='2468')
        cls.worker = device.RealWorker(cls.live, cls.control, port=cls.board.port,
                                       db=os.path.join(cls.tmp, 'live.sqlite'), use_calibration=False,
                                       calibration_file=os.path.join(cls.tmp, 'cal.json'))
        cls.worker.start()
        cls.api = TestClient(create_app(cls.live, cls.control, cls.worker))
        cls.token = None
        cls.polling = threading.Event()
        cls.statuses = []

        def poller():                                  # the app: polls /api/live with its token at 2 Hz
            while True:
                if cls.polling.is_set():
                    r = cls.api.get('/api/live', params=dict(token=cls.token or ''))
                    if r.status_code == 200:
                        cur = r.json()['current']
                        cls.statuses.append((time.monotonic(), cur['status'], cur['motor']['duty'],
                                             [x['code'] for x in cur['labels']]))
                time.sleep(0.5)
        threading.Thread(target=poller, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.api.post('/api/estop')
        time.sleep(0.5)
        cls.worker.shutdown()
        cls.worker.join(5)
        cls.board.close()

    # ---- helpers -------------------------------------------------------------------------------
    def cur(self):
        return self.api.get('/api/live').json()['current']

    def cmd(self, action, duty=None, code=200):
        r = self.api.post('/api/control', json=dict(token=self.token, action=action, duty=duty))
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def board_is(self, state, duty=None, seconds=5):
        return wait(lambda: self.board.state()['state'] == state and
                    (duty is None or self.board.state()['duty'] == duty), seconds)

    def diagnose(self):
        """Board-side view of the link: heartbeat gaps and non-heartbeat commands with results."""
        cmds = self.board.commands
        hb = [c for c in cmds if c[1] == 8]
        gaps = sorted(((b[0] - a[0], a[0]) for a, b in zip(hb, hb[1:])), reverse=True)[:5]
        t0 = cmds[0][0] if cmds else 0
        other = [(round(c[0] - t0, 2), c[1], c[2], c[3]) for c in cmds if c[1] not in (1, 8)][-25:]
        pc = HB_SENT
        pgaps = sorted(((b - a, a) for a, b in zip(pc, pc[1:])), reverse=True)[:5]
        return 'kartta heartbeat aralıkları %s\nPC heartbeat üretim aralıkları %s\nemülatör duraklamaları %s\n' \
            'komutlar %s\nkart %s' % ([(round(g, 3), round(t - t0, 1)) for g, t in gaps],
                                       [(round(g, 3), round(t - t0, 1)) for g, t in pgaps],
                                       [(round(t - t0, 1), ms) for t, ms in self.board.stalls][-10:],
                                       other, self.board.state()) + '\nPC heartbeat üretilemedi %s' % [
                                           (round(t - t0, 2), n, e) for t, n, e in HB_FAIL][-15:] + '\nPC durum değişimleri %s' % [
                                           (round(r[0] - t0, 2),) + r[1:] for r in REPLY_LOG][-12:] + '\npoll %s' % [
                                           (round(p[0] - t0, 3), round(p[1] * 1e3), p[2], p[3], p[4], p[5], p[6])
                                           for p in list(POLL_LOG) if pgaps and pgaps[0][1] - 0.2 < p[0] < pgaps[0][1] + 1.0][:60]

    def window(self, seconds):
        t0 = time.monotonic()
        time.sleep(seconds)
        return [s for s in self.statuses if s[0] >= t0]

    # ---- the scenario, in order --------------------------------------------------------------------
    def test_full_session(self):
        b = self.board
        # 1. connect: board found, acquisition on, motor still
        self.assertTrue(wait(lambda: self.cur()['motor']['state'] == 'ready', 40), self.cur())
        self.assertTrue(wait(lambda: self.cur()['sensors']['voltage_v'] is not None, 5))
        s = self.cur()['sensors']
        self.assertGreater(s['voltage_v'], 11.5)
        self.assertLess(s['current_ma'], 5)
        self.assertEqual(b.state()['state'], DISARMED)
        self.assertTrue(b.state()['acquiring'])

        # 2. no PIN -> refused, motor still
        self.cmd('speed', 60, code=401)
        self.assertEqual(b.state()['state'], DISARMED)
        type(self).token = self.api.post('/api/login', json=dict(pin='2468')).json()['token']
        self.polling.set()

        # 3. start 60 %, change to 80 % while running: DUTY only (no CLEAR/STOP in between)
        self.cmd('start', 60)
        self.assertTrue(self.board_is(RUNNING, 60), b.state())
        self.assertFalse(self.cur()['motor']['monitored'])           # no calibration yet
        n = len(b.commands)
        self.cmd('speed', 80)
        self.assertTrue(self.board_is(RUNNING, 80), b.state())
        ops = [op for _, op, _, _ in b.commands[n:]]
        self.assertNotIn(7, ops, 'CLEAR while running')
        self.assertNotIn(4, ops, 'STOP while changing speed')
        time.sleep(2)
        self.assertGreater(self.cur()['sensors']['current_ma'], 60)
        self.cmd('stop')
        self.assertTrue(self.board_is(DISARMED, 0))

        # 4. calibration from the app: 40/60/80 x 30 s, then monitoring
        self.cmd('calibrate')
        self.assertTrue(wait(lambda: self.cur()['motor']['state'] == 'calibrating', 5))
        self.cmd('speed', 60, code=409)                               # refused while calibrating
        self.cmd('calibrate', code=409)
        self.assertTrue(wait(lambda: self.cur()['motor']['calibrated'] and self.cur()['motor']['state'] == 'ready',
                             3 * (self.worker.cal_s + device.commissioning.EXTRA_SECONDS) + 20), self.cur()['message'] + '\n' + self.diagnose())
        self.assertIn('kalibrasyon tamam', self.cur()['message'])
        self.assertTrue(self.board_is(DISARMED, 0))

        # 5. monitored healthy run: no red at 40/60/80 (same motor and data as the calibration)
        red = {}
        for duty in (40, 60, 80):
            self.cmd('speed', duty)
            self.assertTrue(self.board_is(RUNNING, duty))
            got = self.window(25)
            mon = [x for x in got if x[2] == duty]
            self.assertTrue(any(x[1] in ('normal', 'suspect') for x in mon), got[-5:])
            red[duty] = sum(x[1] == 'anomaly' for x in mon)
            print('  %%%d: %s' % (duty, [(round(x[0] - got[0][0], 1), x[1], x[3]) for x in mon if x[1] != 'normal']),
                  flush=True)
        print('\nsağlıklı izleme kırmızı tick:', red, flush=True)
        self.assertEqual(sum(red.values()), 0, red)

        # 6. fault scenario: real overload recording at 60 % -> red AŞIRI YÜK
        self.cmd('speed', 60)
        b.set_scenario('overload-01')
        got = []
        ok = wait(lambda: any('overload' in x[3] for x in self.statuses[-4:]), 60, step=0.5)
        self.assertTrue(ok, self.statuses[-6:])
        b.set_scenario('healthy-10')
        alarms = self.api.get('/api/alarms').json()['alarms']
        self.assertTrue(any('AŞIRI YÜK' in a['names'] for a in alarms), alarms)

        # 7. emergency stop (no PIN): board FAULTED (ESTOP), restart refused for 1 s, then works (CLEAR+ARM)
        r = self.api.post('/api/estop')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self.board_is(FAULTED, 0, 3), b.state())
        self.cmd('start', 40, code=409)
        time.sleep(1.1)
        self.cmd('start', 40)
        self.assertTrue(self.board_is(RUNNING, 40), b.state())

        # 8. dead man: the controlling app stops polling -> motor stopped within KEEPALIVE_S (+ margin)
        self.polling.clear()
        self.assertTrue(self.board_is(DISARMED, 0, core.KEEPALIVE_S + 3), b.state())
        # the board shows the STOP before the server has its confirmation (and only then writes the message)
        seen = []
        self.assertTrue(wait(lambda: seen.append(self.cur()['message']) or 'koptu' in seen[-1], 3, step=0.05),
                        seen[-5:])
        self.polling.set()

        # 9. I2C lock while running: motor stopped, error shown, reconnects when the bus is back
        self.cmd('start', 40)
        self.assertTrue(self.board_is(RUNNING, 40))
        with mock.patch('App.AI.tools.fazd_v3_live.stlink_reset', side_effect=lambda: b.i2c(True) or True) as rst:
            b.i2c(False)
            self.assertTrue(self.board_is(DISARMED, 0, 8), b.state())
            self.assertTrue(wait(lambda: self.cur()['motor']['state'] == 'error', 5))
            self.assertIn('I2C', self.cur()['message'])
            self.assertTrue(wait(lambda: rst.called, 5))
            self.assertTrue(wait(lambda: self.cur()['motor']['state'] == 'ready', 30), self.cur()['message'])

        # 10. board reboot while running: motor stops (firmware restarts), server reconnects to the new boot
        self.cmd('start', 40)
        self.assertTrue(self.board_is(RUNNING, 40))
        boot, resets = b.boot, self.worker.resets
        b.reboot()
        self.assertNotEqual(b.boot, boot)
        self.assertEqual(b.state()['state'], DISARMED)
        self.assertTrue(wait(lambda: self.cur()['motor']['state'] == 'ready' and
                             self.cur()['sensors']['voltage_v'] is not None, 40), self.cur()['message'])
        self.assertEqual(self.worker.resets, resets, 'reboot was taken for an I2C lock')
        self.cmd('start', 60)
        self.assertTrue(self.board_is(RUNNING, 60), b.state())
        self.cmd('stop')
        self.assertTrue(self.board_is(DISARMED, 0))
        hb = [c[0] for c in self.board.commands if c[1] == 8]
        print('\nen uzun heartbeat aralıkları (kart, s):', sorted((round(b - a, 3) for a, b in zip(hb, hb[1:])),
                                                              reverse=True)[:5], flush=True)



@SKIP_ARCHIVE
class NoisyLink(unittest.TestCase):
    """Firmware twin + 115200 baud wire with line noise / lost frames (19 Nov bench: UART retransmission storm)."""

    @classmethod
    def setUpClass(cls):
        import json
        from App.AI.tools import fazd_v3_hybrid_eval as E
        sys.setswitchinterval(0.001)
        cls.tmp = tempfile.mkdtemp()
        cal = os.path.join(cls.tmp, 'cal.json')
        with open(cal, 'w') as f:
            json.dump(dict(saved='test', state=E.commission('healthy-10')['state']), f, default=float)
        cls.board = RemoteBoard('healthy-10', engine=ENGINE)
        cls.live = core.Live()
        cls.control = core.Control(os.path.join(cls.tmp, 'pin.json'), pin='2468')
        cls.token = cls.control.login('2468')[0]
        cls.worker = device.RealWorker(cls.live, cls.control, port=cls.board.port,
                                       db=os.path.join(cls.tmp, 'live.sqlite'), calibration_file=cal)
        cls.worker.start()
        cls.alive = True

        def keep():                                     # the controlling app polls
            while cls.alive:
                cls.control.check(cls.token)
                time.sleep(0.5)
        threading.Thread(target=keep, daemon=True).start()
        assert wait(lambda: cls.worker.motor['state'] == 'ready', 40)

    @classmethod
    def tearDownClass(cls):
        cls.alive = False
        cls.worker.submit('estop')
        time.sleep(0.5)
        cls.worker.shutdown()
        cls.worker.join(5)
        cls.board.close()

    def run_for(self, seconds):
        seen, faulted = [], 0
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.5)
            seen.append(self.live.snapshot(10 ** 9)['current']['status'])
            faulted += self.board.state()['state'] == 3
        return seen, faulted

    def test_1_lost_frames_recover(self):
        b = self.board
        self.assertTrue(self.worker.submit('speed', 60, owner=self.token)[0])
        self.assertTrue(wait(lambda: b.state()['state'] == 2, 5))
        time.sleep(3)
        s0 = b.state()
        b.drop_frames(3)                                 # three whole board -> PC frames lost
        time.sleep(6)
        s1 = b.state()
        print('\n3 kayıp çerçeve: +%d yeniden gönderim, spool %d' % (s1['retransmits'] - s0['retransmits'],
                                                                   s1['spool']), flush=True)
        self.assertLess(s1['retransmits'] - s0['retransmits'], 30)   # old PC link: ~28/s forever
        self.assertLess(s1['spool'], 20)
        self.assertEqual(s1['state'], 2)

    def test_2_noisy_line_keeps_motor_and_monitoring(self):
        b = self.board
        self.worker.submit('speed', 60, owner=self.token)
        self.assertTrue(wait(lambda: b.state()['state'] == 2, 5))
        time.sleep(15)                                   # past the start of the phase
        s0 = b.state()
        b.noise(1e-4)                                    # one flipped bit per ~10 kB (both directions)
        seen, faulted = self.run_for(40)
        b.noise(0)
        s1 = b.state()
        print('BER 1e-4, 40 s: +%d yeniden gönderim, +%d bozuk çerçeve, +%d ADXL kaybı, durumlar %s' % (
            s1['retransmits'] - s0['retransmits'], s1['invalid_frames'] - s0['invalid_frames'],
            s1['fast_pauses'] - s0['fast_pauses'], {k: seen.count(k) for k in set(seen)}), flush=True)
        self.assertEqual(faulted, 0)
        self.assertEqual(s1['state'], 2)
        self.assertGreaterEqual(seen.count('normal'), 0.8 * len(seen))
        self.assertEqual(seen.count('anomaly'), 0)
        self.worker.submit('stop')

    @unittest.skipIf(ENGINE == 'fwsim', 'fwsim: no BTS7960 fault input on the real board (test_fwsim_board.test_6)')
    def test_3_driver_fault_stops_and_restart_works(self):
        b = self.board
        time.sleep(1.2)
        self.worker.submit('speed', 40, owner=self.token)
        self.assertTrue(wait(lambda: b.state()['state'] == 2, 5))
        b.fault(4)                                       # APP_FAULT_DRIVER (BTS7960 fault input)
        self.assertTrue(wait(lambda: 'FAULT' in self.worker.message, 5), self.worker.message)
        self.assertEqual(self.worker.motor['duty'], 0)
        self.assertNotEqual(b.state()['state'], 2)
        self.assertTrue(self.worker.submit('speed', 40, owner=self.token)[0])      # CLEAR + ARM + DUTY
        self.assertTrue(wait(lambda: b.state()['state'] == 2 and b.state()['duty'] == 40, 5), b.state())
        self.worker.submit('stop')
        self.assertTrue(wait(lambda: b.state()['state'] == 0, 5))

    def test_4_server_crash_leaves_acquisition_on_new_server_connects(self):
        from App.PC import DeviceClient
        b = self.board
        self.worker.shutdown()
        self.worker.join(10)
        c = DeviceClient(b.port, os.path.join(self.tmp, 'crash.sqlite'), 'x', 'motor', 'bench:v2',
                         discovery_timeout=10)
        c.request('start')                               # acquisition on ...
        c.poll(0.5)
        c.port.close()                                   # ... and the process dies (no STOP_ACQ)
        c.closed = True
        self.assertTrue(b.state()['acquiring'])
        w = type(self).worker = device.RealWorker(self.live, self.control, port=b.port,
                                                  db=os.path.join(self.tmp, 'live2.sqlite'),
                                                  calibration_file=os.path.join(self.tmp, 'cal.json'))
        w.start()
        self.assertTrue(wait(lambda: w.motor['state'] == 'ready', 40), w.message)
        self.assertTrue(w.submit('speed', 60, owner=self.token)[0])
        self.assertTrue(wait(lambda: b.state()['state'] == 2, 5))
        w.submit('stop')


if __name__ == '__main__':
    unittest.main()
