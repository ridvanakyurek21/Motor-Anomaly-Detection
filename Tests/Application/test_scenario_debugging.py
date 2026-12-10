import copy
import json
import math
import unittest
from App.AI.tools.scenario_debugging import manifest,specification,score,mutate,FAMILIES
from App.AI.tools.scenario_engine import EvidenceRules,mask_run
from App.AI.fazd_v3 import core


class ScenarioDebuggingTest(unittest.TestCase):
    def test_manifests_repeatable_disjoint_and_json_native(self):
        dev=manifest('dev',16);test=manifest('sealed',8)
        self.assertEqual(dev,manifest('dev',16))
        self.assertEqual((len(dev),len(test)),(320,160))
        self.assertFalse({r['seed'] for r in dev}&{r['seed'] for r in test})
        self.assertEqual(json.loads(json.dumps(dev)),dev)
        self.assertEqual({r['family'] for r in dev},set(FAMILIES))
        self.assertTrue(all(type(r['ambient_c']) is float and type(r['encoder']) is bool for r in dev))

    def test_vertical_challenge_remains_in_target_denominator(self):
        case=next(r for r in manifest('dev',16) if r['family']=='imbalance_vertical')
        s=specification(case)
        self.assertEqual(s['required'],['imbalance'])
        self.assertFalse(s['observable_assumption'])

    def test_guard_rejects_missing_or_nonsignificant_angle_without_mutating(self):
        r=dict(features=dict(voltage_mean=12.6,current_mean=.1,speed_rpm_mean=None),extra={})
        res={k:None for k in core.RES_KEYS};res.update(current_mean=0.,current_std=0.,current_amp_1x=math.log(10),thermal_rise=0.)
        original=copy.deepcopy(r);gate=EvidenceRules(use_order=True,use_vib=True)
        self.assertNotIn('imbalance_1x',gate.fired(r,res,{}))
        self.assertEqual(r,original)
        r['extra']['vib1x_p']=.00001
        self.assertIn('imbalance_order',gate.fired(r,res,{}))
        self.assertIn('imbalance_1x',gate.fired(r,res,{}))

    def test_feature_mask_does_not_discard_other_channels_or_modify_source(self):
        run=dict(center={40:dict(enc_rpm=1,ntc=25)},s_comm={40:dict(enc_rpm=.1,ntc=.1)},ticks=[(40,dict(enc_rpm=1,ntc=26))])
        clean=mask_run(run,True)
        self.assertNotIn('enc_rpm',clean['center'][40]);self.assertEqual(clean['ticks'][0][1],{'ntc':26})
        self.assertIn('enc_rpm',run['center'][40])

    def test_wrong_name_does_not_count_as_correct_and_missing_not_abstention_success(self):
        d=dict(t_us=20e6,duty=40,status='anomaly',labels=['overload'],ai_labels=[],quality=[],ai=None,snapshot={},reasons={})
        spec=dict(required=['imbalance'],allowed=['imbalance','vibration'],quality_required=False)
        r=score([d],[(40,0,120e6)],spec,10e6,60e6)
        self.assertEqual(r['hits'],[]);self.assertEqual(r['misses'],['imbalance']);self.assertEqual(r['wrong_labels'],['overload'])

    def test_quality_alert_is_not_a_mechanical_alarm(self):
        d=dict(t_us=20e6,duty=40,status='normal',labels=[],ai_labels=[],quality=[['adxl_rate','low']],ai=None,snapshot={},reasons={})
        r=score([d],[(40,0,120e6)],dict(required=[],allowed=[],quality_required=True),10e6,60e6)
        self.assertTrue(r['quality_hit']);self.assertFalse(r['healthy_alarm'])

    def test_sensor_injection_respects_event_interval(self):
        case=next(r for r in manifest('dev',16) if r['family']=='sensor_ntc_open')
        case.update(onset_s=10,duration_s=15)
        samples=[dict(sensor=3,timestamp_us=t,values=dict(temperature_c=25,adc_code=2000)) for t in [5e6,15e6,30e6]]
        mutate(samples,[(40,0,120e6)],case)
        self.assertEqual([s['values']['adc_code'] for s in samples],[2000,4095,2000])

    def test_guard_order_boundary_is_strict_and_supply_keeps_priority(self):
        gate=EvidenceRules(use_order=True,use_vib=True)
        rec=dict(features=dict(voltage_mean=12.6,current_mean=.1,speed_rpm_mean=None),extra={'vib1x_p':.001})
        res={k:None for k in core.RES_KEYS};res.update(current_mean=0.,current_std=0.,current_amp_1x=math.log(10),thermal_rise=0.)
        self.assertNotIn('imbalance_1x',gate.fired(rec,res,{}))
        rec['extra']['vib1x_p']=.001-1e-10
        self.assertIn('imbalance_1x',gate.fired(rec,res,{}))
        rec['features']['voltage_mean']=10.999
        self.assertEqual(gate.fired(rec,res,{}),['supply'])
        rec['features']['voltage_mean']=11.0
        self.assertNotIn('supply',gate.fired(rec,res,{}))
