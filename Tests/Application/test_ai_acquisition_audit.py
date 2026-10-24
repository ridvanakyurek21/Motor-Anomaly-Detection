import struct
import unittest
from App.AI.acquisition_audit import decode_observation


def payload(op=12,result=0,kind=133):
    head=bytes([1,kind,op,result])+struct.pack('<IIIiIII',1,2,0,0,0,0,123)
    if kind==129:return head
    words=[] if result else [3,0]+[v for k in range(1,13) for v in (k,50)]
    return head+struct.pack('<II',0,len(words))+struct.pack('<'+'I'*len(words),*words)


class AcquisitionAuditTests(unittest.TestCase):
    def test_config_is_observation_not_binding(self):
        d=decode_observation(1,133,payload())
        self.assertTrue(d['configuration_observed'])
        self.assertEqual(d['configuration']['adxl_hz'],50)
        self.assertFalse(d['automatic_interval_binding'])

    def test_denied_change_not_configuration(self):
        d=decode_observation(1,133,payload(op=13,result=3))
        self.assertFalse(d['configuration_observed'])
        self.assertNotIn('configuration',d)

    def test_wrong_boot_kind_or_malformed_rejected(self):
        for boot,kind,raw in ((2,133,payload()),(1,129,payload()),(1,133,b'bad')):
            with self.assertRaises(ValueError):decode_observation(boot,kind,raw)

    def test_legacy_result_not_config(self):
        d=decode_observation(1,129,payload(op=9,kind=129))
        self.assertFalse(d['configuration_observed'])

if __name__=='__main__':unittest.main()
