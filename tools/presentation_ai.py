"""Reproducible motor-1 replay and labelled synthetic demo. Never opens UART."""
import copy
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from App.AI.service.build import read_session, SESSIONS
from App.AI.service.engine import evaluate, evaluate_features

ROOT=Path(__file__).resolve().parents[1]

def main():
    directory=ROOT/'App/AI/work/motor-1-v1'
    model_path=directory/'model.json'
    model=json.loads(model_path.read_text())
    # read_session validates the original per-session SHA256 manifests.
    contract, windows, rejected, requests = read_session(SESSIONS[0])
    predictions=[evaluate_features(model,w) for w in windows]
    supported=[p for p in predictions if p.get('anomaly_score') is not None]
    alerts=sum(bool(p.get('review_required')) for p in supported)
    base=json.loads((directory/'example-request.json').read_text())
    cases=[]
    changes=[('Titreşim x4',1,{'x_raw':lambda v:v*4,'y_raw':lambda v:v*4,'z_raw':lambda v:v*4},'ADXL345'),
             ('Akım +0,15 A',2,{'current_a':lambda v:v+.15},'INA226'),
             ('Devir yarıya düşüyor',5,{'rpm':lambda v:v*.5},'ENCODER'),
             ('NTC +10 °C',3,{'temperature_c':lambda v:v+10},'NTC'),
             ('Besleme -3 V',2,{'voltage_v':lambda v:v-3},'INA226'),
             ('Ortam +10 °C',4,{'temperature_c':lambda v:v+10},'BME280')]
    for name,sensor,transform,expected in changes:
        request=copy.deepcopy(base)
        for sample in request['samples']:
            if sample['sensor']==sensor:
                for key,fn in transform.items():sample['values'][key]=fn(sample['values'][key])
        result=evaluate(model,request)
        # Heating ambient only also changes the NTC-ambient difference; evidence may contain both.
        sensors={e['sensor'] for e in result.get('explanations',[])}
        passed=result['review_required'] and (expected in sensors or expected in result.get('sensor_scores',{}))
        cases.append({'scenario':name,'synthetic':True,'score':result['anomaly_score'],
                      'expected_sensor':expected,'passed':bool(passed),'result':result})
        print(f"SENTETİK | {name}: {result['anomaly_score']}/100 | {', '.join(sorted(sensors))}")
    report={'model_sha256':hashlib.sha256(model_path.read_bytes()).hexdigest(),
            'profile_id':model['profile_id'],'source_session':SESSIONS[0],
            'source_hashes_verified':True,'hardware_access':False,
            'evaluation_windows':len(windows),'quality_rejected_windows':len(rejected),
            'supported_windows':len(supported),'unsupported_windows':len(windows)-len(supported),
            'review_windows':alerts,
            'coverage_of_quality_valid_windows':len(supported)/len(windows) if windows else None,
            'reference_acceptance_supported':(len(supported)-alerts)/len(supported) if supported else None,
            'real_fault_recall':None,'health_labels_verified':False,
            'independent_final_test':False,'score_is_probability':False,
            'synthetic_cases':cases,'passed':all(c['passed'] for c in cases)}
    out=ROOT/'docs/presentation/reports/ai-replay.json'
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print(f"Tekrar oynatma: {len(supported)}/{len(windows)} kapsamda, {alerts} inceleme penceresi.")
    print('Bu kayıt geliştirmede görüldü; gerçek arıza doğruluğu ölçülmüş değildir.')
    print('RAPOR:',out)
    if not report['passed']:raise SystemExit(1)

if __name__=='__main__':main()
