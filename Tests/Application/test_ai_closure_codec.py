import json,unittest
from dataclasses import replace
from App.AI.acquisition_model import AcquisitionModel,Closure
from App.AI.closure_codec import encode_closure,decode_closure,ClosureRegistry,legacy_peer_policy


class ClosureCodecTests(unittest.TestCase):
    def setUp(self):self.c=Closure(1,1,2,3,5,2,4,5)
    def decode(self,b):return decode_closure(b,expected_device='d',expected_boot=1)
    def test_round_trip_and_canonical_bytes(self):
        b=encode_closure('d',self.c);self.assertEqual(self.decode(b),self.c)
        self.assertEqual(b,encode_closure('d',self.decode(b)))
    def test_empty_model_round_trip(self):
        m=AcquisitionModel(1);m.start(1,1);m.stop(1);c=m.seal()
        self.assertEqual(self.decode(encode_closure('d',c)),c)
    def test_inconsistent_boundaries_bool_and_overflow(self):
        for changes in (dict(count=3),dict(first_record=3),dict(boot=True),dict(end_cursor=0xFFFFFFFF),dict(count=0)):
            with self.assertRaises(ValueError):encode_closure('d',replace(self.c,**changes))
    def test_wrong_peer_and_version(self):
        b=encode_closure('d',self.c)
        with self.assertRaises(ValueError):decode_closure(b,expected_device='x',expected_boot=1)
        d=json.loads(b);d['schema']='future'
        with self.assertRaises(ValueError):self.decode(json.dumps(d).encode())
    def test_duplicates_and_extra_fields(self):
        b=encode_closure('d',self.c)
        with self.assertRaises(ValueError):self.decode(b.replace(b'"boot":1',b'"boot":1,"boot":1'))
        d=json.loads(b);d['approval']=True
        with self.assertRaises(ValueError):self.decode(json.dumps(d).encode())
    def test_size_invalid_json_and_nonfinite(self):
        for b in (b'x'*4097,b'bad',b'\xff',b'{"x":NaN}'):
            with self.assertRaises(ValueError):self.decode(b)
    def test_replay_idempotent_conflict_rejected(self):
        r=ClosureRegistry();b=encode_closure('d',self.c)
        self.assertFalse(r.accept(b,expected_device='d',expected_boot=1)['duplicate'])
        self.assertTrue(r.accept(b,expected_device='d',expected_boot=1)['duplicate'])
        c=replace(self.c,end_cursor=6,last_record=6,count=3)
        with self.assertRaises(ValueError):r.accept(encode_closure('d',c),expected_device='d',expected_boot=1)
    def test_legacy_never_sends_new_command(self):
        p=legacy_peer_policy();self.assertFalse(p['send_new_opcode']);self.assertFalse(p['drain_proven'])

if __name__=='__main__':unittest.main()
