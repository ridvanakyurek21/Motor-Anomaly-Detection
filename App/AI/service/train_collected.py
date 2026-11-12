"""Train a candidate from a completed protocol; no live writes, no health approval."""
import json
from pathlib import Path
from App.AI.service.build import read_session, ROOT, metrics
from App.AI.service.engine import fit,evaluate_features


def train_session(name):
    if Path(name).name!=name:raise ValueError('Session name required')
    session=ROOT/'App/Data/motor-reference'/name
    meta=json.loads((session/'session.json').read_text())
    if meta.get('profile')!='full-pwm':raise ValueError('full-pwm collection required')
    contract,windows,rejected,_=read_session(name)
    train=[r for r in windows if r['role']=='reference']
    calibration=[r for r in windows if r['role']=='calibration']
    validation=[r for r in windows if r['role']=='validation']
    if not validation:raise ValueError('No validation windows')
    ids=[{r['id'] for r in group} for group in (train,calibration,validation)]
    if ids[0]&ids[1] or ids[0]&ids[2] or ids[1]&ids[2]:raise ValueError('Split overlap')
    model=fit(train,calibration,contract,conditioning='pwm-interpolated-v1')
    version='motor-1-full-pwm-'+name.removeprefix('motor-reference-')
    model['profile_id']=version
    model.update(training_ids=sorted(ids[0]),calibration_ids=sorted(ids[1]),evaluation_ids=sorted(ids[2]))
    report={'source_session':name,'source_hashes_verified':True,'training_windows':len(train),'calibration_windows':len(calibration),'validation':metrics([evaluate_features(model,r) for r in validation]),'quality_rejected_windows':len(rejected),'independent_session_validation':False,'health_labels_verified':False,'deployment_approved':False,'active_model_changed':False}
    output=ROOT/'App/AI/work'/version;output.mkdir(parents=True,exist_ok=False)
    (output/'model.json').write_text(json.dumps(model,indent=2,allow_nan=False)+'\n')
    (output/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print('EĞİTİM ADAYI: '+str(output),flush=True)
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    return report
