import hashlib
import itertools
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from App.AI.schema_v2 import FileRef
from App.AI.adapters_v2 import record_from_manifest, phone_samples, openbldc_samples, read_verified, BL_COLUMNS
from App.AI.native100 import Native100Windows


def phone_record():
    return record_from_manifest(dict(source='rs4vz8n3t5',source_version=1,record_id='phone:test',
        file_paths=['sample.csv'],file_hashes={'sample.csv':'a'*64},physical_motor_id=None,session_id=None,
        conservative_asset_group='unknown',equivalence_group='phone:test',
        annotation={'health':'healthy','evidence':'fixture'}))


def samples(n):
    return phone_samples(iter(['gX;gY;gZ;gUserX;gUserY;gUserZ']+
                              [';'.join([str(math.sin(2*math.pi*10*i/100)), '0','1','0','0','0']) for i in range(n)]))


class AdapterTests(unittest.TestCase):
    def test_phone_preserves_unknown_units_and_synthetic_time(self):
        r=phone_record();s=list(samples(2))
        self.assertTrue(all(c.unit is None for c in r.channels))
        self.assertIsNone(r.audited_median_hz)
        self.assertEqual(s[1].timestamp_us,10000)
        self.assertTrue(s[1].time_estimated)
        with self.assertRaises(ValueError):Native100Windows(r,['gX'])

    def test_rail_is_channel_local_and_sequence_wrap_valid(self):
        rows=[','.join(BL_COLUMNS),'0,1,2,3,4,524287,6,10,100,20,1,65535,',
              '1000,1,2,3,4,5,6,10,100,20,0,0,0.001']
        a,b=list(openbldc_samples(rows))
        self.assertTrue(a.usable((0,1,2)))
        self.assertFalse(a.usable((3,4,5)))
        self.assertEqual(b.time_issues,())
        self.assertAlmostEqual(a.values[8],20*10/32768)

    def test_malformed_rows_fail_and_nonfinite_is_masked(self):
        with self.assertRaises(ValueError):list(phone_samples(['gX;gY;gZ;gUserX;gUserY;gUserZ','1;2']))
        s=next(phone_samples(['gX;gY;gZ;gUserX;gUserY;gUserZ','nan;0;1;2;3;4']))
        self.assertFalse(s.usable((0,)))
        self.assertTrue(s.usable((1,2)))

    def test_hash_mismatch_fails_before_samples(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'sample.csv';p.write_text('gX;gY;gZ;gUserX;gUserY;gUserZ\n0;0;1;0;0;0\n')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):next(read_verified(d,phone_record()))
            r=replace(phone_record(),files=(FileRef('sample.csv',hashlib.sha256(p.read_bytes()).hexdigest(),'csv'),))
            self.assertEqual(len(list(read_verified(d,r))),1)

    def test_unsupported_version_fails(self):
        with self.assertRaises(ValueError):record_from_manifest({'source':'rs4vz8n3t5','source_version':2,'annotation':{}})


class NativeTests(unittest.TestCase):
    def test_known_sine_rms_and_units(self):
        w=Native100Windows(phone_record(),['gX','gZ'],allow_estimated_time=True)
        out=[y for s in samples(400) if (y:=w.push(s)) is not None]
        self.assertAlmostEqual(out[0]['rms_demeaned'][0],math.sqrt(.5))
        self.assertAlmostEqual(out[0]['rms_demeaned'][1],0)
        self.assertFalse(out[0]['physical_unit_comparison_allowed'])
        self.assertFalse(out[0]['pilot_model_compatible'])
        self.assertFalse(out[0]['measured_duration_verified'])

    def test_chunk_boundaries_do_not_change_results(self):
        data=list(samples(900))
        def run(chunks):
            w=Native100Windows(phone_record(),['gX'],allow_estimated_time=True);out=[]
            for chunk in chunks:
                for s in chunk:
                    result=w.push(s)
                    if result:out.append(result)
            return out,w.summary()
        self.assertEqual(run([data]),run([data[:3],data[3:417],data[417:]]))
        self.assertEqual(run([data])[1]['pending_tail_samples'],100)

    def test_gap_and_invalid_selected_channel_break_windows(self):
        data=list(samples(800));w=Native100Windows(phone_record(),['gX'],allow_estimated_time=True)
        out=[y for s in data[:200]+data[201:] if (y:=w.push(s)) is not None]
        self.assertEqual(len(out),1);self.assertEqual(out[0]['first_index'],201)
        self.assertEqual(w.summary()['discarded_buffer_samples'],200)
        w=Native100Windows(phone_record(),['gX'],allow_estimated_time=True)
        data[200]=replace(data[200],channel_issues=(('bad',),(),(),(),(),()))
        out=[y for s in data if (y:=w.push(s)) is not None]
        self.assertEqual(out[0]['first_index'],201)
        self.assertEqual(w.summary()['selected_channel_invalid'],1)

    def test_wrong_rate_and_timestamp_provenance_rejected(self):
        with self.assertRaises(ValueError):Native100Windows(replace(phone_record(),nominal_grid_hz=1000),['gX'])
        w=Native100Windows(phone_record(),['gX'],allow_estimated_time=True)
        with self.assertRaises(ValueError):w.push(replace(next(samples(1)),time_estimated=False))

if __name__=='__main__':unittest.main()
