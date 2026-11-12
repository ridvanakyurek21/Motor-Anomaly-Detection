"""Frozen, labelled feature-level stress audit. No fitting, UART, DB or API calls.
Synthetic expectations describe interventions, never diagnosed physical faults.
"""
import argparse,copy,csv,gzip,hashlib,json,random,statistics,time
from collections import Counter,defaultdict
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from App.AI.service.engine import evaluate_features
from App.AI.service.decision import AlarmDecision
ROOT=Path(__file__).resolve().parents[1]
SEED=2026110250000
SENSORS=('ADXL345','INA226','NTC','BME280','ENCODER')
FAMILIES=('normal','normal_noise','reduction','mild','moderate','strong','transient','paired','missing','unsupported_pwm')
RANGES={
 'ADXL345':((.5,2),(3,8),(10,40)),
 'INA226':((.004,.012),(.025,.08),(.1,.35)),
 'NTC':((2,5),(7,15),(18,40)),
 'BME280':((2,5),(7,15),(18,30)),
 'ENCODER':((1,4),(6,15),(20,50))}

def centers(model):
 result={}
 for pwm in (0,40,50,60,70,80,90,100):
  refs=[r for r in model['reference'] if r['pwm']==pwm and r['state']==('stopped' if pwm==0 else 'steady')]
  row=copy.deepcopy(refs[0]);row['features']={k:statistics.median(r['features'][k] for r in refs) for k in row['features']}
  result[pwm]=row
 return result

def coherent_limits(row):
 f=row['features'];old=row['limits']
 if 'ambient_temperature' in f and 'temperature_above_ambient' in f:
  f['motor_temperature']=f['ambient_temperature']+f['temperature_above_ambient']
 if 'motor_temperature' in f:old['ntc_peak']=f['motor_temperature']
 if 'current_mean' in f:old['current_abs_peak']=abs(f['current_mean'])+2*f.get('current_std',0)
 if 'voltage_mean' in f:old.update(voltage_min=f['voltage_mean'],voltage_max=f['voltage_mean'])

def add_shift(row,sensor,amount,rng):
 f=row['features'];axis=rng.choice('xyz')
 key={'ADXL345':'vibration_'+axis+'_std','INA226':'current_mean','NTC':'temperature_above_ambient',
      'BME280':'ambient_temperature','ENCODER':'rpm_mean'}[sensor]
 # Negative encoder shifts at running speeds also exercise under-speed.
 if sensor=='ENCODER' and row['pwm'] and rng.random()<.5:amount=-min(amount,f[key])
 f[key]+=amount
 if sensor=='BME280' and rng.random()<.5:
  # Local ambient-probe heating: motor temperature stays fixed.
  f['temperature_above_ambient']-=amount
 return {'sensor':sensor,'feature':key,'delta':amount}

def make_cases(model):
 base=centers(model);pwms=list(base)
 for si,sensor in enumerate(SENSORS):
  for fi,family in enumerate(FAMILIES):
   for i in range(1000):
    rng=random.Random(SEED+si*100000+fi*1000+i)
    pwm=pwms[i%len(pwms)];row=copy.deepcopy(base[pwm]);f=row['features']
    # Small measurement variations in all channels, independent of model scales.
    for k,noise in [('current_mean',.0001),('voltage_mean',.003),('rpm_mean',.08),('ambient_temperature',.03),('temperature_above_ambient',.03)]:
     if k=='rpm_mean' and pwm==0:continue
     f[k]+=rng.uniform(-noise,noise)
    coherent_limits(row);control=copy.deepcopy(row);shifts=[]
    expected=False;severity='normal';confidence='constructed_control';duration=3
    if family=='normal_noise':
     key={'ADXL345':'vibration_z_std','INA226':'current_mean','NTC':'temperature_above_ambient','BME280':'ambient_temperature','ENCODER':'rpm_mean'}[sensor]
     noise={'ADXL345':.03,'INA226':.0004,'NTC':.15,'BME280':.15,'ENCODER':.3}[sensor]
     if not(sensor=='ENCODER' and pwm==0):f[key]+=rng.uniform(-noise,noise)
    elif family=='reduction':
     if sensor=='ADXL345':
      for a in 'xyz':f['vibration_'+a+'_std']*=rng.uniform(.1,.8)
     elif sensor=='INA226':f['current_std']*=rng.uniform(.1,.8)
     elif sensor=='NTC':f['temperature_above_ambient']=rng.uniform(0,.3)
     elif sensor=='BME280':f['ambient_temperature']=rng.uniform(18,21)
     else:f['rpm_std']*=rng.uniform(.1,.8)
    elif family in ('mild','moderate','strong','transient','paired'):
     level={'mild':0,'moderate':1,'strong':2,'transient':0,'paired':1}[family]
     amount=rng.uniform(*RANGES[sensor][level]);shifts.append(add_shift(row,sensor,amount,rng))
     expected=True;severity=('mild','moderate','strong')[level]
     confidence='injected_shift_boundary_uncertain' if level==0 else 'injected_shift'
     if family=='transient':duration=1;severity='transient'
     if family=='paired':
      other=SENSORS[(si+1+i%4)%5]
      shifts.append(add_shift(row,other,rng.uniform(*RANGES[other][1]),rng))
    coherent_limits(row)
    if family=='missing':
     remove={'ADXL345':['vibration_x_std','vibration_y_std','vibration_z_std'],
             'INA226':['current_mean','current_std','voltage_mean','current_per_rpm'],
             'NTC':['temperature_above_ambient','motor_temperature'],
             'BME280':['ambient_temperature','temperature_above_ambient'],
             'ENCODER':['rpm_mean','rpm_std','current_per_rpm']}[sensor]
     for k in remove:f.pop(k,None)
     if sensor=='NTC':row['limits'].pop('ntc_peak',None)
     if sensor=='INA226':
      for k in ('current_abs_peak','voltage_min','voltage_max'):row['limits'].pop(k,None)
     row['sensor_quality']={'complete':False,'valid_sensors':[j+1 for j in range(5) if j!=si],
                            'unavailable_sensors':{str(si+1):'Synthetic missing channel'}}
     expected=None;severity='unassessable';confidence='quality_case'
    elif family=='unsupported_pwm':
     row['pwm']=1+i%39;row['state']='steady'
     expected=None;severity='unassessable';confidence='outside_recorded_support'
    yield {'id':f'{sensor}-{family}-{i:04d}','sensor':sensor,'family':family,'expected_anomaly':expected,
           'expected_severity':severity,'label_basis':confidence,'shift_windows':duration,
           'expected_persistent_alarm':expected if family not in ('mild','transient') else None,
           'shifts':shifts,'control':control,'intervention':row}

def jsonline(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n'

def assess(model,case):
 decision=AlarmDecision();control=evaluate_features(model,case['control']);shift=evaluate_features(model,case['intervention'])
 sequence=[control]*4+[shift]*case['shift_windows']+[control]*2
 scored=[];states=[];target=[];first=None;results=[]
 for n,item in enumerate(sequence):
  r=decision.apply(dict(item,start_us=n*5000000,end_us=(n+1)*5000000))
  states.append(r['alarm_state']);scored.append(r.get('anomaly_score'));target.append(r.get('sensor_scores',{}).get(case['sensor']))
  if n>=4 and n<4+case['shift_windows']:
   results.append(r)
   if first is None and (case['sensor'] in r.get('alarm_sensors',[]) or r.get('limit_violations')):first=(n-3)*5
 peak=max(results,key=lambda x:x.get('anomaly_score') or -1)
 target_values=[x.get('sensor_scores',{}).get(case['sensor']) for x in results]
 target_score=max((v for v in target_values if v is not None),default=None)
 target_alarm=any(case['sensor'] in x.get('alarm_sensors',[]) for x in results)
 any_alarm=any(x.get('review_required',False) and x.get('alarm_state') in ('alarm','limit') for x in results)
 if case['expected_anomaly'] is None:outcome='correct_abstention' if target_score is None else 'unexpected_target_score'
 elif case['expected_anomaly'] is False:outcome='false_alarm' if any_alarm else 'correct_control'
 else:outcome='target_detected' if target_alarm else 'unconfirmed_or_missed'
 return {'id':case['id'],'sensor':case['sensor'],'family':case['family'],'expected_anomaly':case['expected_anomaly'],
         'expected_severity':case['expected_severity'],'label_basis':case['label_basis'],
         'pwm':case['intervention']['pwm'],'outcome':outcome,'target_peak_score':target_score,
         'overall_peak_score':peak.get('anomaly_score'),'target_confirmed':target_alarm,'any_alarm':any_alarm,
         'first_alarm_seconds':first,'alarm_sensors':sorted({s for x in results for s in x.get('alarm_sensors',[])}),
         'limit_violations':sorted({s for x in results for s in x.get('limit_violations',[])}),
         'peak_sensor_scores':peak.get('sensor_scores',{}),'peak_evidence':peak.get('explanations',[]),
         'score_trajectory':scored,'target_score_trajectory':target,'state_trajectory':states}

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(exist_ok=False)
 model_path=ROOT/'App/AI/work/motor-1-v10-thermal-envelope/model.json';model=json.loads(model_path.read_text())
 manifest={'seed':SEED,'scenario_count':50000,'model_sha256':hashlib.sha256(model_path.read_bytes()).hexdigest(),
           'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'model_profile':model['profile_id'],
           'source_reference':'motor-1-v10 recorded reference centers','family_counts':{x:5000 for x in FAMILIES},
           'labels':'synthetic intervention expectations, not physical fault diagnoses',
           'severity':'ordinal injected magnitude, NOT calibrated damage risk or model score grade',
           'tuning_performed':False,'real_fault_accuracy':None,'input_level':'feature-level; no raw UART, no waveform FFT'}
 (a.output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
 # Freeze every input/label before obtaining any model output.
 with gzip.open(a.output/'inputs.jsonl.gz','wt',encoding='utf-8') as f:
  for case in make_cases(model):f.write(jsonline(case))
 input_hash=hashlib.sha256((a.output/'inputs.jsonl.gz').read_bytes()).hexdigest()
 start=time.monotonic();groups=defaultdict(Counter);scores=defaultdict(list);count=0
 fields=['id','sensor','family','expected_anomaly','expected_severity','label_basis','pwm','outcome','target_peak_score','overall_peak_score','target_confirmed','any_alarm','first_alarm_seconds','alarm_sensors','limit_violations']
 with gzip.open(a.output/'inputs.jsonl.gz','rt',encoding='utf-8') as source,gzip.open(a.output/'outputs.jsonl.gz','wt',encoding='utf-8') as details,(a.output/'results.csv').open('w',encoding='utf-8-sig',newline='') as flat:
  writer=csv.DictWriter(flat,fieldnames=fields);writer.writeheader()
  for line in source:
   case=json.loads(line);r=assess(model,case);details.write(jsonline(r))
   writer.writerow({k:json.dumps(r[k],ensure_ascii=False) if isinstance(r[k],list) else r[k] for k in fields})
   for key in ('all',r['sensor'],r['family'],r['sensor']+'/'+r['family']):groups[key][r['outcome']]+=1
   if r['target_peak_score'] is not None:scores[r['sensor']+'/'+r['family']].append(r['target_peak_score'])
   count+=1
   if count%5000==0:print(f'{count}/50000 | {time.monotonic()-start:.1f}s',flush=True)
 assert count==50000
 assert input_hash==hashlib.sha256((a.output/'inputs.jsonl.gz').read_bytes()).hexdigest()
 report={**manifest,'completed':count,'elapsed_seconds':round(time.monotonic()-start,2),'frozen_input_sha256':input_hash,
         'outcomes':dict(groups),'score_ranges':{k:{'min':min(v),'median':statistics.median(v),'max':max(v)} for k,v in scores.items()}}
 (a.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(report['outcomes']['all']),flush=True)
if __name__=='__main__':main()
