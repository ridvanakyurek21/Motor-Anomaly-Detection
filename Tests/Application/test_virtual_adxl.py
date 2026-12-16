"""Offline tests only. No serial connection."""
import struct
import unittest
from types import SimpleNamespace

from fastapi.testclient import TestClient
from App.Server import core, device
from App.Server.app import create_app
from App.Server.virtual_adxl import Source, Settings


class VirtualTests(unittest.TestCase):
    def test_frame(self):
        source = Source()
        source.set(Settings(impulse=True))
        frame = source.batch(123)
        self.assertEqual(len(frame), 68)
        self.assertEqual(struct.unpack_from('<4BI', frame), (1, 3, 10, 0, 123))
        self.assertGreater(struct.unpack_from('<h', frame, 8)[0], 220)

    def test_only_marked_return(self):
        source = Source()
        for flags, status in [(1, 0), (9, -5), (9, 0)]:
            source.observe(dict(sensor=1, flags=flags, status=status, timestamp_us=42, raw_values=[2,-1,256]))
        self.assertEqual(source.snapshot()['samples'], [[42,2,-1,256]])
        source.reset()
        self.assertFalse(source.fresh())

    def test_local(self):
        worker = SimpleNamespace(virtual=Source(), message='', motor=dict(duty=0))
        url = 'http://127.0.0.1:8815'
        client = TestClient(create_app(core.Live(), None, worker), base_url=url)
        self.assertEqual(client.get('/adxl').status_code, 200)
        for origin, freq, code in [('https://example.org',20,403), (url,41,422), (url,20,200)]:
            res = client.post('/api/adxl', json={'frequency':freq}, headers={'Origin':origin})
            self.assertEqual(res.status_code, code)
        self.assertEqual(client.get('/api/adxl').json()['frequency'], 20)
        for action in ('start', 'speed', 'calibrate'):
            self.assertFalse(device.RealWorker._submit(worker, action, 40, None)[0])

    def test_mixed_panel_requires_local_peer_and_blocks_calibration_edits(self):
        worker = SimpleNamespace(virtual=Source(), mixed='10.0.0.1', message='', motor=dict(duty=0))
        app = create_app(core.Live(), None, worker)
        url = 'http://127.0.0.1:8815'
        def change(peer):
            client = TestClient(app, base_url=url, client=(peer, 50000))
            return client.post('/api/adxl', json={'frequency':21}, headers={'Origin':url}).status_code
        self.assertEqual(change('10.0.0.2'),403)
        self.assertEqual(change('127.0.0.1'),200)
        worker.motor['state']='calibrating'
        self.assertEqual(change('127.0.0.1'),403)
