import tempfile,unittest,struct
from pathlib import Path
from App.PC.gateway import Store
from App.AI.session_capture import SessionCapture,STEPS
import test_ai_raw_session as fixture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.source=fixture.RawSessionTests();self.source.setUp();self.addCleanup(self.source.doCleanups)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'capture.sqlite','d','i','m','p');self.addCleanup(self.store.db.close)
        self.capture=SessionCapture(self.store,'synthetic',1)

    def step(self,name):
        raw=bytes(self.source.db.execute('SELECT raw FROM messages WHERE rowid=?',(self.source.refs[name],)).fetchone()[0])
        self.capture.expect(name,struct.unpack_from('<I',raw,8)[0]);self.capture.result(raw)

    def start(self):
        for name in STEPS[:7]:self.step(name)

    def samples(self):
        return [bytes(r[0]) for r in self.source.db.execute('SELECT raw FROM samples ORDER BY record')]

    def test_store_replay_end_to_end_with_drain(self):
        self.start();raws=self.samples()
        ack=self.capture.sample(raws[0]);self.assertEqual(len(ack),12)
        self.step('stop');self.capture.sample(raws[1]);self.step('config_after')
        r=self.capture.finalize()
        self.assertEqual(r['state'],'complete');self.assertFalse(r['training_reference_eligible'])
        self.assertEqual(r['raw_check']['committed_record'],2)

    def test_duplicate_sample_idempotent(self):
        self.start()
        for raw in self.samples():self.capture.sample(raw);self.capture.sample(raw)
        self.step('stop');self.step('config_after')
        self.assertEqual(self.capture.finalize()['raw_check']['stored_samples'],2)

    def test_reboot_blocks(self):
        self.start();raw=bytearray(self.samples()[0]);struct.pack_into('<I',raw,4,2)
        with self.assertRaises(ValueError):self.capture.sample(raw)
        self.assertEqual(self.capture.state,'blocked')

    def test_wrong_step_or_no_samples_not_finalize(self):
        with self.assertRaises(ValueError):self.capture.expect('start',1)
        self.start();self.step('stop');self.step('config_after')
        with self.assertRaises(ValueError):self.capture.finalize()

    def test_unmatched_reply_blocks(self):
        self.capture.expect('config_before',999)
        raw=self.source.db.execute('SELECT raw FROM messages WHERE rowid=?',(self.source.refs['config_before'],)).fetchone()[0]
        with self.assertRaises(ValueError):self.capture.result(raw)
        self.assertEqual(self.capture.state,'blocked')

if __name__=='__main__':unittest.main()
