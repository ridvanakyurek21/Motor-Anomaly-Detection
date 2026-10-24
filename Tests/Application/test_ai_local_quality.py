import struct
import unittest
from App.PC.api_v1 import decode_sample
from App.AI.local_quality import SensorAudit,decode_and_check


def sample(sequence=1,stamp=10000,status=0,flags=0,sensor=1,a=10):
    return decode_sample(bytes([1,130,sensor,flags])+struct.pack('<IIQIiiii',1,1,stamp,sequence,status,a,20,30))


class LocalQualityTests(unittest.TestCase):
    def test_invalid_never_enters_ranges(self):
        audit=SensorAudit(1,{'-5':'ADXL345_ERROR_I2C'})
        audit.add(sample(status=-5,a=999))
        r=audit.report()
        self.assertEqual(r['valid_value_ranges'],{})
        self.assertEqual(r['invalid_samples'],1)
        self.assertEqual(r['status_counts']['-5']['name'],'ADXL345_ERROR_I2C')

    def test_wrap_gap_duplicate_backward(self):
        audit=SensorAudit(1,{})
        for seq,t in ((0xFFFFFFFF,10),(0,20),(3,40),(3,40),(2,30)):
            audit.add(sample(sequence=seq,stamp=t))
        r=audit.report()
        self.assertEqual(r['sequence_wraps'],1)
        self.assertEqual(r['sequence_missing_lower_bound'],2)
        self.assertEqual(r['sequence_duplicates'],1)
        self.assertEqual(r['sequence_backward_or_ambiguous'],1)
        self.assertEqual(r['nonpositive_dt'],2)

    def test_all_flags_preserved(self):
        audit=SensorAudit(1,{})
        audit.add(sample(flags=15))
        self.assertTrue(all(n==1 for n in audit.report()['flags'].values()))
        self.assertIn('x_raw',audit.report()['valid_value_ranges'])

    def test_timing_descriptive(self):
        audit=SensorAudit(1,{})
        for n,t in enumerate((0,10000,20000,50000)):audit.add(sample(sequence=n,stamp=t))
        r=audit.report()
        self.assertEqual(r['positive_dt_lower_median_us'],10000)
        self.assertEqual(r['intervals_above_1_5_observed_median'],1)

    def test_wire_matches_every_sql_field(self):
        raw=bytes([1,130,1,0])+struct.pack('<IIQIiiii',1,2,10000,3,0,10,20,30)
        row=['d',1,2,1,0,10000,3,0,10,20,30,raw]
        self.assertTrue(decode_and_check(row)['valid'])
        for i in range(1,11):
            changed=row.copy();changed[i]+=1
            with self.assertRaises(ValueError):decode_and_check(changed)

    def test_unknown_status_and_invalid_wire(self):
        audit=SensorAudit(1,{})
        audit.add(sample(status=-999))
        self.assertEqual(audit.report()['status_counts']['-999']['name'],'UNKNOWN_INVALID_STATUS')
        with self.assertRaises(ValueError):decode_and_check(['d']+[0]*10+[b'bad'])

if __name__=='__main__':unittest.main()
