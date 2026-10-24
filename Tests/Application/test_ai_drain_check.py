import struct,unittest
from App.AI.drain_check import assess_drain


def raw(op,words,time=100,boot=1):
    return bytes([1,133,op,0])+struct.pack('<IIIiIII',boot,op,0,0,0,0,time)+struct.pack('<II',0,len(words))+struct.pack('<'+'I'*len(words),*words)


class DrainTests(unittest.TestCase):
    def setUp(self):
        self.s=[100,0,0,0,0,0,1,31,1,0]
        self.d=[0]*16;self.d[9]=2;self.d[14]=3;self.d[11]=1
    def check(self):return assess_drain(raw(17,self.s),raw(14,self.d,101),boot=1,db_committed=2,db_last_record=2)
    def test_empty_never_proves_drain(self):
        r=self.check();self.assertEqual(r['status'],'EMPTY_OBSERVED_NOT_PROVEN');self.assertFalse(r['drain_proven'])
    def test_active_or_producer_held(self):
        self.s[4]=1;self.assertIn('acquisition_active',self.check()['reasons'])
        self.s[4]=0;self.d[14]=1;self.assertIn('producers_not_idle',self.check()['reasons'])
    def test_queue_and_spool_nonzero(self):
        self.d[8]=1;self.d[15]=1
        self.assertEqual(set(self.check()['reasons']),{'queued_samples_nonzero','spool_count_nonzero'})
    def test_commit_disagreement(self):
        self.d[9]=1;self.assertIn('commit_and_last_record_disagree',self.check()['reasons'])
    def test_wrong_boot_and_reply_type(self):
        with self.assertRaises(ValueError):assess_drain(raw(17,self.s,boot=2),raw(14,self.d),boot=1,db_committed=2,db_last_record=2)
        with self.assertRaises(ValueError):assess_drain(raw(14,self.d),raw(17,self.s),boot=1,db_committed=2,db_last_record=2)

if __name__=='__main__':unittest.main()
