"""Causal dual-EWMA change evidence. Parameters are frozen offline.
Complements absolute reference checks; does not infer health or train on live data.
"""
import math
import statistics

SENSORS={'current_mean':'INA226','rpm_mean':'ENCODER','voltage_mean':'INA226',
         'temperature_above_ambient':'NTC','ambient_temperature':'BME280',
         'vibration_x_std':'ADXL345','vibration_y_std':'ADXL345','vibration_z_std':'ADXL345'}
UP_ONLY={'temperature_above_ambient','ambient_temperature','vibration_x_std','vibration_y_std','vibration_z_std'}
FLOORS={'current_mean':.001,'rpm_mean':.5,'voltage_mean':.02,
        'temperature_above_ambient':.2,'ambient_temperature':.15,
        'vibration_x_std':.15,'vibration_y_std':.15,'vibration_z_std':.2}


def update(policy, features, previous):
    state={'count':previous.get('count',0)+1,'fast':{},'slow':{},'recent':{},'channel_counts':{}}
    evidence=[]
    for key,sensor in SENSORS.items():
        value=features.get(key)
        if type(value) not in (int,float) or not math.isfinite(value):
            if policy.get('independent_channels'):continue
            return {},[]
        count=previous.get('channel_counts',{}).get(key,0)+1
        state['channel_counts'][key]=count
        recent=(previous.get('recent',{}).get(key,[])+[value])[-policy.get('median_windows',1):]
        state['recent'][key]=recent
        filtered=statistics.median(recent)
        slow=previous.get('slow',{}).get(key,filtered)
        fast=previous.get('fast',{}).get(key,filtered)
        fast+=policy['fast_alpha']*(filtered-fast)
        # Compare to the previous slow estimate: never look ahead.
        delta=fast-slow
        scale=policy['scales'][key]
        z=(max(0.,delta) if key in UP_ONLY else abs(delta))/scale
        state['fast'][key]=fast
        state['slow'][key]=slow+policy['slow_alpha']*(filtered-slow)
        if (count if policy.get('independent_channels') else state['count'])>=policy['warmup_windows']:
            score=round(100*z/(z+policy['change_scale']),2)
            evidence.append(dict(feature=key,value=value,expected=slow,scale=scale,z=z,
                sensor=sensor,score=score,smoothed_value=fast,signed_change=delta,method='dual_ewma_change',
                description_tr='Aynı PWM altında yakın geçmişe göre kalıcı değişim izleniyor.'))
    return state,evidence
