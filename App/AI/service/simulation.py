"""Seeded feature-window stress simulator, not a validated motor digital twin.
All channels in each background window come from the same recorded row.
Perturbation amplitudes and time constants are declared assumptions.
"""
import copy
import math
import random

KINDS=('nominal','load_increase','speed_loss','motor_heating','ambient_heating','vibration','supply_drop')


def episode(background, kind, severity, seed, length=8):
    if kind not in KINDS or severity not in ('small','medium','large'):
        raise ValueError('Unknown scenario')
    rng=random.Random(seed)
    by={}
    for row in background:
        if row['state']=='steady': by.setdefault(row['pwm'],[]).append(row)
    pwm=rng.choice(sorted(by)); pool=by[pwm]
    amplitude={'small':.35,'medium':1.,'large':2.}[severity]
    rows=[]
    for i in range(length):
        row=copy.deepcopy(rng.choice(pool)); f=row['features']
        # Two baseline windows, then a sustained perturbation.
        active=i>=2
        ramp=(1-math.exp(-(i-1)/2)) if active else 0.
        a=amplitude*ramp
        if kind=='load_increase':
            f['current_mean']+=.05*a;f['rpm_mean']=max(0,f['rpm_mean']*(1-.15*a))
        elif kind=='speed_loss':f['rpm_mean']=max(0,f['rpm_mean']*(1-.35*a))
        elif kind=='motor_heating':f['temperature_above_ambient']+=12*a
        elif kind=='ambient_heating':
            f['ambient_temperature']+=10*a
            # Motor follows more slowly; temperature difference decreases initially.
            f['temperature_above_ambient']-=3*a*math.exp(-max(0,i-2)/3)
        elif kind=='vibration':
            for axis in 'xyz':f[f'vibration_{axis}_std']*=1+3*a
        elif kind=='supply_drop':
            f['voltage_mean']-=2*a
            f['rpm_mean']=max(0,f['rpm_mean']*(1-.12*a))
        row['limits'].update(current_abs_peak=max(row['limits']['current_abs_peak'],abs(f['current_mean'])),
            ntc_peak=max(row['limits']['ntc_peak'],f['ambient_temperature']+f['temperature_above_ambient']),
            voltage_min=min(row['limits']['voltage_min'],f['voltage_mean']))
        row.update(simulated=True,synthetic_kind=kind,synthetic_severity=severity,
                   start_us=i*5000000,end_us=(i+1)*5000000)
        rows.append(row)
    return rows
