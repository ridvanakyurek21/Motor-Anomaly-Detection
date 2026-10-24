import json,tempfile,unittest
from pathlib import Path
from App.AI.session_checkpoint import save_checkpoint,load_for_review


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'checkpoint.json'
        self.state=dict(schema='client-observer-checkpoint-v1',session_id='s',device='d',boot=1,state='collecting',initial_cursor=0,last_record=2,observed_samples=2,resumable=False,drain_proven=False,training_reference_eligible=False)
    def test_restore_is_review_only(self):
        save_checkpoint(self.path,self.state)
        r=load_for_review(self.path,expected_device='d',expected_boot=1)
        self.assertFalse(r['automatic_resume']);self.assertEqual(r['commands_sent'],0)
    def test_existing_checkpoint_not_overwritten(self):
        save_checkpoint(self.path,self.state);before=self.path.read_bytes()
        with self.assertRaises(FileExistsError):save_checkpoint(self.path,self.state)
        self.assertEqual(before,self.path.read_bytes())
    def test_tampered_content(self):
        save_checkpoint(self.path,self.state);d=json.loads(self.path.read_text());d['state']['last_record']=3;self.path.write_text(json.dumps(d))
        with self.assertRaises(ValueError):load_for_review(self.path,expected_device='d',expected_boot=1)
    def test_wrong_boot_and_invalid_approval(self):
        save_checkpoint(self.path,self.state)
        with self.assertRaises(ValueError):load_for_review(self.path,expected_device='d',expected_boot=2)
        self.state['resumable']=True
        with self.assertRaises(ValueError):save_checkpoint(self.path,self.state)

if __name__=='__main__':unittest.main()
