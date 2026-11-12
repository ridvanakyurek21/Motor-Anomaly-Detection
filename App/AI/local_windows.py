"""Conservative local ADXL count-domain windows, independent of frozen pilot."""
import math
from collections import Counter


class LocalAdxlWindows:
    def __init__(self, *, allow_estimated_time=False):
        if type(allow_estimated_time) is not bool:
            raise ValueError('Explicit boolean timing policy required')
        self.allow_estimated=allow_estimated_time
        self.buffer=[]; self.previous=None; self.identity=None
        self.stats=Counter(input_samples=0,rejected_samples=0,discarded_partial_samples=0,
                           windows=0,window_samples=0,continuity_breaks=0)
        self.reasons=Counter()

    def _reset(self):
        self.stats['discarded_partial_samples']+=len(self.buffer)
        self.buffer=[];self.previous=None

    def push(self, device, s):
        if s['sensor'] != 1: raise ValueError('ADXL stream required')
        identity=(device,s['boot'])
        if self.identity is not None and identity!=self.identity:
            self._reset();self.reasons['identity_change']+=1
        self.identity=identity
        self.stats['input_samples']+=1
        reasons=[]
        if not s['valid']: reasons.append('invalid_status')
        if s['flags'] & 2: reasons.append('gap_flag')
        if s['flags'] & 4: reasons.append('calibration_or_range_warning')
        if s['flags'] & ~7: reasons.append('unknown_flags')
        if s['time_estimated'] and not self.allow_estimated: reasons.append('estimated_time_disallowed')
        if reasons:
            self.reasons.update(reasons);self.stats['rejected_samples']+=1
            self._reset();return None
        if self.previous is not None:
            prev=self.previous
            sequence_ok=(s['sequence']-prev['sequence']) % (1<<32)==1
            time_ok=s['timestamp_us']-prev['timestamp_us']==10000
            provenance_ok=s['time_estimated']==prev['time_estimated']
            record_ok=s['record']>prev['record']
            if not all((sequence_ok,time_ok,provenance_ok,record_ok)):
                self.stats['continuity_breaks']+=1
                for ok,name in ((sequence_ok,'sequence_break'),(time_ok,'nonexact_10ms'),
                                (provenance_ok,'time_provenance_change'),(record_ok,'record_order')):
                    if not ok:self.reasons[name]+=1
                self._reset()
        self.previous=s; self.buffer.append(s)
        if len(self.buffer)<400:return None
        columns=[[x['values'][axis] for x in self.buffer] for axis in ('x_raw','y_raw','z_raw')]
        means=[math.fsum(col)/400 for col in columns]
        rms=[math.sqrt(math.fsum((v-m)**2 for v in col)/400) for col,m in zip(columns,means)]
        first=self.buffer[0]
        result=dict(feature_schema='local_adxl_counts_exact100_400_axis_v1',device=device,boot=s['boot'],
                    first_record=first['record'],last_record=s['record'],first_sequence=first['sequence'],
                    last_sequence=s['sequence'],start_us=first['timestamp_us'],end_us=s['timestamp_us'],
                    available_at_us=s['timestamp_us'],samples=400,nominal_window_s=4.0,
                    first_to_last_timestamp_s=3.99,time_estimated=s['time_estimated'],
                    units=['raw_count']*3,mean=means,rms_demeaned=rms,
                    pilot_model_compatible=False,physical_calibration_verified=False,
                    health='unknown',training_reference_eligible=False)
        self.buffer=[];self.stats['windows']+=1;self.stats['window_samples']+=400
        return result

    def summary(self):
        accounted=self.stats['rejected_samples']+self.stats['discarded_partial_samples']+self.stats['window_samples']+len(self.buffer)
        assert accounted==self.stats['input_samples']
        return dict(self.stats,pending_tail_samples=len(self.buffer),reasons=dict(self.reasons),
                    sample_coverage=self.stats['window_samples']/self.stats['input_samples'] if self.stats['input_samples'] else 0,
                    coverage_basis='sample_count_not_wall_clock',allow_estimated_time=self.allow_estimated)
