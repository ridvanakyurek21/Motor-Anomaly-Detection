import copy,json,math,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from App.AI import calibration_store as C
from App.Server import core,device

class CalibrationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'cal.json'
        self.doc=dict(saved='test',state=dict(use_encoder=False,
            base={str(d):dict(current_mean=.1) for d in (40,60,80)},
            fast_base=dict(cur={str(d):.1 for d in (40,60,80)}),
            model=dict(center={str(d):dict(cur_med=math.log(.1)) for d in (40,60,80)},
                       s_comm={str(d):dict(cur_med=.01) for d in (40,60,80)})))
    def test_roundtrip_and_no_leftover_temp(self):
        C.save(self.path,self.doc);self.assertEqual(C.load(self.path),self.doc)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
    def test_interrupted_replace_preserves_previous_file(self):
        C.save(self.path,self.doc);old=self.path.read_bytes();new=copy.deepcopy(self.doc);new['saved']='next'
        with patch.object(C.os,'replace',side_effect=OSError('disk failure')):
            with self.assertRaises(OSError):C.save(self.path,new)
        self.assertEqual(self.path.read_bytes(),old);self.assertEqual(len(list(self.path.parent.iterdir())),1)
    def test_nan_reference_rejected_before_overwrite(self):
        C.save(self.path,self.doc);old=self.path.read_bytes();self.doc['state']['model']['center']['40']['cur_med']=float('nan')
        with self.assertRaises(ValueError):C.save(self.path,self.doc)
        self.assertEqual(self.path.read_bytes(),old)
    def test_missing_duty_rejected(self):
        del self.doc['state']['base']['80']
        with self.assertRaises(ValueError):C.validate(self.doc)
    def test_unknown_feature_rejected(self):
        self.doc['state']['model']['center']['40']['unknown']=1
        with self.assertRaises(ValueError):C.validate(self.doc)
    def worker(self):
        ctl=core.Control(str(self.path.parent/'pin.json'),pin='2468')
        return device.RealWorker(core.Live(),ctl,calibration_file=self.path)
    def test_truncated_file_does_not_prevent_server_construction(self):
        self.path.write_text('{"state":')
        w=self.worker();self.assertIsNone(w.cal_state);self.assertFalse(w.motor['calibrated']);self.assertIn('yeniden kalibre',w.calibration_error)
    def test_incomplete_file_does_not_mark_motor_calibrated(self):
        self.path.write_text(json.dumps(dict(state={})))
        w=self.worker();self.assertFalse(w.motor['calibrated']);self.assertIsNotNone(w.calibration_error)
    def test_valid_reference_preserved(self):
        C.save(self.path,self.doc);w=self.worker()
        self.assertTrue(w.motor['calibrated']);self.assertEqual(w.cal_state,self.doc['state']);self.assertIsNone(w.calibration_error)
