"""Offline release evidence: immutable candidate, raw replay and frozen simulation.
Never opens UART or rewrites production telemetry. Not real-fault certification.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import copy,json,sqlite3,hashlib
from collections import Counter
from App.AI.service.build import ROOT,read_session,dump
from App.AI.service.engine import evaluate,evaluate_features
from App.AI.service.decision import AlarmDecision
from App.PC.api_v1 import decode_sample
from tools.train_temporal_candidate import prepare,summary


def main():
    output=ROOT/'App/AI/work/motor-1-v7-independent'
    output.mkdir(exist_ok=False)
    parent=ROOT/'App/AI/work/motor-1-v6-robust-temporal/model.json'
    model=json.loads(parent.read_text())
    model.update(profile_id='motor-1-v7-independent',sensor_quality_policy='independent-v1',thermal_direction='high_only')
    model['temporal_policy']['independent_channels']=True
    dump(output/'model.json',model)
    contract,rows,rejected,requests=read_session('motor-reference-20261028T193305-982308Z')
    assert contract==model['contract']
    decision=AlarmDecision();nominal=[]
    for request in requests:
        r=decision.apply(dict(evaluate(model,request),start_us=request['start_us'],end_us=request['end_us']))
        nominal.append(dict(start_us=request['start_us'],pwm=request['pwm_percent'],state=r['alarm_state'],score=r['anomaly_score']))
    dump(output/'recorded-replay.json',nominal)
    print('recorded replay',dict(Counter(r['state'] for r in nominal)),flush=True)
    # Frozen existing parameters, new seed; no tuning against this evaluation.
    cases=prepare(model,rows,202610301,100)
    synthetic,details=summary(cases,model['temporal_policy'],True)
    dump(output/'synthetic.json',synthetic)
    dump(output/'synthetic-pairs.json',details)
    print('synthetic',len(cases),'paired episodes',flush=True)
    # Replay actual last 120 committed windows, using their original command context.
    directory=ROOT/'Backend/.local/motor-1-edge'
    live=[]
    with sqlite3.connect('file:'+str(directory/'edge.sqlite')+'?mode=ro',uri=True) as edge, sqlite3.connect('file:'+str(directory/'raw.sqlite')+'?mode=ro',uri=True) as raw:
        windows=edge.execute('select w.document,s.device,s.boot from windows w join streams s on w.stream=s.epoch order by w.rowid desc limit 120').fetchall()
        for document,device,boot in reversed(windows):
            w=json.loads(document);pwm=w['metrics'].get('motor.pwm_percent');state=w['quality'].get('operating_state')
            if pwm is None or state is None:continue
            samples=[decode_sample(r[0]) for r in raw.execute('select raw from samples where device=? and boot=? and timestamp_us>=? and timestamp_us<? order by timestamp_us,record',(device,boot,w['start_us'],w['end_us']))]
            request={k:contract[k] for k in ('motor_id','mounting_label','load_label','device_uid','configuration')}
            request.update(start_us=w['start_us'],end_us=w['end_us'],pwm_percent=pwm,operating_state=state,samples=samples)
            result=evaluate(model,request)
            live.append(dict(observed_at=w['observed_at'],previous_status=w.get('local_assessment',{}).get('status'),previous_reason=w.get('local_assessment',{}).get('reason'),**result))
    dump(output/'recent-raw-replay.json',live)
    total=sum(g['episodes'] for g in synthetic.values())
    report=dict(profile_id=model['profile_id'],parent_sha256=hashlib.sha256(parent.read_bytes()).hexdigest(),
        model_sha256=hashlib.sha256((output/'model.json').read_bytes()).hexdigest(),
        recorded_states=dict(Counter(r['state'] for r in nominal)),recorded_windows=len(nominal),recorded_rejected=len(rejected),
        synthetic_pairs=total,synthetic_matched_success_percent=100*sum(g['matched_detected_without_control_alarm'] for g in synthetic.values())/total,
        synthetic_control_acceptance_percent=100*sum(g['control_clear'] for g in synthetic.values())/total,
        synthetic_worst_category_percent=min(g['matched_detection_percent'] for g in synthetic.values()),
        recent_raw_windows=len(live),recent_raw_states=dict(Counter(r['status'] for r in live)),
        recent_raw_partial=sum(r.get('sensor_quality',{}).get('complete') is False for r in live),
        recent_raw_limits=sum(bool(r.get('limit_violations')) for r in live),
        real_fault_accuracy=None,deployment_approved=False,
        limitations=['Repeated finite recorded backgrounds; synthetic shifts are not labelled physical faults.',
          'Recorded nominal validation was used in earlier model experiments; not a pristine independent final test.',
          'No healthy baseline for PWM 1..39; no extrapolated health claim.',
          'Partial data cannot certify absent channels or close an unresolved episode.',
          'NTC/encoder calibration remains unverified. Motor/load/mount changes require revalidation.'])
    dump(output/'report.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
