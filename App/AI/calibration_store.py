"""Validated, atomic storage of local hybrid calibration; no device access."""
import json
import math
import os
import tempfile
from pathlib import Path

from App.AI.fazd_v3 import hybrid


def validate(document):
    if not isinstance(document, dict) or not isinstance(document.get('state'), dict):
        raise ValueError('kalibrasyon state alanı eksik')
    if document.get('saved') is not None and not isinstance(document['saved'], str):
        raise ValueError('kalibrasyon tarihi metin olmalı')
    state = document['state']

    def finite(value):
        if isinstance(value, dict):
            for item in value.values():
                finite(item)
        elif isinstance(value, list):
            for item in value:
                finite(item)
        elif isinstance(value, (int, float)) and not math.isfinite(value):
            raise ValueError('kalibrasyonda sonlu olmayan sayı')

    try:
        finite(state)
        monitor = hybrid.Monitor(None, None, state=state)
        if not isinstance(state['use_encoder'], bool):
            raise ValueError('use_encoder boolean olmalı')
        for duty in (40, 60, 80):
            centre = monitor.model.center[duty]
            if not centre or 'cur_med' not in centre or abs(centre['cur_med']) >= 50:
                raise ValueError('akım referansı geçersiz')
            if not monitor.pipe.base[duty] or monitor.pipe.fast_base['cur'][duty] <= 0:
                raise ValueError('hız referansı eksik')
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('kalibrasyon yapısı eksik/geçersiz') from exc
    return document


def load(path):
    return validate(json.loads(Path(path).read_text()))


def save(path, document):
    validate(document)
    payload = json.dumps(document, default=float, allow_nan=False)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.' + path.name + '.', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
