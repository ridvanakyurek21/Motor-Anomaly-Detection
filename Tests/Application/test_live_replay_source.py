import json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from App.AI.tools import claude_v31_eval as E,fazd_v3_live as L

class LiveSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name);self.db=self.p/'source.sqlite'
        meta=dict(boots=[dict(boot=42)],phases=[dict(boot=42,duty=40,start_us=0,monitoring=True)],args=dict(db=str(self.db)))
        (self.p/'session.json').write_text(json.dumps(meta));(self.p/'decisions.jsonl').write_text('{"t_us":1000000}\n')
    def test_missing_recorded_database_is_unverified(self):
        r=E.live_task(str(self.p));self.assertEqual(r['skipped'],'source database unavailable');self.assertNotIn('engines',r)
    def test_recorded_database_selected_and_empty_rows_not_pass(self):
        with sqlite3.connect(self.db) as con:
            con.execute('create table samples (record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,received_utc_ns,device,boot)')
        with patch.object(L,'DB',self.p/'must-not-open.sqlite'):
            r=E.live_task(str(self.p))
        self.assertEqual(r['skipped'],'no source samples in recorded phase range');self.assertNotIn('engines',r)
    def test_samples_without_decisions_are_not_a_success(self):
        meta=json.loads((self.p/'session.json').read_text());meta['phases'][0]['monitoring']=False
        (self.p/'session.json').write_text(json.dumps(meta))
        from types import SimpleNamespace
        with sqlite3.connect(self.db) as con:
            con.execute('create table samples (record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,received_utc_ns,device,boot)')
            con.execute('insert into samples values (1,1,0,100000,1,0,0,0,0,0,?,42)',(L.DEVICE,))
        with patch.object(L,'fit_rules',return_value=None), patch('App.AI.virtual_speed.load',return_value=None), \
                patch.object(E.v31,'make_monitor',return_value=SimpleNamespace(problems=[])), patch.object(E.hybrid,'feed'):
            r=E.live_task(str(self.p))
        self.assertEqual(r['skipped'],'no monitoring decisions')
