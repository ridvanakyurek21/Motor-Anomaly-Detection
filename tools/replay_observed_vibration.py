"""Read-only replay of the reported shaking interval; never writes production DBs."""
import sys,json,sqlite3,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from App.PC.api_v1 import decode_sample
from App.AI.service.engine import evaluate
from App.AI.service.decision import AlarmDecision
ROOT=Path(__file__).resolve().parents[1]
def main():
 import argparse
 parser=argparse.ArgumentParser()
 parser.add_argument('--output',type=Path,default=ROOT/'App/AI/work/motor-1-v8-observed-vibration')
 parser.add_argument('--model',type=Path)
 args=parser.parse_args();out=args.output;out.mkdir(exist_ok=False)
 model=json.loads((args.model or ROOT/'App/AI/work/motor-1-v7-independent/model.json').read_text())
 if not args.model:model.update(profile_id='motor-1-v8-observed-vibration',observed_vibration_policy='positive-only-v1')
 (out/'model.json').write_text(json.dumps(model,ensure_ascii=False,indent=2)+'\n')
 p=ROOT/'Backend/.local/motor-1-edge';results=[];decision=AlarmDecision()
 with sqlite3.connect((p/'edge.sqlite').as_uri()+'?mode=ro',uri=True) as edge,sqlite3.connect((p/'raw.sqlite').as_uri()+'?mode=ro',uri=True) as raw:
  for doc,device,boot in edge.execute('select w.document,s.device,s.boot from windows w join streams s on w.stream=s.epoch order by w.rowid'):
   w=json.loads(doc)
   if not '2026-10-30T08:16:00'<=w['observed_at']<'2026-10-30T08:18:15':continue
   q={k:model['contract'][k] for k in ('motor_id','load_label','mounting_label','device_uid','configuration')}
   q.update(start_us=w['start_us'],end_us=w['end_us'],pwm_percent=w['metrics']['motor.pwm_percent'],operating_state=w['quality']['operating_state'],samples=[decode_sample(r[0]) for r in raw.execute('select raw from samples where device=? and boot=? and timestamp_us>=? and timestamp_us<?',(device,boot,w['start_us'],w['end_us']))])
   r=decision.apply(dict(evaluate(model,q),start_us=w['start_us'],end_us=w['end_us']))
   results.append(dict(observed_at=w['observed_at'],old_adxl_score=w['local_assessment'].get('sensor_scores',{}).get('ADXL345'),new_adxl_score=r.get('sensor_scores',{}).get('ADXL345'),alarm_sensors=r.get('alarm_sensors'),quality=r.get('observed_vibration'),explanations=r.get('explanations')))
 (out/'recorded-replay.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
 report=dict(windows=len(results),adxl_positive_windows=sum(r['new_adxl_score'] is not None for r in results),old_adxl_positive_windows=sum(r['old_adxl_score'] is not None for r in results),real_fault_accuracy=None,live_verified=False,model_sha256=hashlib.sha256((out/'model.json').read_bytes()).hexdigest())
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report))
 for r in results:
  if r['new_adxl_score'] is not None:print(r['observed_at'],r['new_adxl_score'],r['alarm_sensors'])
if __name__=='__main__':main()
