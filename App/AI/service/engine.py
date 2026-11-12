"""Dependency-free conditional robust reference model; scores are NOT probabilities."""
import math
import statistics as st

SCHEMA='motor-profile-v2'
# Noise floors prevent near-constant training channels from producing infinite scores.
FLOORS={'vibration_x_std':.35,'vibration_y_std':.35,'vibration_z_std':.35,
        'current_mean':.004,'current_std':.003,'voltage_mean':.08,
        'rpm_mean':1.5,'rpm_std':1.0,'temperature_above_ambient':1.0,
        'ambient_temperature':1.0}
GROUP={'vibration_x_std':'ADXL345','vibration_y_std':'ADXL345','vibration_z_std':'ADXL345',
       'current_mean':'INA226','current_std':'INA226','voltage_mean':'INA226',
       'rpm_mean':'ENCODER','rpm_std':'ENCODER','temperature_above_ambient':'NTC',
       'ambient_temperature':'BME280'}
KEYS={1:('x_raw','y_raw','z_raw'),2:('current_a','voltage_v','power_w'),3:('temperature_c','adc_code','resistance_ohm'),4:('temperature_c','pressure_pa','humidity_percent'),5:('rpm','position_counts')}

def quantile(x,p):
    s=sorted(x);v=(len(s)-1)*p;i=int(v);j=min(i+1,len(s)-1)
    return s[i]+(s[j]-s[i])*(v-i)


def features(request,contract,partial=False,observed_vibration=False):
    for key in ('motor_id','mounting_label','load_label','device_uid'):
        if request.get(key)!=contract[key]:raise ValueError('Profile mismatch: '+key)
    if request.get('configuration')!=contract['configuration']:raise ValueError('Configuration mismatch')
    start=request['start_us'];end=request['end_us'];pwm=request['pwm_percent'];state=request['operating_state']
    if type(start) is not int or type(end) is not int or not 4.9e6<=end-start<=5.1e6:raise ValueError('Exactly 5 second windows required')
    if type(pwm) not in (int,float) or not math.isfinite(pwm) or not 0<=pwm<=100:raise ValueError('Invalid PWM')
    if state not in ('steady','stopped','transition'):raise ValueError('Invalid operating state')
    if state=='stopped' and pwm!=0 or state=='steady' and pwm==0:raise ValueError('PWM/state mismatch')
    samples=request['samples']
    if not isinstance(samples,list) or len(samples)>2048:raise ValueError('Invalid window samples')
    by={i:[] for i in range(1,6)};boots=set();issues={}
    for row in samples:
        i=row['sensor']
        if type(i) is not int or i not in by:raise ValueError('Unknown sensor')
        if type(row['timestamp_us']) is not int or not start<=row['timestamp_us']<end:raise ValueError('Sample outside window')
        if type(row['flags']) is not int or not 0<=row['flags']<=7:raise ValueError('Unknown sample flags')
        if type(row['sequence']) is not int or not 0<=row['sequence']<=0xffffffff or type(row['boot']) is not int or not 0<row['boot']<=0xffffffff:raise ValueError('Invalid sequence/boot')
        boots.add(row['boot'])
        try:
            if type(row['status']) is not int or row['status']!=0:raise ValueError('Sensor driver error')
            if row['flags'] & 4 and i not in contract['baseline_uncalibrated_sensors']:raise ValueError('Sensor range warning')
            if row['flags'] & 2:raise ValueError('Sample gap')
            for k in KEYS[i]:
                v=row['values'][k]
                if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('Nonfinite sensor value')
        except (ValueError,KeyError,TypeError) as exc:
            if not partial:raise
            issues[str(i)]=str(exc)
        by[i].append(row)
    if len(boots)!=1:raise ValueError('Mixed or missing device boot')
    rates=contract['rates_hz'];values={}
    for i,rows in by.items():
        if str(i) in issues:continue
        rows.sort(key=lambda r:r['timestamp_us']);rate=rates[str(i)]
        try:
            if not .85*rate*5<=len(rows)<=1.15*rate*5:raise ValueError('Sensor coverage insufficient: '+str(i))
            if rows[0]['timestamp_us']-start>2e6/rate or end-rows[-1]['timestamp_us']>2e6/rate:raise ValueError('Sensor edge coverage missing')
            for a,b in zip(rows,rows[1:]):
                if (b['sequence']-a['sequence'])&0xffffffff!=1 or not 0<b['timestamp_us']-a['timestamp_us']<=2e6/rate:raise ValueError('Sensor timing/sequence gap')
        except ValueError as exc:
            if not partial:raise
            issues[str(i)]=str(exc);continue
        values[i]={k:[r['values'][k] for r in rows] for k in KEYS[i]}
    observed=None
    if observed_vibration and '1' in issues:
        from .observed_vibration import extract
        observed=extract(samples,start,end)
    if not values and not observed:raise ValueError('No valid sensor channels')
    f={};limits={}
    if 1 in values:
        f.update({f'vibration_{a}_std':st.pstdev(values[1][a+'_raw']) for a in ('x','y','z')})
    if 2 in values:
        f.update(current_mean=st.fmean(values[2]['current_a']),current_std=st.pstdev(values[2]['current_a']),voltage_mean=st.fmean(values[2]['voltage_v']))
        limits.update(current_abs_peak=max(abs(x) for x in values[2]['current_a']),voltage_min=min(values[2]['voltage_v']),voltage_max=max(values[2]['voltage_v']))
    if 5 in values:f.update(rpm_mean=st.fmean(values[5]['rpm']),rpm_std=st.pstdev(values[5]['rpm']))
    if 4 in values:f['ambient_temperature']=st.fmean(values[4]['temperature_c'])
    if 3 in values:
        limits['ntc_peak']=max(values[3]['temperature_c'])
        if partial:f['motor_temperature']=st.fmean(values[3]['temperature_c'])
    if 3 in values and 4 in values:f['temperature_above_ambient']=st.fmean(values[3]['temperature_c'])-st.fmean(values[4]['temperature_c'])
    context=request.get('transition_context','unknown') if state=='transition' else None
    if context not in (None,'unknown','startup','stop','acceleration','deceleration','mixed'):raise ValueError('Invalid transition context')
    result=dict(pwm=pwm,state=state,transition_context=context,features=f,limits=limits)
    if observed:result['observed_vibration']=observed
    if partial:result['sensor_quality']={'complete':not issues,'valid_sensors':sorted(values),'unavailable_sensors':issues}
    return result


def residuals(model,row):
    floors=FLOORS
    groups_by_sensor=GROUP
    if model.get('relationship_features'):
        from .relationships import enrich, FLOORS as extra_floors, GROUP as extra_groups
        row=enrich(row)
        floors={**FLOORS,**extra_floors}
        groups_by_sensor={**GROUP,**extra_groups}
    context=row.get('transition_context')
    if row['state']=='transition' and context in (None,'unknown','mixed'):return None
    if model.get('conditioning')=='pwm-interpolated-v1' and row['state'] in ('steady','stopped'):
        groups={}
        for reference in model['reference']:
            if reference['state']==row['state']:groups.setdefault(reference['pwm'],[]).append(reference)
        groups={p:rows for p,rows in groups.items() if len(rows)>=8}
        pwm=row['pwm']
        if pwm in groups:left=right=pwm
        elif row['state']=='stopped':return None
        else:
            lower=[p for p in groups if p<pwm];upper=[p for p in groups if p>pwm]
            if not lower or not upper:return None
            left=max(lower);right=min(upper)
            if right-left>20:return None
        weight=0 if left==right else (pwm-left)/(right-left)
        result={}
        for key,floor in floors.items():
            if key not in row['features']:continue
            a=[r['features'][key] for r in groups[left]];b=[r['features'][key] for r in groups[right]]
            ca=st.median(a);cb=st.median(b)
            center=ca+(cb-ca)*weight
            scale=max(floor,1.4826*st.median(abs(v-ca) for v in a),1.4826*st.median(abs(v-cb) for v in b))
            result[key]=dict(value=row['features'][key],expected=center,scale=scale,z=abs(row['features'][key]-center)/scale,sensor=groups_by_sensor[key])
            if model.get('thermal_envelope_policy')=='observed-upper-v1' and key in ('motor_temperature','temperature_above_ambient'):
                result[key]['observed_upper']=max(a)+(max(b)-max(a))*weight
        return result
    candidates=[r for r in model['reference'] if r['state']==row['state'] and abs(r['pwm']-row['pwm'])<=12 and (row['state']!='transition' or r.get('transition_context')==context)]
    if len(candidates)<8:return None
    candidates=sorted(candidates,key=lambda r:abs(r['pwm']-row['pwm']))[:25]
    result={}
    for key,floor in floors.items():
        if key not in row['features']:continue
        v=[r['features'][key] for r in candidates];center=st.median(v)
        scale=max(floor,1.4826*st.median(abs(x-center) for x in v))
        result[key]=dict(value=row['features'][key],expected=center,scale=scale,z=abs(row['features'][key]-center)/scale,sensor=groups_by_sensor[key])
    return result


def fit(reference,calibration,contract,conditioning=None):
    if len(reference)<40 or len(calibration)<20:raise ValueError('Insufficient reference/calibration windows')
    model=dict(schema=SCHEMA,profile_id='motor-1-v1',contract=contract,reference=reference,
        calibration_scale=1.0,reference_health_verified=False,deployment_approved=False,score_is_probability=False)
    if conditioning is not None:model['conditioning']=conditioning
    values=[]
    for row in calibration:
        r=residuals(model,row)
        if r:values.append(max(v['z'] for v in r.values()))
    if len(values)<20:raise ValueError('Insufficient supported calibration windows')
    model['calibration_scale']=max(3.,quantile(values,.95))
    model['calibration_windows']=len(values)
    return model


def evaluate_features(model,row,threshold=None):
    if threshold is None:threshold=model.get('decision_threshold',50)
    if type(threshold) not in (int,float) or not math.isfinite(threshold) or not 0<=threshold<=100:raise ValueError('Threshold must be 0..100')
    limits=row['limits'];hard=[];bounds=model['contract']['limits']
    if limits.get('current_abs_peak',0)>=bounds['current_a']:hard.append('Measured current exceeds profile limit')
    if limits.get('ntc_peak',float('-inf'))>=bounds['ntc_c']:hard.append('NTC exceeds profile temperature limit')
    if limits.get('voltage_min',bounds['voltage_min'])<bounds['voltage_min'] or limits.get('voltage_max',bounds['voltage_max'])>bounds['voltage_max']:hard.append('Supply outside acquisition range 1..36 V')
    r=residuals(model,row)
    base=dict(profile_id=model['profile_id'],score_is_probability=False,reference_health_verified=False,deployment_approved=False,operating_state=row['state'],transition_context=row.get('transition_context'),pwm_percent=row['pwm'],threshold=threshold)
    if 'sensor_quality' in row:base['sensor_quality']=row['sensor_quality']
    if not r:return dict(base,status='limit_exceeded' if hard else 'outside_reference_coverage',anomaly_score=None,review_required=True,limit_violations=hard,explanation='Insufficient comparable reference windows; no health decision')
    for key,item in r.items():
        # Amplitude reduction is not evidence of excessive vibration. Loss of
        # acquisition remains a quality failure; speed/current detect stalls.
        if model.get('vibration_direction')=='high_only' and key.startswith('vibration_'):
            item['z']=max(0.,item['value']-item['expected'])/item['scale']
        if model.get('thermal_direction')=='high_only' and key in ('temperature_above_ambient','motor_temperature','ambient_temperature'):
            item['z']=max(0.,item['value']-item['expected'])/item['scale']
        if 'observed_upper' in item:
            # A bimodal cold/warm baseline can inflate MAD beyond its entire
            # normal upper range. Also test excess above the observed maximum,
            # with a 1 C noise floor and the existing persistence/score policy.
            excess=max(0.,item['value']-item['observed_upper'])
            if excess>item['z']:
                item.update(reference_center=item['expected'],expected=item['observed_upper'],
                            scale=1.,z=excess,method='observed_thermal_upper_envelope')
        item['z']/=model.get('feature_scale_factors',{}).get(key,1.0)
    by={}
    for item in r.values():by[item['sensor']]=max(by.get(item['sensor'],0),item['z'])
    def score(z):return round(100*z/(z+model['calibration_scale']),2)
    sensors={k:score(v) for k,v in by.items()};value=max(sensors.values())
    # Keep the evidence for every evaluated feature. UI truncation must never
    # erase another sensor's explanation from the durable event.
    reasons=sorted(r.items(),key=lambda x:x[1]['z'],reverse=True)
    corroboration=sum(x>=threshold for x in sensors.values())
    result=dict(base,status='limit_exceeded' if hard else 'review' if value>=threshold else 'within_observed_reference',anomaly_score=value,
        review_required=bool(hard or value>=threshold),sensor_scores=sensors,limit_violations=hard,
        second_stage=dict(kind='deterministic_evidence_check',corroborating_sensors=corroboration,assessment='multiple_sensors' if corroboration>=2 else 'isolated_sensor' if corroboration else 'no_threshold_crossing',vetoes_primary_alert=False),
        explanations=[dict(feature=k,**v) for k,v in reasons],interpretation='Deviation from observed reference, not failure probability or proof of health')

    if model.get('temporal_policy'):
        result['temporal_policy']=model['temporal_policy']
        result['temporal_features']={k:row['features'][k] for k in model['temporal_policy']['scales'] if k in row['features']}
    if model.get('relationship_features'):
        from .relationships import explain
        result['explanations']=explain(result)
    return result


def evaluate(model,request):
    try:row=features(request,model['contract'],partial=model.get('sensor_quality_policy')=='independent-v1',observed_vibration=model.get('observed_vibration_policy')=='positive-only-v1')
    except (ValueError,KeyError,TypeError,OverflowError) as e:
        return dict(status='invalid_data',anomaly_score=None,review_required=True,reason=str(e),score_is_probability=False,deployment_approved=False)
    result=evaluate_features(model,row,request.get('threshold',model.get('decision_threshold',50)))
    if model.get('observed_vibration_policy')=='positive-only-v1':
        from .observed_vibration import merge
        result=merge(model,row,result)
    return result
