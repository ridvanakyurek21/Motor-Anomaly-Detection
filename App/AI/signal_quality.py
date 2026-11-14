"""Per-session signal-quality intervals for recorded bench sessions.

Recorded data is kept; unreliable moments are *marked* so the dataset builder
can use the rest of the session:

* ``encoder_dropout`` - the motor draws normal current on a healthy 12 V bus but
  the encoder reports far below the phase's own speed (both channels silent:
  loose encoder VCC/GND contact).  Only speed-derived features are unreliable,
  so affected windows keep their vibration/current/thermal features and have
  the speed-derived ones masked (``RPM_FEATURES``).
* ``encoder_implausible`` - the encoder reports a speed the motor cannot have
  for the commanded duty (reverse direction, or far above the no-load speed):
  PWM noise coupled into dead encoder lines.  Speed features are masked.
* ``supply_loss`` - the INA226 bus voltage drops below ``min_supply_v``: the
  motor is not at the commanded operating point, the window is excluded.
* ``sensor_error`` - ADXL345/INA226/BME280 samples with a non-zero status
  (e.g. intermittent I2C1 lock): the window is excluded.

Everything here is pure Python over plain tuples so the recorder, the backfill
tool and the dataset builder share one definition and it can be unit-tested
without a database.
"""
from bisect import bisect_right
from dataclasses import dataclass, asdict

SENSOR_ADXL, SENSOR_INA, SENSOR_BME, SENSOR_ENCODER = 1, 2, 4, 5

# Features whose value depends on the encoder speed (see App/AI/features.py).
RPM_FEATURES = ('speed_rpm_mean', 'speed_rpm_std', 'speed_ripple',
                'vib_amp_1x_rpm', 'vib_ratio_2x_1x_rpm', 'current_per_rpm')
MASK_REASONS = ('encoder_dropout', 'encoder_implausible')
EXCLUDE_REASONS = ('supply_loss', 'sensor_error')
REASONS = MASK_REASONS + EXCLUDE_REASONS
SCHEMA = 'signal-quality-v1'


@dataclass(frozen=True)
class QualityParams:
    spinup_us: int = 3_000_000      # ignore encoder speed right after a duty step
    rpm_ratio: float = 0.5          # dropout: rpm below this fraction of the phase reference
    reference_quantile: float = 0.9  # phase reference speed = this quantile of encoder rpm
    min_reference_rpm: float = 5.0  # reference below this -> encoder silent for the phase
    min_running_a: float = 0.015    # motor counts as running above this current
    min_supply_v: float = 11.0      # bus voltage below this -> supply loss
    pad_us: int = 500_000           # widen each flagged sample into an interval
    no_load_rpm: float = 112.0      # output-shaft no-load speed at 100 % duty (fit, nameplate 110)
    max_speed_ratio: float = 1.5    # |rpm| above this x duty-scaled no-load speed is implausible
    reverse_rpm: float = 5.0        # rpm below -this while driven forward is implausible

    def dictionary(self):
        return asdict(self)


def _quantile(sorted_values, q):
    if not sorted_values:
        return None
    return sorted_values[int(round(q * (len(sorted_values) - 1)))]


def _merge(times, reason, pad_us):
    out = []
    for t in sorted(times):
        start, end = t - pad_us, t + pad_us
        if out and start <= out[-1]['end_us']:
            out[-1]['end_us'] = max(out[-1]['end_us'], end)
        else:
            out.append(dict(start_us=start, end_us=end, reason=reason))
    return out


def detect_intervals(phases, encoder, ina, sensor_errors=(), params=None):
    """Return merged quality intervals.

    phases:        iterable of (duty_percent, start_us, end_us)
    encoder:       iterable of (timestamp_us, rpm) for status-0 encoder samples
    ina:           iterable of (timestamp_us, current_a, bus_voltage_v) for status-0 INA samples
    sensor_errors: iterable of (timestamp_us, sensor_id) for non-zero-status ADXL/INA/BME samples
    """
    p = params or QualityParams()
    encoder = sorted(encoder)
    ina = sorted(ina)
    ina_times = [row[0] for row in ina]
    flagged = {reason: [] for reason in REASONS}
    for duty, start, end in phases:
        flagged['sensor_error'].extend(t for t, _ in sensor_errors if start <= t <= end)
        flagged['supply_loss'].extend(t for t, _, v in ina if start <= t <= end and v < p.min_supply_v)
        if not duty:
            continue
        window = [(t, rpm) for t, rpm in encoder if start + p.spinup_us <= t <= end]
        ceiling = p.max_speed_ratio * p.no_load_rpm * abs(duty) / 100.0
        sign = 1 if duty > 0 else -1
        plausible = [(t, rpm) for t, rpm in window
                     if sign * rpm >= -p.reverse_rpm and abs(rpm) <= ceiling]
        flagged['encoder_implausible'].extend(
            t for t, rpm in window if not (sign * rpm >= -p.reverse_rpm and abs(rpm) <= ceiling))
        reference = _quantile(sorted(abs(rpm) for _, rpm in plausible), p.reference_quantile) or 0.0
        for t, rpm in plausible:
            i = bisect_right(ina_times, t) - 1
            if i < 0:
                continue
            _, current, voltage = ina[i]
            running = current >= p.min_running_a and voltage >= p.min_supply_v
            if not running:
                continue  # not an encoder problem: motor stopped or supply lost
            if reference < p.min_reference_rpm or abs(rpm) < p.rpm_ratio * reference:
                flagged['encoder_dropout'].append(t)
    intervals = []
    for reason in REASONS:
        intervals.extend(_merge(flagged[reason], reason, p.pad_us))
    return sorted(intervals, key=lambda item: (item['start_us'], item['reason']))


def phase_summary(phases, intervals):
    """Fraction of each phase covered by each reason (for reporting / gating)."""
    out = []
    for duty, start, end in phases:
        length = max(1, end - start)
        cover = {}
        for item in intervals:
            overlap = min(end, item['end_us']) - max(start, item['start_us'])
            if overlap > 0:
                cover[item['reason']] = cover.get(item['reason'], 0) + overlap
        out.append(dict(duty_percent=duty, **{reason: round(cover.get(reason, 0) / length, 4)
                                              for reason in REASONS}))
    return out


def window_reasons(start_us, end_us, intervals):
    return sorted({item['reason'] for item in intervals
                   if item['start_us'] < end_us and start_us < item['end_us']})


def apply_to_record(record, intervals, mask_speed=True):
    """Mask or exclude one labelled dataset record in place; return the reasons hit.

    ``mask_speed=False`` is used for sessions whose *label* is the encoder fault:
    there a silent encoder is the condition being recorded, not a defect.
    """
    reasons = window_reasons(record['start_us'], record['end_us'], intervals)
    if not mask_speed:
        reasons = [reason for reason in reasons if reason not in MASK_REASONS]
    if not reasons:
        return reasons
    record['quality_reasons'] = reasons
    if set(reasons) & set(EXCLUDE_REASONS):
        record['label_status'] = 'excluded_quality'
        return reasons
    features = record.get('features') or {}
    null_reasons = record.setdefault('null_reasons', {})
    if not isinstance(null_reasons, dict):
        null_reasons = record['null_reasons'] = {}
    for name in RPM_FEATURES:
        if name in features:
            features[name] = None
            null_reasons[name] = 'encoder_dropout'
    if 'null_count' in record:
        record['null_count'] = sum(1 for value in features.values() if value is None)
    return reasons


def load_signals(con, device, boot, start_us, end_us):
    """Read encoder/INA/error tuples for one session from the bench SQLite store."""
    rows = con.execute(
        'select sensor, status, timestamp_us, v0, v1 from samples '
        'where device=? and boot=? and timestamp_us>=? and timestamp_us<=? and sensor in (1,2,4,5)',
        (device, boot, start_us, end_us)).fetchall()
    encoder, ina, errors = [], [], []
    for sensor, status, t, v0, v1 in rows:
        if status:
            if sensor in (SENSOR_ADXL, SENSOR_INA, SENSOR_BME):
                errors.append((t, sensor))
            continue
        if sensor == SENSOR_ENCODER:
            encoder.append((t, v0 / 1000.0))
        elif sensor == SENSOR_INA:
            ina.append((t, v0 / 1_000_000.0, v1 / 1000.0))
    return encoder, ina, errors


def raw_phases(raw_doc):
    return [(int(item['duty_percent']), int(item['start_device_ms']) * 1000,
             int(item['end_device_ms']) * 1000) for item in raw_doc.get('phases') or []]


def quality_block(con, device, raw_doc, params=None):
    """Compute the ``quality`` block stored in a raw session document."""
    p = params or QualityParams()
    phases = raw_phases(raw_doc)
    if not phases:
        return dict(schema=SCHEMA, params=p.dictionary(), intervals=[], phases=[])
    start = min(item[1] for item in phases)
    end = max(item[2] for item in phases)
    encoder, ina, errors = load_signals(con, device, raw_doc['boot'], start, end)
    intervals = detect_intervals(phases, encoder, ina, errors, p)
    return dict(schema=SCHEMA, params=p.dictionary(), intervals=intervals,
                phases=phase_summary(phases, intervals))
