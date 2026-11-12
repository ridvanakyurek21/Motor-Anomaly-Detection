"""Research-only bounded phase-spread windows. Not a validated acquisition policy."""
import math
from collections import Counter


class PhaseWindows:
    def __init__(self, max_phase_span_us):
        if type(max_phase_span_us) is not int or max_phase_span_us<0:
            raise ValueError('Explicit nonnegative integer sensitivity bound required')
        self.bound=max_phase_span_us;self.buffer=[];self.identity=None
        self.low=0;self.high=0;self.stats=Counter(input_samples=0,rejected_samples=0,discarded_samples=0,windows=0,window_samples=0)
        self.reasons=Counter()

    def reset(self, reason):
        self.stats['discarded_samples']+=len(self.buffer);self.buffer=[]
        self.low=self.high=0;self.reasons[reason]+=1

    def push(self,device,s):
        if s['sensor']!=1:raise ValueError('ADXL only')
        self.stats['input_samples']+=1
        identity=(device,s['boot'])
        if self.identity is not None and self.identity!=identity:self.reset('identity_change')
        self.identity=identity
        if not s['valid'] or s['flags'] & ~1:
            self.reset('status_or_flag');self.stats['rejected_samples']+=1;return None
        if self.buffer:
            prev=self.buffer[-1]
            if ((s['sequence']-prev['sequence'])%(1<<32)!=1 or s['record']<=prev['record'] or
                s['timestamp_us']<=prev['timestamp_us'] or s['time_estimated']!=prev['time_estimated']):
                self.reset('continuity')
        if self.buffer:
            residual=s['timestamp_us']-self.buffer[0]['timestamp_us']-len(self.buffer)*10000
            low=min(self.low,residual);high=max(self.high,residual)
            if high-low>self.bound:self.reset('phase_span')
            else:self.low,self.high=low,high
        self.buffer.append(s)
        if len(self.buffer)<400:return None
        cols=[[s['values'][k] for s in self.buffer] for k in ('x_raw','y_raw','z_raw')]
        means=[math.fsum(c)/400 for c in cols]
        rms=[math.sqrt(math.fsum((v-m)**2 for v in c)/400) for c,m in zip(cols,means)]
        first,last=self.buffer[0],self.buffer[-1]
        result=dict(feature_schema='research_local_counts_phase400_v1',max_phase_span_us=self.bound,
            observed_phase_span_us=self.high-self.low,first_record=first['record'],last_record=last['record'],
            start_us=first['timestamp_us'],end_us=last['timestamp_us'],observed_span_s=(last['timestamp_us']-first['timestamp_us'])/1e6,
            samples=400,mean=means,rms_demeaned=rms,unit='raw_count',time_estimated=last['time_estimated'],
            timing_verified=False,training_reference_eligible=False,pilot_model_compatible=False)
        self.stats['windows']+=1;self.stats['window_samples']+=400
        self.buffer=[];self.low=self.high=0
        return result

    def summary(self):
        assert sum(self.stats[k] for k in ('rejected_samples','discarded_samples','window_samples'))+len(self.buffer)==self.stats['input_samples']
        return dict(self.stats,pending_samples=len(self.buffer),reasons=dict(self.reasons),
                    max_phase_span_us=self.bound,training_reference_eligible=False)


def synthetic_sample(n, *, stamp_us=None,value=None,sequence=None):
    return dict(sensor=1,boot=1,record=n+1,sequence=n if sequence is None else sequence,
                timestamp_us=n*10000 if stamp_us is None else stamp_us,valid=True,flags=1,time_estimated=True,
                values=dict(x_raw=math.sin(2*math.pi*13*n/100) if value is None else value,y_raw=0,z_raw=0))
