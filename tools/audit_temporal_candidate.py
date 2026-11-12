"""Larger frozen-parameter audit. No training or threshold selection."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json,math,hashlib
from App.AI.service.build import ROOT,read_session,dump
from tools.train_temporal_candidate import prepare,summary


def wilson(success,n):
    z=1.96;p=success/n;den=1+z*z/n
    center=(p+z*z/(2*n))/den
    half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [100*(center-half),100*(center+half)]


def main():
    directory=ROOT/'App/AI/work/motor-1-v6-robust-temporal'
    path=directory/'frozen-audit.json'
    if path.exists():raise ValueError('Audit already exists; do not overwrite')
    data=(directory/'model.json').read_bytes();model=json.loads(data)
    _,test,_,_=read_session('motor-reference-20261028T193305-982308Z')
    cases=prepare(model,test,60629100,200)
    old,_=summary(cases,None);new,details=summary(cases,model['temporal_policy'],True)
    for key,row in new.items():row['matched_wilson_95_percent']=wilson(row['matched_detected_without_control_alarm'],row['episodes'])
    report=dict(model_sha256=hashlib.sha256(data).hexdigest(),seed=60629100,pairs=len(cases),
       windows=len(cases)*16,baseline=old,candidate=new,parameters_changed=False,
       all_categories_point_estimate_at_least_90=all(r['matched_detection_percent']>=90 and r['control_acceptance_percent']>=90 for r in new.values()),
       real_fault_accuracy=None,warning='Intervals treat draws as independent; repeated finite backgrounds limit external validity.')
    dump(path,report);dump(directory/'frozen-audit-pairs.json',details)
    print('pairs',len(cases))
    for key,r in new.items():print(key,r['matched_detection_percent'],r['control_acceptance_percent'],r['matched_wilson_95_percent'])
if __name__=='__main__':main()
