import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from fastapi.testclient import TestClient
from App.Server import core
from App.Server.app import create_app

class CommandInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        control=core.Control(str(Path(self.tmp.name)/'pin.json'),pin='2468')
        self.worker=Mock();self.worker.submit.return_value=(True,'ok')
        self.api=TestClient(create_app(core.Live(),control,self.worker));self.addCleanup(self.api.close)
        self.token=self.api.post('/api/login',json=dict(pin='2468')).json()['token']
    def test_json_booleans_never_reach_motor_commands(self):
        for duty in (True,False):
            response=self.api.post('/api/control',json=dict(action='speed',duty=duty,token=self.token))
            self.assertEqual(response.status_code,422)
        self.worker.submit.assert_not_called()
    def test_numeric_duty_still_passes(self):
        response=self.api.post('/api/control',json=dict(action='speed',duty=60,token=self.token))
        self.assertEqual(response.status_code,200)
        self.worker.submit.assert_called_once_with('speed',60.0,owner=self.token)
