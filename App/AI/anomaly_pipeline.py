"""Two-stage development monitor: learned healthy references + compact KNN review.
Scores are deviation indices, never calibrated probabilities. No hardware access.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.special import logsumexp
from App.AI import offline_knn

SCHEMA = 'motor-two-stage-v1'
FEATURES = ['log_vector_rms', 'crest_max', 'kurtosis_mean', 'log_power_1_10hz',
            'log_power_10_20hz', 'log_power_20_35hz', 'current_median_a',
            'rpm_median', 'voltage_median_v']
SENSORS = ['vibration'] * 6 + ['current', 'speed', 'voltage']
FLOORS = np.array([.05, .1, .1, .1, .1, .1, .01, 50., .1])
CANDIDATE = dict(scaler='robust', metric='euclidean', k=3)


def index100(distance):
    """Fixed monotonic display transform: 3 robust scale units -> 50/100."""
    d = np.asarray(distance, dtype=float)
    if not np.isfinite(d).all() or np.any(d < 0):
        raise ValueError('Finite nonnegative deviation required')
    return 100 * (1 - 3 / (3 + d))


def features(row):
    offline_knn.vector(row)  # Verify source feature dimensions and supported load.
    x = np.asarray(row['low'], dtype=float)
    c = row.get('context')
    if not isinstance(c, dict):
        raise ValueError('Measured context required; missing sensors are not healthy')
    values = np.array([c[k]['median'] for k in ('current_a', 'rpm', 'bus_voltage_v')], dtype=float)
    if not np.isfinite(values).all() or values[1] <= 0 or values[2] <= 0:
        raise ValueError('Invalid measured operating context')
    return np.column_stack([.5 * logsumexp(2*x[:, :3], axis=1), x[:, 3:6].max(axis=1),
                            x[:, 6:9].mean(axis=1),
                            logsumexp(x[:, 9:].reshape(len(x), 3, 3), axis=2),
                            np.tile(values, (len(x), 1))])


def fit(rows):
    if len(rows) < 3 or len({r['record_id'] for r in rows}) != len(rows):
        raise ValueError('Unique training records required')
    if any(r['label'] not in (0, 1) for r in rows):
        raise ValueError('Binary training labels required')
    refs = {}
    for load in (19, 64, 128):
        healthy = [r for r in rows if r['load'] == load and r['label'] == 0]
        if len(healthy) < 2:
            raise ValueError('At least two healthy records per operating condition required')
        arrays = [features(r) for r in healthy]
        # Equal record weight; long recordings cannot dominate the healthy reference.
        sample = np.vstack([a[np.linspace(0, len(a)-1, 64).astype(int)] for a in arrays])
        center = np.median(sample, axis=0)
        scale = np.maximum((np.quantile(sample, .75, axis=0)-np.quantile(sample, .25, axis=0))/1.349, FLOORS)
        jumps = np.vstack([np.abs(np.diff(a[:, :6], axis=0)) for a in arrays if len(a)>1]) if any(len(a)>1 for a in arrays) else np.zeros((1, 6))
        jump_scale = np.maximum(np.quantile(jumps, .95, axis=0), FLOORS[:6])
        refs[str(load)] = dict(center=center.tolist(), scale=scale.tolist(), jump_scale=jump_scale.tolist(),
                               healthy_ids=[r['record_id'] for r in healthy])
    verifier = offline_knn.fit(rows, CANDIDATE, .5)
    X = np.asarray(verifier['X']); y = np.asarray(verifier['y'])
    radii = {}
    for load in (19, 64, 128):
        ids = [i for i,r in enumerate(rows) if r['load']==load and y[i]==0]
        d = np.sqrt(((X[ids,None,:]-X[None,ids,:])**2).sum(axis=2));np.fill_diagonal(d,np.inf)
        radii[str(load)] = float(np.quantile(d.min(axis=1), .95))
    return dict(schema=SCHEMA, deployment_approved=False, status='DEVELOPMENT_ONLY',
                references=refs, verifier=verifier, healthy_radius=radii,
                training_loads=[r['load'] for r in rows], feature_names=FEATURES,
                policy=dict(healthy_vote_max=.10, strong_score_guard=80., default_display_threshold=30.))


def validate(model):
    if model.get('schema')!=SCHEMA or model.get('deployment_approved') is not False or model.get('status')!='DEVELOPMENT_ONLY':
        raise ValueError('Unsupported model contract')
    offline_knn.validate(model['verifier'])
    if model['feature_names'] != FEATURES or len(model['training_loads'])!=len(model['verifier']['X']) or any(l not in (19,64,128) for l in model['training_loads']):
        raise ValueError('Feature/load contract mismatch')
    for load in ('19','64','128'):
        ref=model['references'][load]
        for name,n in [('center',9),('scale',9),('jump_scale',6)]:
            a=np.asarray(ref[name],dtype=float)
            if a.shape!=(n,) or not np.isfinite(a).all() or (name!='center' and np.any(a<=0)):
                raise ValueError('Invalid healthy reference')
        radius=model['healthy_radius'][load]
        if not np.isfinite(radius) or radius<0:raise ValueError('Invalid healthy radius')
    if model['policy'] != dict(healthy_vote_max=.10,strong_score_guard=80.,default_display_threshold=30.):
        raise ValueError('Unsupported decision policy')


def review(model, row, threshold=30.):
    """Independent display filtering; original scores/evidence never discarded."""
    validate(model)
    if not isinstance(threshold,(int,float)) or not np.isfinite(threshold) or not 0<=threshold<=100:
        raise ValueError('Display threshold must be 0..100')
    a=features(row);ref=model['references'][str(row['load'])]
    z=np.abs((a-ref['center'])/ref['scale'])
    persistent=np.median(z,axis=0);peak=z.max(axis=0)
    jump=np.max(np.abs(np.diff(a[:,:6],axis=0))/ref['jump_scale'],axis=0) if len(a)>1 else np.zeros(6)
    # A single unusual window must remain visible; longer recordings have more chances for a peak.
    per_feature=np.maximum(peak,np.r_[jump,np.zeros(3)])
    deviation=float(per_feature.max());score=float(index100(deviation))
    sensor_scores={s:float(index100(per_feature[np.array(SENSORS)==s].max())) for s in set(SENSORS)}
    evidence=[]
    for j in np.argsort(-per_feature,kind='stable')[:4]:
        evidence.append(dict(sensor=SENSORS[j],feature=FEATURES[j],median=float(np.median(a[:,j])),
                             reference_center=ref['center'][j],reference_scale=ref['scale'][j],
                             peak_deviation_units=float(peak[j]),persistent_deviation_units=float(persistent[j]),
                             adjacent_window_change_units=float(jump[j]) if j<6 else None))
    v=model['verifier'];fault_vote=float(offline_knn.score(v,[row])[0])
    t=(offline_knn.vector(row)-v['center'])/v['scale'];X=np.asarray(v['X']);y=np.asarray(v['y'])
    healthy=(y==0)&(np.asarray(model['training_loads'])==row['load'])
    distance=float(np.linalg.norm(X[healthy]-t,axis=1).min())
    in_healthy=distance<=model['healthy_radius'][str(row['load'])]
    strong=score>=model['policy']['strong_score_guard']
    if fault_vote<=model['policy']['healthy_vote_max'] and in_healthy and not strong:
        decision='healthy_supported'
    elif fault_vote>=.5:
        decision='anomaly_supported'
    else:
        decision='uncertain'
    displayed=score>=threshold
    return dict(record_id=row.get('record_id'),anomaly_score=score,score_is_probability=False,
                score_definition='100*d/(3+d); max robust reference/adjacent-window deviation',
                persistent_score=float(index100(persistent.max())),peak_score=float(index100(peak.max())),
                change_score=float(index100(jump.max())),sensor_scores=sensor_scores,evidence=evidence,
                verifier=dict(decision=decision,fault_neighbor_vote=fault_vote,vote_is_probability=False,
                              same_condition_healthy_distance=distance,strong_deviation_guard=strong),
                display_threshold=float(threshold),stage1_visible=displayed,
                final_alert=bool(displayed and decision!='healthy_supported'),
                disposition='below_display_threshold' if not displayed else ('filtered_with_evidence' if decision=='healthy_supported' else 'inspect'),
                usable_windows=len(a),context_resolution='whole_record_medians; no context transient timing',
                change_timing='adjacent valid windows; gaps unknown, not a timed derivative',
                unavailable_sensors=['temperature'],deployment_approved=False)


def save(model,path):
    validate(model);payload=json.dumps(model,sort_keys=True,allow_nan=False).encode()
    Path(path).write_text(json.dumps(dict(sha256=hashlib.sha256(payload).hexdigest(),model=model),indent=2,allow_nan=False))


def load(path):
    envelope=json.loads(Path(path).read_text());model=envelope['model']
    payload=json.dumps(model,sort_keys=True,allow_nan=False).encode()
    if hashlib.sha256(payload).hexdigest()!=envelope['sha256']:raise ValueError('Model integrity mismatch')
    validate(model);return model
