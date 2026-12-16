import tempfile
import time
import unittest
from pathlib import Path
from Tests.Application.test_motorscope_server import FakeBoard, wait
from App.Server import core, device
from App.Server.virtual_adxl import Source


class Mixed(unittest.TestCase):
    def test_ramp_and_loss(self):
        class FakeSource(Source):
            def observe(self, s):
                super().observe(dict(s, flags=s['flags'] | 8))
        with tempfile.TemporaryDirectory() as tmp:
            board = FakeBoard(tmp+'/fake.db')
            control = core.Control(tmp+'/pin', pin='2468')
            token = control.login('2468')[0]
            w = device.RealWorker(core.Live(),control,client_factory=lambda:board,
                                  rules=object(),calibration_file=Path(tmp)/'cal')
            w.mixed = '10.0.0.1'
            w.virtual = FakeSource()
            w.start()
            try:
                self.assertTrue(wait(lambda:w.motor['state']=='ready' and not w.virtual.issue(),15))
                self.assertTrue(w.submit('speed',100,owner=token)[0])
                self.assertTrue(wait(lambda:board.duty==100,8))
                self.assertEqual([v for k,v in board.log if k=='duty'],list(range(4000,10001,1000)))
                board.i2c_dead=True
                self.assertTrue(wait(lambda:board.duty==0,2))
                self.assertFalse(w.submit('speed',80,owner=token)[0])
            finally:
                w.shutdown()
                w.join(5)

    def test_overflow(self):
        src=Source()
        src.last=time.monotonic()
        src.observe(dict(sensor=2,values=None,status=-10))
        self.assertTrue(src.issue())

    def test_marked_stream_calibration_and_reload(self):
        """Accelerated stream through the actual worker and monitor, no serial device."""
        import json
        import struct
        from App.AI.fazd_v3 import hybrid
        from App.AI.tools.fazd_v3_live import fit_rules
        from App.Server.virtual_adxl import Settings
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'cal.json'
            ctrl = core.Control(tmp+'/pin', pin='2468')
            token = ctrl.login('2468')[0]
            w = device.RealWorker(core.Live(), ctrl, rules=fit_rules(), calibration_file=path)
            src = w.virtual = Source()
            w.mixed = '10.0.0.1'
            w.vs = json.loads(device.VS.read_text())
            w.prior = json.loads(device.PRIOR.read_text())
            w.latest_t = 1_000_000
            w.phase_on, w.cal, w.mon = False, None, None
            w.motor['state'] = 'ready'
            board = FakeBoard(tmp+'/fake.db')
            self.addCleanup(board.db.close)
            seq = [0]*5

            def feed(seconds):
                for _ in range(10*seconds):
                    raw = struct.unpack_from('<30h',src.batch(7),8)
                    for i in range(10):
                        w.latest_t += 10000
                        channels = {1:raw[3*i:3*i+3]}
                        if i == 0:
                            channels[2] = (int(board.duty*1500),12650,0)
                            if seq[1] % 20 == 0:
                                channels[3] = (28000,2100,10000)
                            if seq[1] % 100 == 0:
                                channels[4] = (27500,89300,33000)
                        for k,v in channels.items():
                            seq[k] += 1
                            flags = 9 if k==1 else 1
                            s = hybrid.sample_from_row(7,(sum(seq),k,flags,w.latest_t,seq[k],0,*v))
                            src.observe(s)
                            w._feed(s)
                            self.assertEqual(s['flags'], flags)
            feed(1)
            self.assertFalse(w.submit('calibrate',owner=token,cal_seconds=15)[0])
            self.assertTrue(w.submit('calibrate',owner=token,cal_seconds=40)[0])
            w._commands(board)
            for d in (40,50,60,70,80):
                self.assertEqual(board.duty,d)
                if d in (40,60,80):
                    self.assertAlmostEqual(w.cal['until'] - device.time.monotonic(), 40, delta=1)
                feed(1 if d in (50,70) else 41)
                w._calibration_step(board)
            self.assertEqual(board.duty,0)
            saved = device.calibration_store.load(path)
            self.assertEqual(saved['seconds_per_duty'],40)
            self.assertAlmostEqual(saved['state']['fast_base']['bme'],27.5)
            self.assertEqual(set(saved['windows']), {'40','60','80'})
            self.assertGreaterEqual(min(saved['windows'].values()),5)
            w.mon = device.v31.Monitor31(w.rules,w.vs,w.prior,state=saved['state'])
            self.assertTrue(w.submit('speed',40,owner=token)[0])
            w._commands(board)
            feed(18)
            self.assertIsNotNone(w.dec['ai'])
            self.assertIsNotNone(w.dec['vib_now'])
            src.set(Settings(amplitude=120,frequency=24))
            feed(7)
            self.assertEqual(w.dec['status'],'anomaly')
            w._stop_motor(board)

    def test_disconnected_motor_cannot_advance_calibration(self):
        class LowCurrent(Source):
            def observe(self, s):
                if s['sensor'] == 2:
                    s = dict(s, values=dict(s['values'], current_a=.0065))
                super().observe(dict(s, flags=s['flags'] | 8))
        with tempfile.TemporaryDirectory() as tmp:
            board = FakeBoard(tmp+'/fake.db')
            ctrl = core.Control(tmp+'/pin',pin='2468')
            w = device.RealWorker(core.Live(),ctrl,client_factory=lambda:board,
                                  rules=object(), calibration_file=Path(tmp)/'cal')
            w.mixed = '10.0.0.1'
            w.virtual = LowCurrent()
            w.start()
            try:
                self.assertTrue(wait(lambda:w.motor['state']=='ready' and not w.virtual.issue(),15))
                self.assertTrue(w.submit('calibrate',owner=ctrl.login('2468')[0])[0])
                self.assertTrue(wait(lambda:board.duty==40,2))
                self.assertTrue(wait(lambda:board.duty==0,3))
                self.assertIn('15 mA',w.message)
                self.assertFalse(w.calibration_file.exists())
            finally:
                w.shutdown()
                w.join(5)
