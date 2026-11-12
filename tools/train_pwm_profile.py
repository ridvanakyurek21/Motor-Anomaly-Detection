"""Explicit offline PWM-conditioned reference training. No UART/LLM or live fitting."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from App.AI.service.build import read_session,SESSIONS,metrics
from App.AI.service.engine import fit,evaluate_features
from Backend.shared.domain import digest

root=Path(__file__).resolve().parents[1]
out=root/'App/AI/work/motor-1-v2-pwm'
if out.exists():raise SystemExit('Version directory already exists; do not overwrite immutable model.')
contract,evaluation,rejected,_=read_session(SESSIONS[0])
other,development,dev_rejected,_=read_session(SESSIONS[1])
assert contract==other
train=[r for r in development if r['role'] in ('reference','thermal')]
cal=[r for r in development if r['role']=='validation']
assert not {r['id'] for r in train}&{r['id'] for r in cal+evaluation}
assert not {r['id'] for r in cal}&{r['id'] for r in evaluation}
model=fit(train,cal,contract,conditioning='pwm-interpolated-v1')
model['profile_id']='motor-1-v2-pwm'
model.update(training_ids=[r['id'] for r in train],calibration_ids=[r['id'] for r in cal],evaluation_ids=[r['id'] for r in evaluation])
old=json.loads((root/'App/AI/work/motor-1-v1/model.json').read_text())
coverage={}
for row in train:
 key=f"{row['state']}:{row['pwm']}";coverage[key]=coverage.get(key,0)+1
report={'conditioning':model['conditioning'],'source_hashes_verified':True,'training_windows':len(train),'calibration_windows':len(cal),'coverage':coverage,
 'before':metrics([evaluate_features(old,r) for r in evaluation]),'after':metrics([evaluate_features(model,r) for r in evaluation]),
 'evaluation_is_previously_seen_during_development':True,'fault_accuracy':None,'hardware_access':False}
out.mkdir(parents=True)
(out/'model.json').write_text(json.dumps(model,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
# Candidate only. No automatic activation or replacement of an existing binding.
print(json.dumps({k:report[k] for k in ('training_windows','calibration_windows','before','after')},indent=2))
