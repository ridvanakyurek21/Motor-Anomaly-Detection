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
