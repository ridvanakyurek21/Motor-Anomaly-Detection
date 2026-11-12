"""Single-owner adapter over an existing DeviceClient. Does not open/close UART."""
from App.PC.api_v1 import decode_result
from .session_capture import STEPS


class ClientSessionObserver:
    def __init__(self,client,session_id):
        if client.closed or client.gateway is None or not client.boot or not session_id:
            raise ValueError('Open discovered client and session ID required')
        self.client=client;self.session_id=session_id;self.boot=client.boot
        self.db=client.gateway.store.db;self.device=client.gateway.store.device_id
        self.events={};self.state='preparing';self.error=None;self.sample_count=0
        self.cursor=self.db.execute('SELECT COALESCE(MAX(record),0) FROM samples WHERE device=? AND boot=?',(self.device,self.boot)).fetchone()[0]
        self.initial_cursor=self.cursor
        self.first_record=None;self.drain_proven=False

    def _check(self):
        if self.state in ('uncertain','cancelled'):raise RuntimeError('Session requires reconciliation')
        if self.client.closed or self.client.boot!=self.boot:
            self.state='uncertain';self.error='closed_or_rebooted';raise ConnectionError(self.error)

    def request_and_bind(self,name,*,timeout=3):
        self._check()
        if len(self.events)>=len(STEPS) or name!=STEPS[len(self.events)]:raise ValueError('Unexpected evidence step')
        op,arg=(15,int(name.rsplit('_',1)[1])) if name.startswith('descriptor_') else ({'config_before':12,'start':9,'stop':10,'config_after':12}[name],0)
        mark=self.db.execute('SELECT COALESCE(MAX(rowid),0) FROM messages').fetchone()[0]
        try:
            reply=self.client.request(op,arg,timeout=timeout)
            self._check()
            matches=[]
            for rowid,raw in self.db.execute('SELECT rowid,raw FROM messages WHERE rowid>? AND device=? AND boot=? AND kind IN (129,133) ORDER BY rowid',(mark,self.device,self.boot)):
                decoded=decode_result(bytes(raw))
                if decoded['id']==reply['id'] and decoded['op']==op:
                    if decoded!=reply:raise ValueError('Stored payload and client reply disagree')
                    matches.append((rowid,bytes(raw)))
            if not matches or len({raw for _,raw in matches})!=1:raise ValueError('Reply missing or conflicting in committed store')
            if reply['boot']!=self.boot or reply['result']!=0:raise ValueError('Unsuccessful reply')
            if op==15 and reply.get('sensor',{}).get('id')!=arg:raise ValueError('Wrong descriptor')
        except Exception as exc:
            self.state='uncertain';self.error=type(exc).__name__+': '+str(exc);raise
        self.events[name]=matches[0][0]
        if name=='start':self.state='collecting'
        elif name=='stop':self.state='draining'
        elif name=='config_after':self.state='evidence_observed'
        return reply

    def poll_once(self):
        self._check()
        try:
            self.client.poll(0)  # Caller owns scheduling; no long scan or second thread.
            self._check()
            if self.state not in ('collecting','draining','evidence_observed'):return []
            samples=self.client.samples_after(self.cursor,limit=512)
            for s in samples:
                if s['boot']!=self.boot or s['record']<=self.cursor:raise ValueError('Invalid committed cursor ordering')
                if self.first_record is None:self.first_record=s['record']
                self.cursor=s['record'];self.sample_count+=1
            return samples
        except Exception as exc:
            self.state='uncertain';self.error=type(exc).__name__+': '+str(exc);raise

    def cancel(self):
        # Cancellation stops observation, not hardware. The owner must reconcile acquisition.
        self.state='cancelled';self.error='Owner must reconcile acquisition; no command sent'

    def checkpoint(self):
        return dict(schema='client-observer-checkpoint-v1',session_id=self.session_id,device=self.device,
                    boot=self.boot,initial_cursor=self.initial_cursor,last_record=self.cursor,
                    first_record=self.first_record,observed_samples=self.sample_count,event_rows=dict(self.events),
                    state=self.state,error=self.error,drain_proven=False,training_reference_eligible=False,
                    resumable=False,requires_owner_reconciliation=self.state in ('uncertain','cancelled'))
