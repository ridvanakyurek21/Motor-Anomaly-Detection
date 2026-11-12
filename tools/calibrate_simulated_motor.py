"""Calibrate alarm threshold using recorded calibration + explicit synthetic development.
Separate generator seeds/background session for simulated evaluation. No live activation.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import copy
import json
from collections import defaultdict
from App.AI.service.build import ROOT,read_session,dump,metrics
from App.AI.service.engine import evaluate_features
from App.AI.service.decision import AlarmDecision
from App.AI.service.simulation import KINDS,episode


def predictions(model,rows):
    return [dict(evaluate_features(model,r),start_us=r['start_us'],end_us=r['end_us']) for r in rows]


def event_result(raw,threshold):
    decision=AlarmDecision();alarm=[]
    for r in raw:
        r=copy.deepcopy(r);r['threshold']=threshold
        r['review_required']=bool(r.get('limit_violations')) or (r['anomaly_score'] is not None and r['anomaly_score']>=threshold)
        result=decision.apply(r)
        alarm.append(result['alarm_state'] in ('alarm','limit'))
    return {'alarm':any(alarm[2:]),'baseline_alarm':any(alarm[:2]),
            'latency_s':next(((i-2+1)*5 for i in range(2,len(alarm)) if alarm[i]),None)}


def generate(model,background,seed,repeats):
    cases=[]
    for kind in KINDS:
        for severity in ('small','medium','large'):
            if kind=='nominal' and severity!='medium':continue
            for n in range(repeats):
                rows=episode(background,kind,severity,seed+n+1000*KINDS.index(kind)+100*('small','medium','large').index(severity))
                cases.append({'kind':kind,'severity':severity,'raw':predictions(model,rows)})
    return cases


def summarize(cases,threshold):
    groups=defaultdict(list)
    for c in cases:groups[c['kind']+':'+c['severity']].append(event_result(c['raw'],threshold))
    return {key:{'episodes':len(rows),'alarm_episodes':sum(r['alarm'] for r in rows),
        'alarm_percent':100*sum(r['alarm'] for r in rows)/len(rows),
        'latencies_s':[r['latency_s'] for r in rows if r['latency_s'] is not None]} for key,rows in groups.items()}


def main():
    output=ROOT/'App/AI/work/motor-1-v4-simulation-calibrated'
    if output.exists():raise ValueError('Immutable version already exists')
    model=json.loads((ROOT/'App/AI/work/motor-1-v3-relationships/model.json').read_text())
    contract,cal,_,_=read_session('motor-reference-20261028T191728-798436Z')
    other,test,_,_=read_session('motor-reference-20261028T193305-982308Z')
    if contract!=other or contract!=model['contract']:raise ValueError('Contract mismatch')
    development=generate(model,cal,1729,4)
    # Equal scenario weight; small changes not labelled guaranteed faults.
    candidates=[]
    cal_raw=[evaluate_features(model,r) for r in cal]
    for threshold in (40,45,50,55,60):
        s=summarize(development,threshold)
        recall=sum(v['alarm_percent'] for k,v in s.items() if not k.startswith('nominal') and not k.endswith('small'))/12
        fp=s['nominal:medium']['alarm_percent']
        nominal=sum(r['anomaly_score'] is not None and r['anomaly_score']>=threshold for r in cal_raw)/len(cal_raw)*100
        candidates.append({'threshold':threshold,'synthetic_medium_large_recall':recall,'synthetic_nominal_alarm':fp,
                           'recorded_calibration_review_percent':nominal,'objective':recall-2*fp-nominal})
    best=max(candidates,key=lambda c:(c['objective'],c['threshold']))
    model['decision_threshold']=best['threshold'];model['profile_id']='motor-1-v4-simulation-calibrated'
    model['synthetic_calibration']={'generator':'feature-stress-v1','seed':1729,'selected_threshold':best['threshold'],
                                  'physical_fault_validation':False}
    evaluation=generate(model,test,918273,10)
    report={'candidate_thresholds':candidates,'selected_threshold':best['threshold'],
        'synthetic_development_episodes':len(development),'synthetic_evaluation_episodes':len(evaluation),
        'synthetic_results':summarize(evaluation,best['threshold']),
        'recorded_validation':metrics([evaluate_features(model,r) for r in test]),
        'recorded_validation_previously_used':True,'source_hashes_verified':True,
        'real_fault_accuracy':None,'active_model_changed':False,'deployment_approved':False,
        'assumptions':{'window_s':5,'perturbation_onset_s':10,'episode_s':40,'medium_delta_current_a':.05,
                       'medium_rpm_loss_fraction':.35,'medium_motor_heating_c':12,'medium_ambient_heating_c':10,
                       'medium_vibration_multiplier_limit':4,'medium_voltage_drop_v':2},
        'warning':'Synthetic feature scenarios are not physically validated trajectories or independent real fault labels.'}
    output.mkdir(parents=True);dump(output/'model.json',model);dump(output/'report.json',report)
    dump(output/'synthetic-evaluation.json',evaluation)
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
