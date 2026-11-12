"""Execute the fixed openbldc-record-v1 protocol; research only."""
import argparse
import hashlib
import json
from pathlib import Path

from .adapters_v2 import load_records, read_verified
from .model import FEATURE_SCHEMA, fit_reference, score, windows
from .schema import Point
from .splits_v2 import canonical_hash, verify_lock

ROOT=Path(__file__).resolve().parents[2]
LOCK_SHA='6dacc6f522fd392470bb74db4646b127e13ac61a25e8fff1b3fbe03d62a82b76'
OUT=ROOT/'App/AI/experiments/openbldc-record-v1'
CODE=['App/AI/experiment_v1.py','App/AI/model.py','App/AI/adapters_v2.py',
      'App/AI/schema.py','App/AI/schema_v2.py','App/AI/splits_v2.py']


def save_fixed(path,value):
    """Idempotent artifact creation; never overwrite a different prior result."""
    if path.exists():
        if canonical_hash(json.loads(path.read_text()))!=canonical_hash(value):
            raise ValueError('Existing artifact differs: '+str(path))
        return
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    temp.replace(path)


def project_front(samples,quality):
    for s in samples:
        quality['samples']+=1
        if quality['first_us'] is None:quality['first_us']=s.timestamp_us
        quality['last_us']=s.timestamp_us
        good=s.usable((0,1,2))
        quality['front_invalid_samples']+=not good
        quality['time_issue_samples']+=bool(s.time_issues)
        flags=(1 if s.time_estimated else 0)|(2 if s.time_issues else 0)|(4 if not good else 0)
        yield Point(s.timestamp_us,s.sequence,s.values[:3] if good else None,flags=flags,sequence_bits=16)


def extract(root,record):
    if (record.source!='OpenBLDCData' or record.time_origin!='source_timestamp'
            or record.nominal_grid_hz!=1000 or [c.unit for c in record.channels[:3]]!=['g']*3
            or [c.name for c in record.channels[:3]]!=['ax','ay','az']):
        raise ValueError('Unsupported baseline acquisition')
    quality=dict(samples=0,first_us=None,last_us=None,front_invalid_samples=0,time_issue_samples=0)
    ws=list(windows(project_front(read_verified(root,record),quality),1000))
    elapsed=(quality['last_us']-quality['first_us'])/1e6 if quality['first_us'] is not None else 0
    exposure=sum(w['exposure_s'] for w in ws)
    quality.update(elapsed_s=elapsed,windows=len(ws),nominal_decided_s=exposure,
                   coverage=min(1.,exposure/elapsed) if elapsed else 0.,
                   excluded_or_unwindowed_s=max(0.,elapsed-exposure))
    return dict(record_id=record.record_id,feature_schema=FEATURE_SCHEMA,quality=quality,windows=ws)


def evaluate(model,record_id,health,ws,quality):
    """Alarm decisions at window end; gaps reset both persistence and active state."""
    alerts=[];scores=[];streak=0;active=False;previous_end=None
    for w in ws:
        if previous_end is not None and w['start_us']-previous_end>30000:
            streak=0;active=False
        value=score(model,w);scores.append(value)
        if value>model['threshold']:
            streak+=1
            if streak>=2 and not active:
                alerts.append(w['end_us']);active=True
        else:streak=0;active=False
        previous_end=w['end_us']
    return dict(record_id=record_id,health=health,windows=len(ws),alarm_events=len(alerts),
                alarm_timestamps_us=alerts,window_scores=scores,
                first_alert_since_record_start_s=(alerts[0]-quality['first_us'])/1e6 if alerts else None,
                fault_onset_delay_s=None,alarm_duration_s=None,
                alarm_observed=bool(alerts),quality=quality)


def run(stage):
    records=load_records(ROOT/'App/AI/work/manifests/records-v1/records.json')
    lock=json.loads((ROOT/'App/AI/work/splits/openbldc-record-v1/split_lock.json').read_text())
    verify_lock(lock,records)
    if lock['sha256']!=LOCK_SHA:raise ValueError('Runner only implements the fixed protocol hash')
    OUT.mkdir(parents=True,exist_ok=True)
    code_hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in CODE}
    save_fixed(OUT/'execution_contract.json',dict(split_sha256=LOCK_SHA,code_sha256=code_hashes))
    roles=lock['payload']['assignment']
    grouped={role:[r for r in records if roles[r.record_id]==role]
             for role in ('train','development','calibration','test')}
    model_file=OUT/'model_lock.json'
    if stage=='fit':
        if (OUT/'test_access.json').exists():raise ValueError('Test already accessed; no refit permitted')
        extracted={}
        for role in ('train','development','calibration'):
            if len(grouped[role])!=1:raise ValueError('Fixed experiment requires one record per fit role')
            r=grouped[role][0];data=extract(ROOT,r);extracted[role]=data
            save_fixed(OUT/(role+'_features.json'),data)
            print(role, data['quality'],flush=True)
        model=fit_reference(extracted['train']['windows'],extracted['calibration']['windows'])
        model.update(deployment_approved=False,experiment_id='openbldc-record-v1',
                     split_sha256=LOCK_SHA,train_record_ids=[r.record_id for r in grouped['train']],
                     calibration_record_ids=[r.record_id for r in grouped['calibration']],
                     supported_conditions=lock['payload']['conditions'],
                     channels=[vars(c) for c in grouped['train'][0].channels[:3]],
                     motor_family=grouped['train'][0].motor_family)
        payload=dict(model=model,code_sha256=code_hashes,split_sha256=LOCK_SHA)
        save_fixed(model_file,dict(payload=payload,sha256=canonical_hash(payload)))
        results={}
        for role in ('train','development','calibration'):
            r=grouped[role][0];data=extracted[role]
            results[role]=evaluate(model,r.record_id,r.health,data['windows'],data['quality'])
        save_fixed(OUT/'fit_evaluation.json',results)
        print('Model locked before test access. Threshold:',model['threshold'],flush=True)
        return
    if stage!='test':raise ValueError('Unknown stage')
    locked=json.loads(model_file.read_text())
    if canonical_hash(locked['payload'])!=locked['sha256']:raise ValueError('Model lock corrupted')
    if locked['payload']['code_sha256']!=code_hashes or locked['payload']['split_sha256']!=LOCK_SHA:
        raise ValueError('Model contract changed after fit')
    save_fixed(OUT/'test_access.json',dict(model_sha256=locked['sha256'],split_sha256=LOCK_SHA,
                                       status='test_consumed_once_access_starts',protocol_tuning_after_this_point=False))
    results=[]
    for r in grouped['test']:
        data=extract(ROOT,r)
        save_fixed(OUT/(r.record_id.replace(':','_')+'_features.json'),data)
        result=evaluate(locked['payload']['model'],r.record_id,r.health,data['windows'],data['quality'])
        result['shared_defect_group']=r.shared_defect_group
        save_fixed(OUT/(r.record_id.replace(':','_')+'_evaluation.json'),result)
        results.append(result)
        print(r.record_id,'windows',len(data['windows']),'alarms',result['alarm_events'],flush=True)
    healthy=[r for r in results if r['health']=='healthy'];faults=[r for r in results if r['health']=='anomalous']
    normal_s=sum(r['quality']['nominal_decided_s'] for r in healthy)
    summary=dict(test_records=len(results),healthy_decision_s=normal_s,
                 healthy_raw_elapsed_s=sum(r['quality']['elapsed_s'] for r in healthy),
                 healthy_alarm_events=sum(r['alarm_events'] for r in healthy),
                 observed_healthy_alarm_events_per_decision_hour=sum(r['alarm_events'] for r in healthy)/(normal_s/3600) if normal_s else None,
                 anomalous_records=len(faults),anomalous_records_with_alarm=sum(r['alarm_observed'] for r in faults),
                 independent_fault_recall=None,fault_onset_delay_s=None,deployment_approved=False,
                 model_sha256=locked['sha256'],split_sha256=LOCK_SHA,
                 limitations=['shared defects; record counts not independent faults',
                              'unknown physical motor identities','short healthy exposure','no field test'])
    save_fixed(OUT/'test_results.json',results);save_fixed(OUT/'summary.json',summary)
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['fit','test']);run(parser.parse_args().stage)
