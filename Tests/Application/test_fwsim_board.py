"""Board-level faults on the REAL firmware running on the simulated STM32F407 (tools/fwsim.py), through the real
MotorScope server worker (RealWorker -> DeviceClient -> gateway -> PTY -> simulated USART2/DMA).

These tests document what the unmodified firmware does; where it surprises (a finding), the test asserts the
observed behaviour and says so in its docstring.  ~6 min.  No real board or motor is used.
  PYTHONPATH=.:Tests/Application Backend/.venv/bin/python -m unittest Tests/Application/test_fwsim_board.py
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

from App.Server import core, device
from tools.board_emulator import RemoteBoard

DISARMED, ARMED, RUNNING, FAULTED = 0, 1, 2, 3


def wait(cond, seconds, step=0.1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return False


class FwSimBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from App.AI.tools import fazd_v3_hybrid_eval as E
        sys.setswitchinterval(0.001)
        cls.tmp = tempfile.mkdtemp()
        cal = os.path.join(cls.tmp, 'cal.json')
        with open(cal, 'w') as f:
            json.dump(dict(saved='test', state=E.commission('healthy-10')['state']), f, default=float)
        cls.board = RemoteBoard('healthy-10', engine='fwsim')
        cls.live = core.Live()
        cls.control = core.Control(os.path.join(cls.tmp, 'pin.json'), pin='2468')
        cls.token = cls.control.login('2468')[0]
        cls.db = os.path.join(cls.tmp, 'live.sqlite')
        cls.worker = device.RealWorker(cls.live, cls.control, port=cls.board.port, db=cls.db,
                                       calibration_file=cal, board_reset=cls.board.reboot)
        cls.worker.start()
        cls.alive = True

        def keep():
            while cls.alive:
                cls.control.check(cls.token)
                time.sleep(0.5)
        threading.Thread(target=keep, daemon=True).start()
        assert wait(lambda: cls.worker.motor['state'] == 'ready', 60), cls.worker.message

    @classmethod
    def tearDownClass(cls):
        cls.alive = False
        cls.worker.submit('estop')
        time.sleep(0.5)
        cls.worker.shutdown()
        cls.worker.join(5)
        cls.board.close()

    def setUp(self):
        self.assertTrue(wait(lambda: self.worker.motor['state'] == 'ready', 60), self.worker.message)

    def tearDown(self):
        self.board.sim('fault adxl ok')
        self.board.sim('fault ina ok')
        self.board.sim('fault bme ok')
        self.board.sim('ntc ok')
        self.board.i2c(True)
        self.worker.submit('stop')
        wait(lambda: self.board.state()['state'] in (DISARMED, FAULTED), 5)

    def st(self):
        return self.board.state()

    def run_at(self, duty):
        self.assertTrue(self.worker.submit('speed', duty, owner=self.token)[0], self.worker.message)
        self.assertTrue(wait(lambda: self.st()['state'] == RUNNING and self.st()['motor_duty'] == duty, 5),
                        self.st())

    def rates(self, since_s):
        c = sqlite3.connect('file:%s?mode=ro' % self.db, uri=True)
        out = {}
        for sen in (1, 2, 3, 4):
            r = c.execute('select count(*), min(received_utc_ns), max(received_utc_ns) from samples where sensor=? '
                          'and received_utc_ns > ?', (sen, int((time.time() - since_s) * 1e9))).fetchone()
            out[sen] = (r[0] - 1) / ((r[2] - r[1]) / 1e9) if r[0] > 2 and r[2] > r[1] else 0.0
        c.close()
        return out

    # ------------------------------------------------------------------------------------------------
    def test_1_boot_and_sensor_rates(self):
        """Clean boot: all sensors initialised by the real drivers, rates as on the bench."""
        rep = [s for _, s in self.board.reports]
        init = [s for s in rep if '[INIT]' in s and 'rc=' in s]
        self.assertTrue(init and all('rc=-' not in s for s in init), init)
        self.run_at(60)
        time.sleep(12)
        r = self.rates(10)
        print('\nörnek hızları (Hz):', {k: round(v, 2) for k, v in r.items()}, flush=True)
        self.assertAlmostEqual(r[1], 96.5, delta=3)
        self.assertAlmostEqual(r[2], 10, delta=0.6)
        self.assertAlmostEqual(r[3], 5, delta=0.4)
        self.assertAlmostEqual(r[4], 1, delta=0.25)
        s = self.st()
        self.assertEqual(s['faults'], 0)
        self.assertLess(s['spool'], 20)
        self.assertEqual(s['retransmits'], 0)

    def test_2_framing_errors_on_rx(self):
        """UART line errors on the board's RX pin (EMI spikes on PA3) while the motor runs: the link re-arms the RX
        DMA (Components/UART_Link/uart_link_stm32.c UL_STM32_Error), the damaged frame is rejected by its CRC and
        resent; the motor keeps running.  (Before the 12 Dec 2026 fix: APP_FAULT_LINK, motor stopped.)"""
        self.run_at(60)
        time.sleep(2)
        b0 = self.board.boot
        for flags in (1, 2, 1, 4, 1):                   # FE, NE, FE, break, FE
            self.board.inject_rx(flags, 0x55, 1)
            time.sleep(0.7)
        self.board.inject_rx(1, 0x55, 20)               # a burst
        faulted = wait(lambda: self.st()['state'] != RUNNING, 3)
        s = self.st()
        print('\nFE/NE/break: kart durumu %s, arıza 0x%x, sunucu: %s' % (s['state'], s['faults'],
                                                                        self.worker.message), flush=True)
        self.assertFalse(faulted, s)
        self.assertEqual(s['faults'], 0)
        self.assertEqual(self.board.boot, b0)
        self.assertEqual(self.worker.motor['duty'], 60)
        self.assertGreater(self.rates(2)[2], 5)         # data still flowing

    def test_3_i2c_lock_board_reset_recovers(self):
        """Transient I2C fault: a slave stretches SCL for 0.5 s.  The HAL times out without STOP and I2C1 stays BUSY
        (permanent HAL_BUSY: the firmware has no bus recovery) although the slave has let go -> the server stops
        the motor and resets the board (here the virtual NRST), monitoring comes back."""
        self.run_at(40)
        time.sleep(2)
        b0 = self.board.boot
        self.board.i2c(False, 'silent')
        time.sleep(0.5)
        self.board.i2c(True)
        self.assertTrue(wait(lambda: self.st()['motor_duty'] == 0, 10), self.st())
        self.assertTrue(wait(lambda: self.board.boot != b0, 20), self.worker.message)
        self.assertTrue(wait(lambda: self.worker.motor['state'] == 'ready', 40), self.worker.message)
        self.run_at(60)                                 # motor usable again

    def test_3b_persistent_lock_then_cable_fixed(self):
        """Persistent lock (bad cable): 3 resets do not help; after the cable is fixed the server's 1/min reset
        brings the board back without a server restart."""
        from App.Server import device as D
        old = D.SLOW_RESET_S
        D.SLOW_RESET_S = 15.0                           # shortened for the test
        try:
            self.board.i2c(False, 'silent')
            self.assertTrue(wait(lambda: self.worker.resets >= 3, 90), self.worker.message)
            self.assertTrue(wait(lambda: 'kontrol edin' in self.worker.message, 30), self.worker.message)
            b1 = self.board.boot
            self.board.i2c(True)
            # back only after a reset that follows the fix (I2C1 stays BUSY until then) and with fresh INA data
            self.assertTrue(wait(lambda: self.board.boot != b1 and self.worker.motor['state'] == 'ready'
                                 and self.rates(3)[2] > 5, 90), self.worker.message)
        finally:
            D.SLOW_RESET_S = old
        print('\nkalıcı kilit: toplam reset %d' % self.worker.resets, flush=True)

    def test_4_flaky_ina_keeps_running(self):
        """0.2 % NACKs per I2C address phase on the INA226 (one sample = tens of phases incl. READY polling): single failed reads are marked invalid, the motor keeps running."""
        self.run_at(60)
        t0 = time.time()
        self.board.sim('fault ina flaky 0.002')
        time.sleep(10)
        s = self.st()
        self.assertEqual(s['state'], RUNNING, (s, self.worker.message))
        c = sqlite3.connect('file:%s?mode=ro' % self.db, uri=True)
        bad, total = c.execute('select sum(status!=0), count(*) from samples where sensor=2 and received_utc_ns > ?',
                               (int(t0 * 1e9),)).fetchone()
        c.close()
        print('\nINA %%0.2 NACK: geçersiz INA örneği %d / %d, durum %s' % (bad, total, self.worker.message), flush=True)

    def test_5_ntc_open(self):
        """NTC wire cut: the NTC driver reports open circuit; the monitor raises a sensor alarm."""
        self.run_at(60)
        time.sleep(3)
        self.board.sim('ntc open')
        seen = []
        end = time.monotonic() + 12
        while time.monotonic() < end:
            cur = self.live.snapshot(10 ** 9)['current']
            seen.append((cur['status'], tuple(x['code'] for x in cur['labels'])))
            time.sleep(0.5)
        print('\nNTC kopuk: %s' % sorted(set(seen))[-4:], flush=True)
        c = sqlite3.connect('file:%s?mode=ro' % self.db, uri=True)
        st = c.execute('select status, count(*) from samples where sensor=3 and status!=0 group by status').fetchall()
        c.close()
        self.assertTrue(st, 'no invalid NTC sample')
        self.assertTrue(any(lbl for _, lbl in seen), seen[-3:])

    def test_6_driver_output_lost(self):
        """TIM1 main output enable (MOE) lost while running at constant duty (EMI/ESD upset): since 12 Dec 2026 the
        periodic driver service (BTS7960_STM32_Check) notices it at once: DRIVER fault, EN low; the server then
        resets the board (STOP is refused by a stuck driver) and the motor is usable again."""
        self.run_at(40)
        time.sleep(1)
        b0 = self.board.boot
        self.board.fault(4)
        noticed = wait(lambda: self.st()['state'] != RUNNING, 2)
        s = self.st()
        print('\nTIM1 MOE kaybı: firmware fark etti=%s durum=%s arıza=0x%x' % (noticed, s['state'], s['faults']),
              flush=True)
        self.assertTrue(noticed, s)
        self.assertEqual(s['faults'] & 4, 4)
        # a new speed command must either work (driver re-initialised) or be refused, never silently "run"
        self.worker.submit('speed', 60, owner=self.token)
        time.sleep(2)
        s = self.st()
        print('sonraki hız komutu: durum=%s arıza=0x%x motor_duty=%s; sunucu: %s' % (
            s['state'], s['faults'], s['motor_duty'], self.worker.message), flush=True)
        self.assertEqual(s['motor_duty'], 0)            # EN pins low: the motor is physically stopped
        if s['state'] == RUNNING:
            self.fail('firmware RUNNING but the PWM output is dead: %s' % s)
        # only a reset re-initialises TIM1: the server resets the board itself and the motor is usable again
        self.assertTrue(wait(lambda: self.board.boot != b0, 30), self.worker.message)
        self.assertTrue(wait(lambda: self.worker.motor['state'] == 'ready', 40), self.worker.message)
        self.run_at(40)


if __name__ == '__main__':
    unittest.main()
