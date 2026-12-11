import copy,unittest
from App.AI.tools.deep_transfer_audit import perturb
from App.AI.tools import deep_frames as D
class TransferAuditTests(unittest.TestCase):
    def setUp(self):
        self.c=D.readz(D.OUT/'real_frames/tg-R5-a5.json.gz')
        self.ph=[(60,0,100_000_000)]
        self.samples=[dict(sensor=2,status=0,timestamp_us=20_000_000,values=dict(current_a=.1)),dict(sensor=3,status=0,timestamp_us=20_000_000,values=dict(temperature_c=25.))]
    def test_dose_preserves_time_and_input(self):
        self.samples.append(dict(sensor=2,status=0,timestamp_us=10_000_000,values=dict(current_a=.1)))
        orig=copy.deepcopy(self.samples);s,st=perturb(self.samples,self.c['state'],self.ph,'dose_1.2')
        self.assertEqual(self.samples,orig);self.assertAlmostEqual(s[0]['values']['current_a'],.12);self.assertEqual(s[0]['timestamp_us'],20_000_000);self.assertEqual(s[2]['values']['current_a'],.1)
    def test_shift_preserves_ntc_bme_baseline_difference(self):
        s,st=perturb(self.samples,self.c['state'],self.ph,'temperature_plus3_recommissioned')
        self.assertEqual(s[1]['values']['temperature_c'],28.)
        for k in ['ntc','bme']:self.assertEqual(st['fast_base'][k],self.c['state']['fast_base'][k]+3)
        self.assertAlmostEqual(st['model']['center']['60']['ntc'],self.c['state']['model']['center']['60']['ntc']+3)
    def test_current_removal_uses_commissioning_not_future(self):
        s,st=perturb(self.samples,self.c['state'],self.ph,'current_at_reference')
        self.assertAlmostEqual(s[0]['values']['current_a'],D.H.untransform('cur_med',st['model']['center']['60']['cur_med']))
    def test_dropout_only_removes_specified_sensor_interval(self):
        ss=self.samples+[dict(sensor=1,status=0,timestamp_us=16_000_000,values=dict(x_raw=0))]
        s,_=perturb(ss,self.c['state'],self.ph,'adxl_dropout');self.assertEqual(len(s),2)
