"""Audit-specific boundary tests; not model performance tests."""
import tempfile
import unittest
import struct
import zlib
from App.AI.tools.audit_phone_pairs import columns_from_payload
from pathlib import Path
from App.AI.tools.audit_records import COLUMNS, identity, scan


class AuditTests(unittest.TestCase):
    def test_wrap_gap_reset_and_missing_numeric(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'sample.csv'
            p.write_text(','.join(COLUMNS)+'\n'+
                         '0,0,0,0,0,0,0,0,0,0,0,65535,\n'+
                         '1000,0,0,0,0,0,0,0,0,0,1,0,0.001\n'+
                         '4000,0,0,0,0,0,0,0,0,0,0,3,0.003\n'+
                         '3000,0,0,0,0,0,0,0,0,0,0,4,0.001\n'+
                         '5000,nan,0,0,0,0,0,0,0,0,0,5,0.002\n')
            r=scan(p)
            self.assertEqual(r['rows'],5)
            self.assertEqual(r['counters']['valid_sequence_wraps'],1)
            self.assertEqual(r['counters']['sequence_discontinuities'],1)
            self.assertEqual(r['counters']['nonincreasing_timestamp'],1)
            self.assertEqual(r['counters']['dt_timestamp_mismatch'],1)
            self.assertEqual(r['counters']['invalid_numeric'],1)
            self.assertEqual(r['intervals_gt_1_5_median'],1)

    def test_exception_preserves_environment_flag(self):
        r=identity('analize_healthy11_500rpm_ENV_38mA_mait')
        self.assertEqual(r['quality'],'ENV')
        self.assertEqual(r['brake_setting_ma'],38)
        self.assertIsNone(r['physical_motor_id'])
        self.assertTrue(r['filename_exception'])

    def test_background_is_not_healthy_running(self):
        self.assertEqual(identity('analize_0rpm_0mA')['health'],'not_applicable')
        with self.assertRaises(ValueError):identity('new_unknown_file')

class MatPayloadTests(unittest.TestCase):
    def test_known_real_double_columns(self):
        header=b'MATLAB 5.0 MAT-file,'.ljust(126,b' ')+b'IM'
        matrices=[]
        for column in range(6):
            matrices.append(struct.pack('<14I',14,64,6,8,6,0,5,8,2,1,1,0,9,16)
                            +struct.pack('<2d',column+0.5,column-0.25))
        payload=zlib.compress(b'MCOS table'+b''.join(matrices))
        columns,evidence=columns_from_payload(header+struct.pack('<II',15,len(payload))+payload,2)
        self.assertEqual(list(columns[5]),[5.5,4.75])
        self.assertEqual(len(evidence),6)

    def test_rejects_non_mat_and_truncated_stream(self):
        with self.assertRaises(ValueError):
            columns_from_payload(b'not a MAT file', 2)
        header=b'MATLAB 5.0 MAT-file,'.ljust(126,b' ')+b'IM'
        with self.assertRaises(ValueError):
            columns_from_payload(header+struct.pack('<II',15,100)+b'x', 2)

    def test_wrong_matrix_layout_is_not_silently_accepted(self):
        header=b'MATLAB 5.0 MAT-file,'.ljust(126,b' ')+b'IM'
        payload=zlib.compress(b'MCOS table with no verified numeric columns')
        with self.assertRaises(ValueError):
            columns_from_payload(header+struct.pack('<II',15,len(payload))+payload, 2)

if __name__=='__main__':unittest.main()
