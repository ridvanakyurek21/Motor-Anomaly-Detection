"""Offline Store-backed session capture prototype. Never opens UART or sends commands."""
from App.PC.api_v1 import decode_result,decode_sample
from .session_packages import segment
from .raw_session_check import verify_raw_session

STEPS=('config_before',)+tuple('descriptor_'+str(i) for i in range(1,6))+('start','stop','config_after')


class SessionCapture:
    def __init__(self,store,session_id,boot):
        if not session_id or type(boot) is not int or boot<=0:raise ValueError('Session identity required')
        self.store=store;self.session_id=session_id;self.boot=boot
        self.events={};self.pending=None;self.used_requests=set();self.samples=set()
        self.state='preparing';self.failure=None;self.item=None;self.report=None

    def fail(self,reason):
        self.state='blocked';self.failure=reason
        raise ValueError(reason)

    def expect(self,name,request_id):
        if self.state in ('blocked','complete') or self.pending is not None:raise ValueError('Capture not ready for request')
        if name!=STEPS[len(self.events)]:raise ValueError('Unexpected evidence step')
        if type(request_id) is not int or request_id<=0 or request_id in self.used_requests:raise ValueError('Fresh request identity required')
        self.pending=(name,request_id);self.used_requests.add(request_id)
        # Existing DeviceClient owns command dispatch; this object only records expectations.

    def result(self,raw):
        if self.state in ('blocked','complete'):raise ValueError('Capture closed')
        d=decode_result(raw)
        if d['boot']!=self.boot:self.fail('Device reboot during session')
        if self.pending is None or d['id']!=self.pending[1]:self.fail('Unmatched reply')
        name,_=self.pending
        op=15 if name.startswith('descriptor_') else {'config_before':12,'start':9,'stop':10,'config_after':12}[name]
        if d['op']!=op or d['result']!=0:self.fail('Wrong or failed reply')
        if name.startswith('descriptor_') and d.get('sensor',{}).get('id')!=int(name.rsplit('_',1)[1]):self.fail('Wrong descriptor')
        self.store.message(raw)
        rowid=self.store.db.execute('SELECT last_insert_rowid()').fetchone()[0]
        self.events[name]=rowid;self.pending=None
        if name=='start':self.state='collecting'
        elif name=='stop':self.state='draining'
        elif name=='config_after':self.state='ready_to_finalize'

    def sample(self,raw):
        if self.state not in ('collecting','draining'):raise ValueError('Sample outside collection/drain phase')
        s=decode_sample(raw)
        if s['boot']!=self.boot:self.fail('Device reboot during session')
        ack=self.store.commit_sample(raw)  # Existing Store commits before returning STORED_ACK.
        self.samples.add(s['record'])
        return ack

    def finalize(self):
        if self.state!='ready_to_finalize' or not self.samples:raise ValueError('Complete evidence and samples required')
        item=dict(session_id=self.session_id,device=self.store.device_id,boot=self.boot,
                  installation=self.store.installation,first_record=min(self.samples),last_record=max(self.samples))
        db=self.store.db
        # All records in scope must have been explicitly observed by this capture.
        actual={r[0] for r in db.execute('SELECT record FROM samples WHERE device=? AND boot=? AND record BETWEEN ? AND ?',
                                       (item['device'],item['boot'],item['first_record'],item['last_record']))}
        if actual!=self.samples:self.fail('Unobserved records inside capture interval')
        item['measurement_summary']=segment(db,item)
        self.item=item;self.report=verify_raw_session(db,item,self.events)
        self.state='complete' if self.report['status']=='RAW_CONSISTENCY_ONLY' else 'blocked'
        return dict(session_id=self.session_id,state=self.state,item=item,event_rows=dict(self.events),
                    raw_check=self.report,training_reference_eligible=False,
                    hardware_connected=False,mode='offline_prototype')
