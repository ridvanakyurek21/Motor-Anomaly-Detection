"""Offline SDK-based quality observations; no physical calibration approval."""
from collections import Counter
from App.PC.api_v1 import decode_sample, SENSORS


class SensorAudit:
    def __init__(self, sensor, status_codes):
        self.sensor=sensor; self.codes=status_codes
        self.count=0; self.invalid=0; self.flags=Counter(); self.status=Counter()
        self.dt=Counter(); self.previous=None; self.sequence_missing=0
        self.sequence_duplicates=0; self.sequence_backward=0; self.sequence_wraps=0
        self.ranges={}; self.first=None; self.last=None

    def add(self, s):
        if s['sensor'] != self.sensor: raise ValueError('Wrong sensor stream')
        self.count+=1; self.invalid+=int(not s['valid'])
        self.status[str(s['status'])]+=1
        for mask,name in ((1,'time_estimated'),(2,'gap'),(4,'uncalibrated_or_range_warning')):
            self.flags[name]+=int(bool(s['flags'] & mask))
        self.flags['unknown_bits']+=int(bool(s['flags'] & ~7))
        stamp=s['timestamp_us']; sequence=s['sequence']
        if self.first is None: self.first=stamp
        self.last=stamp
        if self.previous is not None:
            old_stamp,old_seq=self.previous
            self.dt[stamp-old_stamp]+=1
            delta=(sequence-old_seq) % (1<<32)
            if delta==0: self.sequence_duplicates+=1
            elif delta >= (1<<31): self.sequence_backward+=1
            else:
                self.sequence_missing+=delta-1
                self.sequence_wraps+=int(sequence<old_seq)
        self.previous=(stamp,sequence)
        if s['valid']:
            for key,value in s['values'].items():
                bounds=self.ranges.setdefault(key,[value,value])
                bounds[0]=min(bounds[0],value); bounds[1]=max(bounds[1],value)

    def report(self):
        positives=sorted((d,n) for d,n in self.dt.items() if d>0)
        total=sum(n for _,n in positives)
        median=None; cumulative=0
        for d,n in positives:
            cumulative+=n
            if cumulative >= (total+1)//2:
                median=d; break
        return dict(sensor=self.sensor,name=SENSORS[self.sensor],samples=self.count,
            invalid_samples=self.invalid,status_counts={k:dict(count=n,name=self.codes.get(k,'UNKNOWN_INVALID_STATUS')) for k,n in sorted(self.status.items())},
            flags=dict(self.flags),first_timestamp_us=self.first,last_timestamp_us=self.last,
            positive_dt_lower_median_us=median,dt_min_us=min(self.dt,default=None),dt_max_us=max(self.dt,default=None),
            nonpositive_dt=sum(n for d,n in self.dt.items() if d<=0),
            intervals_above_1_5_observed_median=sum(n for d,n in self.dt.items() if median and d>1.5*median),
            sequence_missing_lower_bound=self.sequence_missing,sequence_duplicates=self.sequence_duplicates,
            sequence_backward_or_ambiguous=self.sequence_backward,sequence_wraps=self.sequence_wraps,
            valid_value_ranges=self.ranges,physical_calibration_verified=False,
            timing_rule='Descriptive observed median, not configured-rate acceptance; no gap interpolation')


def decode_and_check(row):
    # SELECT columns below have a fixed order; compare raw wire against stored SQL fields.
    s=decode_sample(bytes(row[11]))
    expected=(s['boot'],s['record'],s['sensor'],s['flags'],s['timestamp_us'],s['sequence'],s['status'],*s['raw_values'])
    if tuple(row[1:11]) != expected: raise ValueError('Raw wire and SQLite fields disagree')
    return s


def audit_interval(db,item,codes):
    sensors={}; errors=[]; error_count=0
    query='SELECT device,boot,record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,raw FROM samples WHERE device=? AND boot=? AND record BETWEEN ? AND ? ORDER BY record'
    for row in db.execute(query,(item['device'],item['boot'],item['first_record'],item['last_record'])):
        try: s=decode_and_check(row)
        except (ValueError,TypeError) as exc:
            error_count+=1
            if len(errors)<20: errors.append(dict(record=row[2],reason=str(exc)))
            continue
        if s['sensor'] not in sensors:
            sensors[s['sensor']]=SensorAudit(s['sensor'],codes.get(str(s['sensor']),{}))
        sensors[s['sensor']].add(s)
    return dict(session_id=item['session_id'],decode_or_storage_errors=error_count,error_examples=errors,
                sensors=[sensors[k].report() for k in sorted(sensors)],
                training_reference_eligible=False,health='unknown')
