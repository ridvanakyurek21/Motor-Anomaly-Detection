"""Offline, session-separated training; never writes live bindings or accesses UART."""
import copy
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from App.AI.service.build import ROOT, read_session, metrics, dump
from App.AI.service.engine import fit, residuals, evaluate_features, quantile
from App.AI.service.relationships import enrich, explain
from App.AI.service.decision import AlarmDecision

TRAIN = ['motor-reference-20261024T104254-410288Z', 'motor-reference-20261024T110924-032384Z', 'motor-reference-20261028T190246-253844Z']
CAL = 'motor-reference-20261028T191728-798436Z'
TEST = 'motor-reference-20261028T193305-982308Z'


def train():
    output = ROOT/'App/AI/work/motor-1-v3-relationships'
    if output.exists():
        raise ValueError('Immutable candidate exists; use a new version for a new experiment')
    all_rows = {}; rejected = {}; contract = None
    for name in TRAIN + [CAL, TEST]:
        c, rows, bad, _ = read_session(name)
        if contract is not None and contract != c:
            raise ValueError('Incompatible acquisition contract')
        contract = c; all_rows[name] = rows; rejected[name] = len(bad)
    reference = [enrich(r) for n in TRAIN for r in all_rows[n]]
    calibration = [enrich(r) for r in all_rows[CAL]]
    validation = all_rows[TEST]
    sets = [{r['id'] for r in group} for group in (reference, calibration, validation)]
    if any(sets[i] & sets[j] for i,j in ((0,1),(0,2),(1,2))):
        raise ValueError('Split leakage')
    model = fit(reference, calibration, contract, conditioning='pwm-interpolated-v1')
    model['relationship_features'] = True
    model['profile_id'] = 'motor-1-v3-relationships'
    # Calibrate individual channels, then family-wide maximum. Never inspect validation for tuning.
    residual_rows = [r for row in calibration if (r := residuals(model, row)) is not None]
    factors = {k: max(1., quantile([r[k]['z'] for r in residual_rows], .95)/3.) for k in residual_rows[0]}
    model['feature_scale_factors'] = factors
    model['calibration_scale'] = max(3., quantile([max(v['z']/factors[k] for k,v in r.items()) for r in residual_rows], .95))
    model.update(training_ids=sorted(sets[0]),calibration_ids=sorted(sets[1]),evaluation_ids=sorted(sets[2]))
    predictions = [dict(id=r['id'], **evaluate_features(model,r)) for r in validation]
    for p in predictions: p['explanations'] = explain(p)
    old = json.loads((ROOT/'App/AI/work/motor-1-v1/model.json').read_text())
    # Separate synthetic sensitivity checks. These are NOT labelled real faults.
    changes = {
        'motor_hot': {'temperature_above_ambient': 20.},
        'hot_ambient_and_motor': {'ambient_temperature': 20.},
        'excess_current': {'current_mean': .15},
        'speed_loss': {'rpm_mean': -30.},
        'vibration': {'vibration_z_std': 15.},
        'supply_drop': {'voltage_mean': -3.},
    }
    synthetic = {}
    for name, deltas in changes.items():
        results = []
        for source in validation:
            if source['state'] != 'steady': continue
            row = copy.deepcopy(source)
            for key, delta in deltas.items(): row['features'][key] += delta
            f=row['features']
            row['limits']['ntc_peak']=max(row['limits']['ntc_peak'],f['ambient_temperature']+f['temperature_above_ambient'])
            row['limits']['current_abs_peak']=max(row['limits']['current_abs_peak'],abs(f['current_mean']))
            row['limits']['voltage_min']=min(row['limits']['voltage_min'],f['voltage_mean'])
            results.append(evaluate_features(model,row))
        supported=[r for r in results if r['anomaly_score'] is not None]
        synthetic[name]={'windows':len(results),'detected':sum(r['review_required'] for r in supported),'supported':len(supported),
                         'detection_percent':100*sum(r['review_required'] for r in supported)/len(supported) if supported else None}
    report = dict(training_sessions=TRAIN,calibration_session=CAL,validation_session=TEST,
        source_hashes_verified=True,training_windows=len(reference),calibration_windows=len(calibration),
        quality_rejected_windows=rejected,baseline=metrics([evaluate_features(old,r) for r in validation]),
        validation=metrics(predictions),synthetic_sensitivity=synthetic,real_fault_accuracy=None,
        deployment_approved=False,active_model_changed=False,
        limitations=['Nominal health not independently verified','Synthetic perturbations are not real motor faults',
                     'Same motor, load, mounting and configuration only','PWM 1..39 unsupported',
                     'Five-second windows; not high-frequency fault diagnosis','No trained diagnosis of fault cause'])
    decision=AlarmDecision(); temporal=Counter()
    for result in predictions:
        start=int(result['id'].rsplit(':',1)[1])*5000000
        result.update(start_us=start,end_us=start+5000000)
        temporal[decision.apply(result)['alarm_state']]+=1
    report['temporal_validation_states']=dict(temporal)
    output.mkdir(parents=True)
    dump(output/'model.json',model);dump(output/'report.json',report);dump(output/'predictions.json',predictions)
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__ == '__main__': train()
