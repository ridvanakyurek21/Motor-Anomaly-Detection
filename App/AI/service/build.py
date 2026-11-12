"""Build and evaluate a fixed profile protocol from immutable raw local sessions."""
import bisect
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from App.PC.api_v1 import decode_sample
from App.AI.service import engine as e
from .context import transition_context
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'App/AI/work/motor-1-v1'
SESSIONS=['motor-reference-20261024T104254-410288Z','motor-reference-20261024T110924-032384Z']

def dump(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n')

def read_session(name):
    directory=ROOT/'App/Data/motor-reference'/name
    meta=json.loads((directory/'session.json').read_text())
    if meta['status']!='completed_candidate':raise ValueError('Incomplete session')
    for n,h in json.loads((directory/'SHA256.json').read_text()).items():
        if hashlib.sha256((directory/n).read_bytes()).hexdigest()!=h:raise ValueError('Source hash mismatch: '+n)
    events=[json.loads(line) for line in (directory/'events.jsonl').read_text().splitlines()]
    unsupported={x['pwm'] for x in events if x['kind']=='capability_unsupported'}
    phases=[x for x in events if x['kind']=='phase_prepare'];times=[x['device_ms']*1000 for x in phases]
    commands=[x for x in events if x['kind'] in ('duty','stop','final_stop')];ct=[x['device_ms']*1000 for x in commands]
    cfg=meta['configuration_before']['configuration']
    contract=dict(motor_id=meta['motor_id'],mounting_label=meta['mounting_label'],load_label=meta['load_label'],device_uid=meta['uid'],configuration=cfg,
       rates_hz={str(i):cfg[k] for i,k in enumerate(['adxl_hz','ina_hz','ntc_hz','bme_hz','encoder_hz'],1)},baseline_uncalibrated_sensors=meta['baseline_uncalibrated_sensors'],limits=dict(current_a=.7,ntc_c=45,voltage_min=1,voltage_max=36))
    bins={}
    with closing(sqlite3.connect('file:'+str((directory/'session.sqlite').resolve())+'?mode=ro',uri=True)) as db:
        for raw, in db.execute('select raw from samples order by timestamp_us,record'):
            s=decode_sample(raw);key=s['timestamp_us']//5000000
            bins.setdefault(key,[]).append(s)
    rows=[];rejections=[];requests=[]
    for key,samples in sorted(bins.items()):
        start=key*5000000;end=start+5000000
        ix=bisect.bisect_right(times,start)-1
        if ix<0 or (ix+1<len(times) and times[ix+1]<end):continue
        phase=phases[ix]
        if phase['pwm'] in unsupported:continue
        ci=bisect.bisect_right(ct,end-1)-1
        command=commands[ci] if ci>=0 else None
        pwm=command.get('pwm',0) if command else 0
        last=ct[ci] if ci>=0 else -10**15
        transition=last>start-10000000
        state='transition' if transition else 'stopped' if pwm==0 else 'steady'
        request={k:contract[k] for k in ('motor_id','mounting_label','load_label','device_uid','configuration')}
        request.update(start_us=start,end_us=end,pwm_percent=pwm,operating_state=state,transition_context=transition_context([(t,c.get('pwm',0)) for t,c in zip(ct,commands)],start,end),samples=samples)
        try:row=e.features(request,contract)
        except ValueError as exc:
            rejections.append(dict(start_us=start,reason=str(exc)));continue
        row.update(id=name+':'+str(key),session=name,phase=phase['name'],role=phase['role'])
        rows.append(row);requests.append(request)
    return contract,rows,rejections,requests


def metrics(predictions):
    supported=[x for x in predictions if x['anomaly_score'] is not None]
    alerts=sum(x['review_required'] for x in supported)
    return dict(windows=len(predictions),supported_windows=len(supported),unsupported_windows=len(predictions)-len(supported),review_windows=alerts,
                observed_reference_acceptance_percent=100*(len(supported)-alerts)/len(supported) if supported else None,
                health_labels_verified=False,fault_recall=None,warning='Unreviewed nominal recordings; this is not proven specificity or fault accuracy')


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    protocol=dict(schema='profile-training-protocol-v2',transition_policy='Match command-only startup/stop/acceleration/deceleration; insufficient reference returns no score',fit_session=SESSIONS[1],fit_roles=['reference','thermal'],calibration_session=SESSIONS[1],calibration_roles=['validation'],evaluation_session=SESSIONS[0],window_seconds=5,overlap=0,threshold=50,method='PWM/state conditioned nearest reference, median/MAD, fixed noise floors',calibration_quantile=.95,score_is_probability=False,health_review_pending=True,algorithm_search=False)
    dump(OUT/'protocol.json',protocol)
    contract,test,rejected_test,testrequests=read_session(SESSIONS[0])
    contract2,development,rejected_dev,requests=read_session(SESSIONS[1])
    if contract!=contract2:raise ValueError('Session contracts differ')
    train=[r for r in development if r['role'] in ('reference','thermal')]
    cal=[r for r in development if r['role']=='validation']
    assert not {x['id'] for x in train}&{x['id'] for x in cal}
    assert not {x['id'] for x in train+cal}&{x['id'] for x in test}
    model=e.fit(train,cal,contract)
    model.update(training_ids=[x['id'] for x in train],calibration_ids=[x['id'] for x in cal],evaluation_ids=[x['id'] for x in test])
    dump(OUT/'model.json',model)
    predictions=[dict(id=r['id'],phase=r['phase'],**e.evaluate_features(model,r)) for r in test]
    result=dict(evaluation=metrics(predictions),calibration=metrics([e.evaluate_features(model,r) for r in cal]),training_windows=len(train),calibration_windows=len(cal),rejected_windows=dict(evaluation=rejected_test,development=rejected_dev),predictions=predictions)
    dump(OUT/'results.json',result)
    sample=next(r for r in testrequests if r['operating_state']=='steady')
    dump(OUT/'example-request.json',sample);dump(OUT/'example-response.json',e.evaluate(model,sample))
    dump(OUT/'features.json',dict(training=train,calibration=cal,evaluation=test))
    print(json.dumps({k:v for k,v in result.items() if k not in ('predictions','rejected_windows')},indent=2))

if __name__=='__main__':main()
