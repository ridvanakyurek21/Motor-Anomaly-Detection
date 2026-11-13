"""Faz C session registry, window containment and session-level splits.

Standard library only. The module never opens the database: the build tool
resolves record-based session ranges against the read-only history database and
passes a lookup callable. A window is labelled only when it is fully contained
in one declared session interval, so an 80 % overlapping window cannot mix two
experimental conditions. Splits are planned per session, so every window of one
session stays on the same side; this is the rule Faz D needs.

Labels describe the experimental condition that the operator applied (for
example "a bolt was loosened"), not a verified diagnosis. No health label,
fault class or training eligibility is produced here.
"""
import hashlib
import json
import math
import re
from pathlib import Path

REGISTRY_SCHEMA = 'faz-c-session-registry-v1'
DATASET_SCHEMA = 'faz-c-dataset-v1'
PWM_STEPS = (40, 60, 80)
ROLES = ('train', 'development', 'test')
SESSION_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')

# Condition catalogue. ``expected_sessions`` is the Faz C collection target; the
# encoder test is a single short session by design.
CLASSES = {
    'healthy': dict(name='Sağlıklı referans', family='baseline', expected_sessions=3,
                    description='Temiz montaj, nominal yük; PWM 40/60/80 kademeli'),
    'loose_mount': dict(name='Gevşek montaj', family='shaft', expected_sessions=3,
                        description='Bir bağlantı elemanı gevşetilmiş'),
    'imbalance': dict(name='Dengesizlik', family='shaft', expected_sessions=3,
                      description='Çıkış miline 2-3 g kütle, üç farklı açı'),
    'misalignment': dict(name='Kaçıklık', family='shaft', expected_sessions=3,
                         description='Kaplin altına 0.2-0.5 mm şim'),
    'overload': dict(name='Aşırı yük', family='load', expected_sessions=3,
                     description='Milden elle veya frenle yavaşlatma'),
    'thermal': dict(name='Isınma', family='thermal', expected_sessions=1,
                    description='Hava girişi kısmen kapatılmış'),
    'encoder': dict(name='Encoder arızası', family='sensor', expected_sessions=1,
                    description='Encoder kanal bağlantısı kesilmiş'),
}
CLASS_ORDER = tuple(CLASSES)


class SessionPolicy:
    """Thresholds for the session quality gate; all values are explicit."""

    def __init__(self, *, min_windows=5, min_duration_s=60.0, max_null_fraction=0.5,
                 min_rate_hz=10.0, max_rate_hz=200.0, max_gap_us=50_000,
                 speed_cv_warn=0.15):
        for name, value in (('min_windows', min_windows), ('min_duration_s', min_duration_s)):
            if type(value) is bool or type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError('Nonnegative finite ' + name + ' required')
        for name, value in (('max_null_fraction', max_null_fraction), ('speed_cv_warn', speed_cv_warn)):
            if type(value) is bool or type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError(name + ' must lie in [0, 1]')
        if not 0 < min_rate_hz < max_rate_hz:
            raise ValueError('Invalid native rate bounds')
        if type(max_gap_us) is not int or max_gap_us <= 0:
            raise ValueError('Positive integer max_gap_us required')
        self.min_windows = int(min_windows)
        self.min_duration_s = float(min_duration_s)
        self.max_null_fraction = float(max_null_fraction)
        self.min_rate_hz = float(min_rate_hz)
        self.max_rate_hz = float(max_rate_hz)
        self.max_gap_us = max_gap_us
        self.speed_cv_warn = float(speed_cv_warn)

    def dictionary(self):
        return dict(min_windows=self.min_windows, min_duration_s=self.min_duration_s,
                    max_null_fraction=self.max_null_fraction, min_rate_hz=self.min_rate_hz,
                    max_rate_hz=self.max_rate_hz, max_gap_us=self.max_gap_us,
                    speed_cv_warn=self.speed_cv_warn)


def _check_interval(value, name, *, positive=False):
    if type(value) is not int or value < 0 or (positive and value == 0):
        raise ValueError(name + ' must be a ' + ('positive' if positive else 'nonnegative') + ' integer')
    return value


def _normalise_session(raw, device, position):
    if not isinstance(raw, dict):
        raise ValueError('Session ' + str(position) + ' must be an object')
    session_id = raw.get('session_id')
    if not isinstance(session_id, str) or not SESSION_ID.match(session_id):
        raise ValueError('Invalid session_id at position ' + str(position))
    class_code = raw.get('class')
    if class_code not in CLASSES:
        raise ValueError('Unknown class for ' + session_id + ': ' + repr(class_code))
    boot = raw.get('boot')
    if type(boot) is not int or boot <= 0:
        raise ValueError('Positive integer boot required for ' + session_id)
    steps = raw.get('pwm_steps')
    if not isinstance(steps, list) or not steps:
        raise ValueError('Non-empty pwm_steps list required for ' + session_id)
    if any(type(step) is not int or step not in PWM_STEPS for step in steps):
        raise ValueError('pwm_steps must be a subset of ' + str(PWM_STEPS) + ' for ' + session_id)
    if len(set(steps)) != len(steps):
        raise ValueError('Duplicate pwm_steps for ' + session_id)
    setup = raw.get('setup', {})
    if not isinstance(setup, dict):
        raise ValueError('setup must be an object for ' + session_id)
    for key, value in setup.items():
        if not isinstance(key, str) or not key:
            raise ValueError('setup keys must be non-empty strings for ' + session_id)
        if type(value) not in (str, int, float, bool):
            raise ValueError('setup values must be scalars for ' + session_id)
        if type(value) is float and not math.isfinite(value):
            raise ValueError('Non-finite setup value for ' + session_id)
    operator = raw.get('operator', 'unknown')
    if not isinstance(operator, str) or not operator.strip():
        raise ValueError('operator must be a non-empty string for ' + session_id)
    notes = raw.get('notes', '')
    if not isinstance(notes, str):
        raise ValueError('notes must be a string for ' + session_id)
    created_utc = raw.get('created_utc')
    if created_utc is not None and not isinstance(created_utc, str):
        raise ValueError('created_utc must be a string for ' + session_id)

    has_time = 'start_us' in raw or 'end_us' in raw
    has_records = 'first_record' in raw or 'last_record' in raw
    if has_time == has_records:
        raise ValueError('Exactly one of (start_us,end_us) or (first_record,last_record) '
                         'required for ' + session_id)
    if has_time:
        start = _check_interval(raw['start_us'], 'start_us')
        end = _check_interval(raw['end_us'], 'end_us')
        if end <= start:
            raise ValueError('end_us must exceed start_us for ' + session_id)
        first = last = None
        source = 'time'
    else:
        first = _check_interval(raw['first_record'], 'first_record', positive=True)
        last = _check_interval(raw['last_record'], 'last_record', positive=True)
        if last < first:
            raise ValueError('last_record must be at least first_record for ' + session_id)
        start = end = None
        source = 'records'
    return dict(device=device, session_id=session_id, class_code=class_code, boot=boot,
                pwm_steps=list(steps), setup=dict(setup), operator=operator,
                created_utc=created_utc, notes=notes, start_us=start, end_us=end,
                first_record=first, last_record=last, interval_source=source)


def load_registry(path):
    """Read and validate a session registry file; record ranges stay unresolved."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict):
        raise ValueError('Registry must be a JSON object')
    if data.get('schema') != REGISTRY_SCHEMA:
        raise ValueError('Unsupported registry schema: ' + repr(data.get('schema')))
    device = data.get('device')
    if not isinstance(device, str) or not device.strip():
        raise ValueError('Registry device is required')
    motor = data.get('motor')
    if motor is not None and (not isinstance(motor, str) or not motor.strip()):
        raise ValueError('motor must be a non-empty string when present')
    raw_sessions = data.get('sessions')
    if not isinstance(raw_sessions, list):
        raise ValueError('Registry sessions must be a list')
    sessions = [_normalise_session(raw, device, position)
                for position, raw in enumerate(raw_sessions)]
    _check_unique_and_overlap(sessions)
    return dict(schema=REGISTRY_SCHEMA, device=device, motor=motor, sessions=sessions)


def _check_unique_and_overlap(sessions):
    seen = set()
    for session in sessions:
        if session['session_id'] in seen:
            raise ValueError('Duplicate session_id: ' + session['session_id'])
        seen.add(session['session_id'])
    by_boot = {}
    for session in sessions:
        by_boot.setdefault((session['device'], session['boot']), []).append(session)
    for group in by_boot.values():
        if any(item['start_us'] is None for item in group):
            continue
        group.sort(key=lambda item: item['start_us'])
        for previous, current in zip(group, group[1:]):
            if current['start_us'] < previous['end_us']:
                raise ValueError('Sessions overlap: ' + previous['session_id'] + ' / '
                                 + current['session_id'])


def validate_sessions(sessions, policy=None):
    """Validate resolved intervals (duration and overlap). Record ranges must be resolved first."""
    policy = policy or SessionPolicy()
    for session in sessions:
        if session.get('start_us') is None or session.get('end_us') is None:
            raise ValueError('Session interval is unresolved: ' + session['session_id'])
        if session['end_us'] <= session['start_us']:
            raise ValueError('Invalid interval for ' + session['session_id'])
        duration = (session['end_us'] - session['start_us']) / 1e6
        if duration < policy.min_duration_s:
            raise ValueError('Session ' + session['session_id'] + ' is shorter than '
                             + str(policy.min_duration_s) + ' s')
    _check_unique_and_overlap(sessions)
    return True


def resolve_sessions(sessions, lookup, policy=None):
    """Resolve record-based sessions through ``lookup(device,boot,first,last)``."""
    policy = policy or SessionPolicy()
    resolved = []
    for session in sessions:
        item = dict(session)
        if item['interval_source'] == 'records':
            start, end = lookup(item['device'], item['boot'],
                                item['first_record'], item['last_record'])
            if type(start) is not int or type(end) is not int or start >= end:
                raise ValueError('lookup returned an invalid interval for ' + item['session_id'])
            item['start_us'] = start
            item['end_us'] = end
        resolved.append(item)
    validate_sessions(resolved, policy)
    return resolved


def assign_labels(rows, sessions, splits=None):
    """Attach a session label to every window; only fully contained windows count."""
    splits = splits or {}
    by_boot = {}
    for session in sessions:
        by_boot.setdefault((session['device'], session['boot']), []).append(session)
    for group in by_boot.values():
        group.sort(key=lambda item: item['start_us'])
    labels = []
    for row in rows:
        device, boot = row.get('device'), row.get('boot')
        start, end = row.get('start_us'), row.get('end_us')
        if type(start) is not int or type(end) is not int:
            raise ValueError('Window start_us/end_us must be integers')
        match = None
        partial = False
        for session in by_boot.get((device, boot), []):
            if session['start_us'] <= start and end <= session['end_us']:
                match = session
                break
            if end > session['start_us'] and start < session['end_us']:
                partial = True
        if match is not None:
            status = 'labeled'
        else:
            status = 'boundary_partial' if partial else 'unlabeled'
        labels.append(dict(
            session_id=match['session_id'] if match else None,
            session_class=match['class_code'] if match else None,
            split=splits.get(match['session_id']) if match else None,
            label_status=status))
    return labels


def plan_splits(sessions):
    """Assign whole sessions to roles, deterministically and per class.

    Three sessions per class become one test, one development and one train
    session. Two sessions become test/train. A single session can only be train
    and is reported as insufficient; it never leaks into test.
    """
    by_class = {}
    for session in sessions:
        by_class.setdefault(session['class_code'], []).append(session)
    assignment = {}
    warnings = []
    for class_code in CLASS_ORDER:
        group = by_class.get(class_code, [])
        if not group:
            continue
        expected = CLASSES[class_code]['expected_sessions']
        if len(group) < expected:
            warnings.append(dict(code='insufficient_sessions', class_code=class_code,
                                 sessions=len(group), expected=expected))
        if len(group) < 2:
            warnings.append(dict(code='no_test_session', class_code=class_code,
                                 sessions=len(group)))
        ranked = sorted(group, key=lambda item: (
            hashlib.sha256(item['session_id'].encode('utf-8')).hexdigest(),
            item['session_id']))
        if len(ranked) == 1:
            assignment[ranked[0]['session_id']] = 'train'
        elif len(ranked) == 2:
            assignment[ranked[0]['session_id']] = 'test'
            assignment[ranked[1]['session_id']] = 'train'
        else:
            assignment[ranked[0]['session_id']] = 'test'
            assignment[ranked[1]['session_id']] = 'development'
            for session in ranked[2:]:
                assignment[session['session_id']] = 'train'
    return assignment, warnings


def session_quality(session, rows, policy=None):
    """Summarise one labelled session and apply the documented quality gate."""
    policy = policy or SessionPolicy()
    windows = len(rows)
    reasons = []
    if windows < policy.min_windows:
        reasons.append('too_few_windows')
    feature_values = sum(len(row.get('features') or {}) for row in rows)
    nulls = sum(1 for row in rows for value in (row.get('features') or {}).values()
                if value is None)
    null_fraction = (nulls / feature_values) if feature_values else None
    if null_fraction is None:
        reasons.append('missing_features')
    elif null_fraction > policy.max_null_fraction:
        reasons.append('high_null_fraction')
    rates = [row['native_rate_hz'] for row in rows
             if type(row.get('native_rate_hz')) in (int, float)]
    rate_ok = bool(rates) and all(policy.min_rate_hz <= rate <= policy.max_rate_hz for rate in rates)
    if not rate_ok:
        reasons.append('native_rate_out_of_bounds')
    gaps = [row.get('max_gap_us', 0) for row in rows]
    max_gap = max(gaps) if gaps else 0
    if max_gap > policy.max_gap_us:
        reasons.append('large_gap')
    speeds = [row['features']['speed_rpm_mean'] for row in rows
              if (row.get('features') or {}).get('speed_rpm_mean') is not None]
    rpm_mean = math.fsum(speeds) / len(speeds) if speeds else None
    rpm_std = None
    rpm_cv = None
    if speeds:
        rpm_std = math.sqrt(math.fsum((speed - rpm_mean) ** 2 for speed in speeds) / len(speeds))
        if rpm_mean:
            rpm_cv = rpm_std / abs(rpm_mean)
    presence = {}
    for sensor in (2, 3, 4, 5):
        present = sum(1 for row in rows
                      if (row.get('channel_samples') or {}).get(str(sensor), 0) > 0)
        presence[str(sensor)] = present
    standstill = sum(1 for row in rows if (row.get('flags') or {}).get('standstill'))
    return dict(session_id=session['session_id'], class_code=session['class_code'],
                boot=session['boot'], start_us=session['start_us'], end_us=session['end_us'],
                duration_s=(session['end_us'] - session['start_us']) / 1e6,
                pwm_steps=list(session['pwm_steps']), windows=windows,
                null_fraction=null_fraction, rate_min=min(rates) if rates else None,
                rate_max=max(rates) if rates else None, max_gap_us=max_gap,
                rpm_mean=rpm_mean, rpm_std=rpm_std, rpm_cv=rpm_cv,
                standstill_windows=standstill, channel_presence=presence,
                verdict='usable' if not reasons else 'review', reasons=reasons)


def assign_phases(rows, phases_by_session):
    """Return the PWM percentage for every window, or None for transition windows.

    ``phases_by_session`` maps a session id to (duty_percent, start_us, end_us)
    tuples. A window gets a duty only when it is fully inside one phase, so a
    window crossing a ramp between PWM steps is not attributed to either step.
    """
    out = []
    for row in rows:
        session_id = row.get('session_id')
        phases = phases_by_session.get(session_id) if session_id else None
        duty = None
        if phases:
            start, end = row.get('start_us'), row.get('end_us')
            if type(start) is not int or type(end) is not int:
                raise ValueError('Window start_us/end_us must be integers')
            for phase_duty, phase_start, phase_end in phases:
                if phase_start <= start and end <= phase_end:
                    duty = phase_duty
                    break
        out.append(duty)
    return out
