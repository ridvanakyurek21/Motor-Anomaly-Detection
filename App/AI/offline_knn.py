"""Portable, explicitly development-only record classifier. No hardware access."""
import hashlib
import json
from pathlib import Path

import numpy as np
from App.AI.tools.joint_target_study import representation

SCHEMA = 'openbldc-low-pooled-record-knn-v1'


def vector(row):
    if row.get('load') not in (19, 64, 128):
        raise ValueError('Unsupported brake setting; it is not motor current')
    x = np.asarray(row.get('low'), dtype=float)
    if x.ndim != 2 or x.shape[1] != 18 or len(x) < 1 or not np.isfinite(x).all():
        raise ValueError('Expected nonempty finite N x 18 verified low-band features')
    return representation(row, 'low', True)


def fit(rows, candidate, threshold):
    from sklearn.preprocessing import StandardScaler, RobustScaler
    X = np.asarray([vector(r) for r in rows])
    y = np.asarray([r['label'] for r in rows])
    if set(y) != {0, 1} or len({r['record_id'] for r in rows}) != len(rows):
        raise ValueError('Unique records and both binary classes required')
    scaler = (StandardScaler() if candidate['scaler'] == 'standard' else RobustScaler()).fit(X)
    center = scaler.mean_ if candidate['scaler'] == 'standard' else scaler.center_
    return dict(schema=SCHEMA, status='DEVELOPMENT_ONLY', deployment_approved=False,
                candidate=candidate, threshold=float(threshold), center=center.tolist(),
                scale=scaler.scale_.tolist(), X=scaler.transform(X).tolist(), y=y.tolist(),
                training_ids=[r['record_id'] for r in rows],
                source_hashes={r['record_id']: r['source_sha256'] for r in rows})


def validate(model):
    if model.get('schema') != SCHEMA or model.get('status') != 'DEVELOPMENT_ONLY' or model.get('deployment_approved') is not False:
        raise ValueError('Unsupported model contract')
    X = np.asarray(model['X'], dtype=float); y = np.asarray(model['y'])
    center = np.asarray(model['center'], dtype=float); scale = np.asarray(model['scale'], dtype=float)
    c = model['candidate']
    if (X.ndim != 2 or X.shape[1] != 13 or y.shape != (len(X),) or set(y) != {0, 1}
        or center.shape != (13,) or scale.shape != (13,) or np.any(scale <= 0)
        or not all(np.isfinite(a).all() for a in (X, center, scale))
        or not np.isfinite(model['threshold']) or not 0 <= model['threshold'] <= 1
        or c['scaler'] not in ('standard', 'robust') or c['metric'] not in ('euclidean', 'manhattan')
        or type(c['k']) is not int or not 1 <= c['k'] <= len(X)
        or len(model['training_ids']) != len(X) or len(set(model['training_ids'])) != len(X)
        or set(model['source_hashes']) != set(model['training_ids'])):
        raise ValueError('Invalid model parameters')


def score(model, rows):
    validate(model)
    X = np.asarray(model['X']); y = np.asarray(model['y'])
    T = (np.asarray([vector(r) for r in rows]) - model['center']) / model['scale']
    delta = T[:, None, :] - X[None, :, :]
    d = np.sqrt(np.sum(delta ** 2, axis=2)) if model['candidate']['metric'] == 'euclidean' else np.abs(delta).sum(axis=2)
    # Stable training-order tie break is part of this model's contract.
    idx = np.argsort(d, axis=1, kind='stable')[:, :model['candidate']['k']]
    distances = np.take_along_axis(d, idx, axis=1)
    zero = distances == 0
    weights = 1 / np.maximum(distances, np.finfo(float).tiny)
    weights[zero.any(axis=1)] = zero[zero.any(axis=1)]
    return (weights * y[idx]).sum(axis=1) / weights.sum(axis=1)


def save(model, path):
    validate(model)
    payload = json.dumps(model, sort_keys=True, allow_nan=False).encode()
    envelope = dict(sha256=hashlib.sha256(payload).hexdigest(), model=model)
    Path(path).write_text(json.dumps(envelope, indent=2, allow_nan=False))


def load(path):
    envelope = json.loads(Path(path).read_text())
    payload = json.dumps(envelope['model'], sort_keys=True, allow_nan=False).encode()
    if hashlib.sha256(payload).hexdigest() != envelope['sha256']:
        raise ValueError('Model integrity mismatch')
    validate(envelope['model'])
    return envelope['model']
