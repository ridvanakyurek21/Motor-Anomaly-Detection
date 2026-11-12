"""Adapter for the existing UART owner. Does not open a serial port or control motion."""
import copy
from .engine import evaluate
from .decision import AlarmDecision
from .context import transition_context

class StreamMonitor:
    def __init__(self,model):
        self.model=model;self.boot=None;self.samples=[];self.commands=[];self.start=None;self.latest={};self.decision=AlarmDecision()
    def command(self,reply):
        if reply['result']!=0:return
        if reply['op'] not in (3,4,5,6):return
        if self.boot is not None and reply['boot']!=self.boot:raise ValueError('Boot mismatch; create new monitor')
        when=reply['device_ms']*1000
        if self.start is not None and when<self.start:raise ValueError('Late command evidence')
        if self.boot is None:self.boot=reply['boot']
        self.commands.append((when,reply['duty']/100));self.commands.sort()
    def sample(self,sample):
        sample=copy.deepcopy(sample)
        if self.boot is None:self.boot=sample['boot']
        if sample['boot']!=self.boot:raise ValueError('Device reset; create new monitor')
        sensor=sample['sensor']
        if sensor not in (1,2,3,4,5):raise ValueError('Unsupported sensor')
        stamp=sample['timestamp_us']
        if self.start is None:self.start=stamp//5000000*5000000
        if stamp<self.start:raise ValueError('Late sample evidence')
        self.samples.append(sample);self.latest[sensor]=max(stamp,self.latest.get(sensor,stamp))
        if len(self.samples)>4096:raise ValueError('Sensor stalled or backlog too large; no health decision')
        results=[]
        while len(self.latest)==5 and min(self.latest.values())>=self.start+5000000:
            end=self.start+5000000
            commands=[c for c in self.commands if c[0]<end]
            if not commands:
                result=dict(status='invalid_data',anomaly_score=None,review_required=True,reason='No applied command evidence',deployment_approved=False)
            else:
                when,pwm=commands[-1]
                state='transition' if when>self.start-10000000 else 'stopped' if pwm==0 else 'steady'
                request={k:copy.deepcopy(self.model['contract'][k]) for k in ('motor_id','device_uid','mounting_label','load_label','configuration')}
                request.update(start_us=self.start,end_us=end,pwm_percent=pwm,operating_state=state,transition_context=transition_context(self.commands,self.start,end),samples=[s for s in self.samples if self.start<=s['timestamp_us']<end])
                result=evaluate(self.model,request)
            results.append(self.decision.apply(dict(start_us=self.start,end_us=end,**result)))
            self.samples=[s for s in self.samples if s['timestamp_us']>=end]
            past=[c for c in self.commands if c[0]<end]
            recent=[c for c in past if c[0]>end-15000000]
            earlier=[c for c in past if c[0]<=end-15000000]
            self.commands=earlier[-1:]+recent+[c for c in self.commands if c[0]>=end]
            self.start=end
        return results
