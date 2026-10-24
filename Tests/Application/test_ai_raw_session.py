import sqlite3,struct,unittest
from App.AI.raw_session_check import verify_raw_session
from App.AI.session_packages import segment


class RawSessionTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE messages(device,boot,kind,raw); CREATE TABLE streams(device,boot,committed); CREATE TABLE samples(device,boot,record,installation,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,raw,received_utc_ns);')
        self.db.execute("INSERT INTO streams VALUES('d',1,2)")
        for n in (1,2):
            raw=bytes([1,130,1,1])+struct.pack('<IIQIiiii',1,n,110000+n*10000,n,0,1,2,3)
            self.db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',('d',1,n,'i',1,1,110000+n*10000,n,0,1,2,3,raw,0))
        self.item=dict(device='d',boot=1,installation='i',first_record=1,last_record=2)
        self.item['measurement_summary']=segment(self.db,self.item)
        settings=[31,100,10,5,1,20,3960,3950,10000,10000,100000,800]
        words=[1,0]+[v for k,val in enumerate(settings,1) for v in (k,val)]
        self.refs={};self.add('config_before',12,10,words)
        units=[[1,1,1],[2,3,4],[5,6,7],[5,8,9],[10,11,12]]
        divisors=[[1,1,1],[1000000,1000,1000],[1000,1,1],[1000,1,1000],[1000,1,1]]
        for i,rate in enumerate((100,10,5,1,20),1):
            w=[i,3,rate,1,rate,0,0,0]+units[i-1]+divisors[i-1]+[1000,1,1]
            self.add('descriptor_'+str(i),15,20+i,w,selector=i)
        self.add('start',9,100);self.add('stop',10,200);self.add('config_after',12,210,words)

    def add(self,name,op,ms,words=None,selector=0):
        kind=129 if words is None else 133
        request=len(self.refs)+1
        raw=bytes([1,kind,op,0])+struct.pack('<IIIiIII',1,request,0,0,0,0,ms)
        if words is not None:raw+=struct.pack('<II',selector,len(words))+struct.pack('<'+'I'*len(words),*words)
        c=self.db.execute('INSERT INTO messages VALUES(?,?,?,?)',('d',1,kind,raw));self.refs[name]=c.lastrowid

    def test_complete_raw_is_not_training_approval(self):
        r=verify_raw_session(self.db,self.item,self.refs)
        self.assertEqual(r['errors'],[]);self.assertEqual(r['status'],'RAW_CONSISTENCY_ONLY')
        self.assertFalse(r['training_reference_eligible'])

    def test_missing_or_wrong_reply(self):
        del self.refs['start']
        self.assertIn('start:missing_row',verify_raw_session(self.db,self.item,self.refs)['errors'])
        self.refs['start']=self.refs['stop']
        self.assertIn('start:wrong_or_failed_reply',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_insufficient_commit(self):
        self.db.execute('UPDATE streams SET committed=1')
        self.assertIn('commit_does_not_cover_interval',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_segment_tamper(self):
        self.db.execute('UPDATE samples SET v0=999')
        self.assertIn('segment_summary_mismatch',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_wrong_device(self):
        self.db.execute("UPDATE messages SET device='other' WHERE rowid=?",(self.refs['start'],))
        self.assertIn('start:wrong_device_or_boot',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_changed_configuration(self):
        row=self.refs['config_after'];raw=bytearray(self.db.execute('SELECT raw FROM messages WHERE rowid=?',(row,)).fetchone()[0])
        struct.pack_into('<I',raw,40,2)
        self.db.execute('UPDATE messages SET raw=? WHERE rowid=?',(raw,row))
        self.assertIn('configuration_changed',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_descriptor_unit_mismatch(self):
        row=self.refs['descriptor_1'];raw=bytearray(self.db.execute('SELECT raw FROM messages WHERE rowid=?',(row,)).fetchone()[0])
        struct.pack_into('<I',raw,40+8*4,2)
        self.db.execute('UPDATE messages SET raw=? WHERE rowid=?',(raw,row))
        self.assertIn('descriptor_config_or_units:1',verify_raw_session(self.db,self.item,self.refs)['errors'])

    def test_intermediate_change_detected_even_with_equal_endpoints(self):
        raw=bytearray(self.db.execute('SELECT raw FROM messages WHERE rowid=?',(self.refs['config_before'],)).fetchone()[0])
        raw[2]=13
        struct.pack_into('<I',raw,28,150)
        struct.pack_into('<I',raw,40,2)
        self.db.execute('INSERT INTO messages VALUES(?,?,?,?)',('d',1,133,raw))
        self.assertIn('recorded_intermediate_config_change',verify_raw_session(self.db,self.item,self.refs)['errors'])

if __name__=='__main__':unittest.main()
