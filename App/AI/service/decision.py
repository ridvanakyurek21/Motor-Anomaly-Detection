"""Frozen temporal alarm policy. Candidate scores retained; no online fitting."""
import copy

class AlarmDecision:
    """3 consecutive comparable windows on the same sensor; extreme >=90 immediate.

    This confirms persistent deviation only, not a diagnosed physical fault.
    Invalid/out-of-coverage data never becomes a healthy decision.
    """
    def __init__(self):
        self.counts={};self.context=None;self.last_end=None;self.temporal={}
    def apply(self,result):
        r=copy.deepcopy(result);candidate=r.get('review_required',True)
        r['candidate_review_required']=candidate
        start=r.get('start_us');end=r.get('end_us')
        context=(r.get('operating_state'),r.get('transition_context'),r.get('pwm_percent'))
        if self.context!=context or (start is not None and self.last_end is not None and start!=self.last_end):self.counts={};self.temporal={}
        self.context=context;self.last_end=end
        if r.get('anomaly_score') is None:
            self.counts={};self.temporal={};r['alarm_state']='limit' if r.get('limit_violations') else 'unavailable'
            r['alarm_sensors']=[];return r
        reference_scores=dict(r.get('sensor_scores',{}))
        if r.get('temporal_policy') and r.get('operating_state') in ('steady','stopped'):
            from .temporal_change import update
            self.temporal,evidence=update(r['temporal_policy'],r.get('temporal_features',{}),self.temporal)
            r['reference_anomaly_score']=r['anomaly_score']
            r['temporal_evidence']=evidence
            for item in evidence:
                sensor=item['sensor']
                r.setdefault('sensor_scores',{})[sensor]=max(r.get('sensor_scores',{}).get(sensor,0),item['score'])
            r['anomaly_score']=max(r.get('sensor_scores',{}).values(),default=r['anomaly_score'])
            candidate=bool(r.get('limit_violations')) or r['anomaly_score']>=r.get('threshold',50)
            r['candidate_review_required']=candidate
            r['second_stage']={**r.get('second_stage',{}),'temporal_change_enabled':True,
                'corroborating_sensors':sum(v>=r.get('threshold',50) for v in r['sensor_scores'].values())}
            count=r['second_stage']['corroborating_sensors']
            r['second_stage']['assessment']='multiple_sensors' if count>=2 else 'isolated_sensor' if count else 'no_threshold_crossing'
            relevant=[e for e in evidence if e['score']>=r.get('threshold',50)]
            if relevant:r['explanations']=sorted(relevant,key=lambda e:e['score'],reverse=True)+r.get('explanations',[])
        else:self.temporal={}
        scores=r.get('sensor_scores',{});threshold=r.get('threshold',50)
        self.counts={sensor:self.counts.get(sensor,0)+1 if score>=threshold else 0 for sensor,score in scores.items()}
        active=[sensor for sensor,score in scores.items() if self.counts[sensor]>=3 or (reference_scores.get(sensor,0) if r.get('temporal_policy',{}).get('require_change_persistence') else score)>=90]
        hard=bool(r.get('limit_violations'))
        r['alarm_sensors']=active;r['consecutive_windows']=dict(self.counts)
        r['alarm_state']='limit' if hard else 'alarm' if active else 'pending' if candidate else 'clear'
        r['review_required']=hard or bool(active)
        r['decision_policy']='same_sensor_3_consecutive_windows_or_score90_or_profile_limit'
        if r.get('temporal_policy',{}).get('require_change_persistence'):
            r['decision_policy']='same_sensor_3_windows_or_absolute_reference_score90_or_profile_limit'
        return r
