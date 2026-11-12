import copy,json,unittest
from pathlib import Path
from App.AI.service import engine as e
from App.AI.service.server import load_model,DEFAULT

OUT=DEFAULT.parent

class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=load_model(DEFAULT);cls.request=json.loads((OUT/'example-request.json').read_text())
    def test_saved_model_repeatability(self):
        a=e.evaluate(self.model,self.request);b=e.evaluate(load_model(DEFAULT),self.request)
        self.assertEqual(a,b);self.assertFalse(a['deployment_approved']);self.assertFalse(a['score_is_probability'])
    def test_profile_identity_and_config_rejected(self):
        for key in ('motor_id','mounting_label','load_label','device_uid','configuration'):
            r=copy.deepcopy(self.request);r[key]='wrong'
            self.assertEqual(e.evaluate(self.model,r)['status'],'invalid_data')
    def test_missing_sensor_rejected(self):
        for sensor in range(1,6):
            r=copy.deepcopy(self.request);r['samples']=[x for x in r['samples'] if x['sensor']!=sensor]
            self.assertEqual(e.evaluate(self.model,r)['status'],'invalid_data')
    def test_nan_error_gap_and_mixed_boot_rejected(self):
        for key,value in [('status',-1),('flags',2),('boot',999999)]:
            r=copy.deepcopy(self.request);r['samples'][0][key]=value
            self.assertEqual(e.evaluate(self.model,r)['status'],'invalid_data')
        r=copy.deepcopy(self.request);r['samples'][0]['values'][next(iter(r['samples'][0]['values']))]=float('nan')
        self.assertEqual(e.evaluate(self.model,r)['status'],'invalid_data')
    def test_fault_limit_independent_of_user_filter(self):
        r=copy.deepcopy(self.request);r['threshold']=100
        for s in r['samples']:
            if s['sensor']==2:s['values']['current_a']=.8
        out=e.evaluate(self.model,r);self.assertEqual(out['status'],'limit_exceeded');self.assertTrue(out['review_required'])
    def test_unsupported_condition_is_not_healthy(self):
        r=copy.deepcopy(self.request);r['pwm_percent']=10
        out=e.evaluate(self.model,r);self.assertIsNone(out['anomaly_score']);self.assertTrue(out['review_required'])
    def test_reference_calibration_evaluation_disjoint(self):
        m=self.model;a=set(m['training_ids']);b=set(m['calibration_ids']);c=set(m['evaluation_ids'])
        self.assertFalse(a&b);self.assertFalse(a&c);self.assertFalse(b&c)
        self.assertEqual(len({x.split(':')[0] for x in c}),1)
        self.assertNotEqual(next(iter(c)).split(':')[0],next(iter(a)).split(':')[0])
    def test_unknown_range_warning_not_ignored(self):
        r=copy.deepcopy(self.request)
        next(s for s in r['samples'] if s['sensor']==2)['flags']|=4
        self.assertEqual(e.evaluate(self.model,r)['status'],'invalid_data')
    def test_input_not_mutated(self):
        original=copy.deepcopy(self.request);e.evaluate(self.model,self.request);self.assertEqual(original,self.request)
    def test_threshold_bounds(self):
        for threshold in (-1,101,float('nan')):
            r=copy.deepcopy(self.request);r['threshold']=threshold
            with self.assertRaises(ValueError):e.evaluate(self.model,r)


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=load_model(DEFAULT);cls.request=json.loads((OUT/'example-request.json').read_text())
    def test_stream_adapter_agrees_with_direct_window(self):
        from App.AI.service.stream import StreamMonitor
        m=StreamMonitor(self.model);r=self.request
        # Applied command sufficiently before this steady measurement window.
        m.command(dict(boot=r['samples'][0]['boot'],op=3,result=0,device_ms=r['start_us']//1000-20000,duty=int(r['pwm_percent']*100)))
        got=[]
        for s in sorted(r['samples'],key=lambda x:x['timestamp_us']):got+=m.sample(s)
        for sensor in range(1,6):
            s=copy.deepcopy(next(s for s in r['samples'] if s['sensor']==sensor));s['timestamp_us']=r['end_us'];got+=m.sample(s)
        self.assertEqual(len(got),1)
        self.assertEqual(got[0]['anomaly_score'],e.evaluate(self.model,r)['anomaly_score'])
    def test_reset_rejected(self):
        from App.AI.service.stream import StreamMonitor
        m=StreamMonitor(self.model);r=copy.deepcopy(self.request['samples'][0]);m.sample(r);r['boot']+=1
        with self.assertRaises(ValueError):m.sample(r)

if __name__=='__main__':unittest.main()
