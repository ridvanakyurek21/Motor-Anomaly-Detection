import argparse
from contextlib import closing
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from App.PC import motor_reference as m
from App.PC.api_v1 import decode_sample
from App.PC.gateway import Store


def sample(sensor, stamp=1000000, seq=1, flags=0, status=0, values=None):
    default={1:(0,0,256),2:(100000,12000,1200),3:(25000,2000,10000),4:(25000,100000,50000),5:(30000,100,0)}
    raw=struct.pack('<BBBBIIQIiiii',1,130,sensor,flags,1,seq*5+sensor,stamp,seq,status,*(values or default[sensor]))
    return decode_sample(raw)


class GuardTests(unittest.TestCase):
    def test_plan_has_stops_repeats_held_out_and_no_reverse(self):
        p=m.plan();self.assertEqual(sum(x['seconds'] for x in p),1110)
        self.assertEqual({x['pwm'] for x in p},{0,40,55,70})
        self.assertEqual(p[-1]['pwm'],0)
        self.assertTrue(any(x['role']=='validation' for x in p))
        with self.assertRaises(ValueError):m.plan(101)

    def test_extended_profile_and_all_ramps_are_bounded(self):
        for limit in (70,85,100):
            phases=m.extended_plan(limit)
            self.assertEqual(len({p['name'] for p in phases}),len(phases))
            self.assertEqual(phases[-1]['pwm'],0)
            previous=0
            for phase in phases:
                target=phase['pwm']
                self.assertLessEqual(target,limit)
                steps=m.ramp_steps(previous,target,1)
                for value in steps:
                    if previous==0:self.assertEqual(value,40)
                    else:self.assertLessEqual(abs(value-previous),1)
                    self.assertLessEqual(value,limit)
                    previous=value
                if target==0:
                    self.assertIn(previous,(0,40));previous=0
                else:self.assertEqual(previous,target)
            t=m.timing(phases,True)
            self.assertEqual(t['scheduled_seconds'],t['hold_seconds']+t['ramp_seconds'])
        self.assertEqual(m.timing(m.extended_plan(),True)['scheduled_seconds'],2763)
        self.assertEqual(m.ramp_steps(70,100,1),list(range(71,101)))
        self.assertEqual(m.ramp_steps(100,0,1),list(range(99,39,-1)))

    def test_stale_history_cannot_refresh(self):
        g=m.Guard(.7,45);g.ingest(sample(1),10000000,10)
        self.assertEqual(g.latest,{})
        with self.assertRaises(RuntimeError):g.check(10)

    def test_fault_range_current_voltage_and_temperature(self):
        cases=[sample(1,status=-1),sample(1,flags=4),sample(2,values=(710000,12000,1000)),sample(2,values=(100,0,0)),sample(3,values=(46000,2000,10000))]
        for s in cases:
            with self.subTest(sensor=s['sensor']):
                with self.assertRaises(RuntimeError):m.Guard(.7,45).ingest(s,1000000,1)

    def test_declared_ntc_encoder_calibration_is_not_runtime_fault(self):
        g=m.Guard(.7,45)
        g.baseline_uncalibrated=m.baseline_uncalibrated_sensors([
            {'id':3,'baseline_flags':5},{'id':5,'baseline_flags':5},
            {'id':2,'baseline_flags':5}])
        self.assertEqual(g.baseline_uncalibrated,{3,5})
        for i in (3,5):g.ingest(sample(i,flags=5),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(2,flags=5),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(5,flags=5,status=-1),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(3,flags=5,values=(46000,2000,10000)),1000000,1)

    def test_undeclared_encoder_warning_remains_blocking(self):
        with self.assertRaises(RuntimeError):m.Guard(.7,45).ingest(sample(5,flags=5),1000000,1)

    def test_frozen_counter_rejected(self):
        g=m.Guard(.7,45);g.ingest(sample(1),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(1),1000000,1.1)

    def test_stall_and_sensor_dropout(self):
        g=m.Guard(.7,45)
        for i in range(1,6):g.ingest(sample(i,values=(0,100,0) if i==5 else None),1000000,10)
        g.check(10)
        g.pwm=40;g.motion_since=1
        g.check(10)  # A single zero must not be treated as a sustained stall.
        with self.assertRaisesRegex(RuntimeError,'rotation'):g.check(11)
        g.pwm=0
        with self.assertRaisesRegex(RuntimeError,'stale'):g.check(15)

    def test_reset_and_deadline_disable_heartbeat(self):
        c=object.__new__(m.ReferenceClient)
        c.watching=True;c.boot=2;c.expected_boot=1;c.owns_arm=True;c.deadline=None
        with patch.object(m.DeviceClient,'poll'):
            with self.assertRaisesRegex(RuntimeError,'reset'):c.poll()
            self.assertFalse(c.owns_arm)
            c.boot=1;c.deadline=0.1;c.owns_arm=True
            with self.assertRaisesRegex(RuntimeError,'deadline'):c.poll()
            self.assertFalse(c.owns_arm)

    def test_labels_keep_settling_out_of_steady(self):
        events=[dict(kind='phase_prepare',device_ms=100,name='up',role='reference',pwm=55),dict(kind='duty',device_ms=200,pwm=55),dict(kind='phase_start',device_ms=1000)]
        labels={'commanded_pwm_percent':0}
        index,labels=m.advance_labels(events,5000,0,labels)
        self.assertEqual(labels['phase_state'],'settling')
        _,labels=m.advance_labels(events,11000,index,labels)
        self.assertEqual(labels['phase_state'],'steady')

    def test_transient_gap_retained_without_becoming_healthy_label(self):
        g=m.Guard(.7,45);g.ingest(sample(1,flags=2),1000000,1)
        self.assertTrue(g.latest[1][1]['gap'])


class FakeClient:
    failure=None
    commands=[]
    clock=100.0
    def __init__(self,port,database,installation,motor,profile,guard):
        self.guard=guard;self.boot=1;self.expected_boot=None;self.watching=False;self.enforcing=False;self.owns_arm=False
        self.gateway=SimpleNamespace(store=Store(database,'004100173235510c36363436',installation,motor,profile))
        self.record=0;self.sequence=0;self.pwm=0;self.closed=False
    def request(self,op,arg=0,**kw):
        self.commands.append(op)
        if op=='duty' and self.failure=='duty':raise RuntimeError('Injected DUTY failure')
        if op=='duty' and self.failure=='interrupt':raise KeyboardInterrupt()
        if op=='duty':self.pwm=arg//100
        if op=='stop':self.pwm=0
        if op=='start':self.expected_boot=1
        return self.status()
    def status(self):return dict(device_ms=int(self.clock*1000),faults=0,duty=self.pwm*100,state=2 if self.pwm else 0)
    def capabilities(self):return {'api_major':1}
    def configuration(self):return dict(revision=1,configuration=dict(sensor_mask=31,ina_shunt_uohm=100000,adxl_hz=100,ina_hz=10,ntc_hz=5,encoder_hz=20))
    def sensor_descriptor(self,i):return {'id':i,'baseline_flags':5 if i in (3,5) else 1}
    def poll(self,seconds=0):
        FakeClient.clock+=max(seconds,.05)
        self.sequence+=1
        for sensor in range(1,6):
            self.record+=1
            v={1:(0,0,256),2:(100000,12000,1200),3:(25000,2000,10000),4:(25000,100000,50000),5:(30000 if self.pwm else 0,100,0)}[sensor]
            raw=struct.pack('<BBBBIIQIiiii',1,130,sensor,5 if sensor in (3,5) else 1,1,self.record,int(self.clock*1e6),self.sequence,0,*v)
            self.gateway.store.commit_sample(raw)
            if self.watching:self.guard.ingest(decode_sample(raw),int(self.clock*1e6),self.clock)
        if self.enforcing:self.guard.check(self.clock)
    def close(self):
        self.commands.append('close');self.gateway.store.db.close();self.closed=True
        if self.failure=='close':raise RuntimeError('Injected close failure')


class AcquisitionTests(unittest.TestCase):
    def simulate(self,failure=None):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'App/Data').mkdir(parents=True);(root/'App/Validation').mkdir()
            args=argparse.Namespace(max_current_a=.7,max_temp_c=45,max_pwm=70,port='fake',uid='004100173235510c36363436',motor_id='test',load_label='fixture',mounting_label='fixture',environment_label='lab',seed_db=None)
            FakeClient.failure=failure;FakeClient.commands=[];FakeClient.clock=100.
            phases=[dict(name='off',pwm=0,seconds=11,role='reference'),dict(name='on',pwm=40,seconds=11,role='validation')]
            with patch.object(m,'ROOT',root),patch.object(m,'ReferenceClient',FakeClient),patch.object(m.time,'monotonic',lambda:FakeClient.clock),contextlib.redirect_stdout(io.StringIO()):
                code=m.acquire(args,phases)
            out=next((root/'App/Data/motor-reference').iterdir())
            meta=json.loads((out/'session.json').read_text())
            self.assertTrue((out/'samples.csv').is_file())
            self.assertTrue((out/'SHA256.json').is_file())
            self.assertFalse(meta['healthy_reference_approved'])
            self.assertFalse(meta['model_updated'])
            self.assertNotIn('clear',FakeClient.commands)
            self.assertIn('stop',FakeClient.commands)
            with closing(sqlite3.connect(out/'session.sqlite')) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertGreater(db.execute('SELECT COUNT(*) FROM samples').fetchone()[0],0)
            with (out/'samples.csv').open() as f:
                import csv
                rows=list(csv.DictReader(f))
            self.assertTrue(all(r['motor_id']=='test' for r in rows))
            self.assertTrue(all('units_json' in r for r in rows))
            return code,meta
    def test_complete_run_exports_and_summarizes(self):
        code,meta=self.simulate();self.assertEqual(code,0);self.assertEqual(meta['status'],'completed_candidate')
    def test_command_failure_preserves_partial_data_and_stops(self):
        code,meta=self.simulate('duty');self.assertEqual(code,1);self.assertEqual(meta['status'],'aborted')
    def test_ctrl_c_preserves_partial_data_and_stops(self):
        code,meta=self.simulate('interrupt');self.assertEqual(code,1);self.assertEqual(meta['status'],'aborted')
    def test_close_failure_still_writes_report(self):
        code,meta=self.simulate('close');self.assertEqual(code,1);self.assertIn('close_error',meta)

if __name__=='__main__':unittest.main()
