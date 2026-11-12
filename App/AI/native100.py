"""Bounded-memory native 100 Hz windows. No resampling, imputation or model fit."""
import math
from .schema_v2 import RecordV2


class Native100Windows:
    """State survives chunk boundaries; gaps and selected-channel issues reset it.

    Per-axis RMS is a diagnostic summary in the declared unit, not the pilot's
    log-vector feature schema. Unknown-unit data remain unknown-unit data.
    """
    def __init__(self, record: RecordV2, channel_names, *, allow_estimated_time=False):
        if record.nominal_grid_hz!=100:
            raise ValueError('Native path requires 100 Hz metadata; no implicit downsampling')
        if record.time_origin=='source_nominal_synthetic' and not allow_estimated_time:
            raise ValueError('Estimated timing requires explicit opt-in')
        if not channel_names or len(set(channel_names))!=len(channel_names):
            raise ValueError('Unique selected channels required')
        names=[c.name for c in record.channels]
        self.indices=tuple(names.index(n) for n in channel_names)
        self.channels=tuple(record.channels[i] for i in self.indices)
        self.record=record;self.allow_estimated=allow_estimated_time
        self.buffer=[];self.previous=None
        self.stats=dict(input_samples=0,selected_channel_invalid=0,time_invalid=0,
                        continuity_breaks=0,discarded_buffer_samples=0,windows=0,window_samples=0)

    def _reset(self):
        self.stats['discarded_buffer_samples']+=len(self.buffer)
        self.buffer=[]

    def push(self,sample):
        self.stats['input_samples']+=1
        if sample.time_estimated and not self.allow_estimated:
            raise ValueError('Unexpected estimated time')
        if sample.time_estimated != (self.record.time_origin=='source_nominal_synthetic'):
            raise ValueError('Sample/record timestamp provenance mismatch')
        if len(sample.values)!=len(self.record.channels):raise ValueError('Channel schema mismatch')
        if sample.time_issues:
            self.stats['time_invalid']+=1;self._reset();self.previous=None;return None
        if not sample.usable(self.indices):
            self.stats['selected_channel_invalid']+=1;self._reset();self.previous=None;return None
        if self.previous is not None:
            # This path intentionally accepts only an exact native grid.
            if sample.index!=self.previous.index+1 or sample.timestamp_us-self.previous.timestamp_us!=10000:
                self.stats['continuity_breaks']+=1;self._reset()
        self.previous=sample;self.buffer.append(sample)
        if len(self.buffer)<400:return None
        columns=[[s.values[i] for s in self.buffer] for i in self.indices]
        means=[math.fsum(v)/len(v) for v in columns]
        rms=[math.sqrt(math.fsum((x-m)**2 for x in v)/len(v)) for v,m in zip(columns,means)]
        result=dict(record_id=self.record.record_id,feature_schema='native100_4s_axis_rms_demeaned_v1',
                    first_index=self.buffer[0].index,last_index=sample.index,
                    start_us=self.buffer[0].timestamp_us,end_us=sample.timestamp_us,
                    available_at_us=sample.timestamp_us,sample_count=400,
                    nominal_window_s=4.0,first_to_last_timestamp_s=3.99,
                    time_origin=self.record.time_origin,measured_duration_verified=False if sample.time_estimated else True,
                    channels=[c.name for c in self.channels],units=[c.unit for c in self.channels],
                    unit_evidence=[c.unit_evidence for c in self.channels],mean=means,rms_demeaned=rms,
                    physical_unit_comparison_allowed=all(c.unit is not None for c in self.channels),
                    pilot_model_compatible=False)
        self.buffer=[];self.stats['windows']+=1;self.stats['window_samples']+=400
        return result

    def summary(self):
        return dict(self.stats,pending_tail_samples=len(self.buffer),
                    sample_coverage=self.stats['window_samples']/self.stats['input_samples'] if self.stats['input_samples'] else 0,
                    coverage_basis='sample_count; not measured wall-clock exposure')
