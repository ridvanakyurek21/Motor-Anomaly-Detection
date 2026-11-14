"""Virtual encoder: estimate the output-shaft speed without an encoder.

Since setup S4 (14 Nov 2026) the motor has no encoder.  The speed of the
JGB37-520 follows the effective armature voltage ``duty * V_bus`` closely, so
the speed is estimated from the INA226 bus voltage and the commanded duty with
a curve fitted on healthy windows recorded while the encoder still worked:

    rpm = a + b * V_eff + c * V_eff**2,   V_eff = duty/100 * V_bus

Current is deliberately *not* used.  In the encoder-era data the current varies
between sessions (26..62 mA at 40 %) for reasons other than load, and higher-
current sessions are slightly *faster*; a fitted current term therefore has
the unphysical sign and would report a braked motor as speeding up.  A correct
load term needs the winding resistance (not measured).  Consequence: the
estimate does not see a load-induced slowdown; it is the no-fault operating
speed for the applied voltage.  Estimated values are marked
``speed_source='virtual'`` in the dataset and never replace a real encoder
reading.
"""
import json
from pathlib import Path

SCHEMA = 'virtual-speed-v1'
MIN_SUPPLY_V = 11.0
MIN_RUNNING_A = 0.015
# filled features (speed_rpm_std / speed_ripple / *_1x_rpm cannot be estimated)
FILLED = ('speed_rpm_mean', 'current_per_rpm')


def effective_voltage(pwm, voltage):
    return abs(pwm) / 100.0 * voltage


def _solve(a, b):
    n = len(a)
    m = [row[:] + [value] for row, value in zip(a, b)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        if abs(m[col][col]) < 1e-12:
            raise ValueError('singular fit: need windows at >= 3 duty levels')
        for r in range(n):
            if r != col:
                k = m[r][col] / m[col][col]
                m[r] = [x - k * y for x, y in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit(samples):
    """samples: iterable of (pwm, voltage_v, rpm) -> coefficient list [a, b, c]."""
    xs, ys = [], []
    for pwm, voltage, rpm in samples:
        v = effective_voltage(pwm, voltage)
        xs.append((1.0, v, v * v))
        ys.append(abs(rpm))
    if len(xs) < 3:
        raise ValueError('not enough samples to fit the virtual encoder')
    a = [[sum(x[i] * x[j] for x in xs) for j in range(3)] for i in range(3)]
    b = [sum(x[i] * y for x, y in zip(xs, ys)) for i in range(3)]
    return _solve(a, b)


def estimate(coefficients, pwm, voltage, current=None):
    """Estimated |rpm|, or None outside the fitted operating range."""
    if not pwm or voltage is None or voltage < MIN_SUPPLY_V:
        return None
    if current is not None and current < MIN_RUNNING_A:
        return None  # motor not driven (stalled / open circuit): no estimate
    v = effective_voltage(pwm, voltage)
    a, b, c = coefficients
    return max(0.0, a + b * v + c * v * v)


def load(path):
    path = Path(path)
    if not path.exists():
        return None
    model = json.loads(path.read_text())
    if model.get('schema') != SCHEMA:
        raise ValueError('unexpected virtual speed model schema: ' + str(model.get('schema')))
    return model


def apply_to_record(record, model):
    """Fill missing speed features of one labelled record in place; True if filled.

    Only windows with *no* speed reading are filled; a real encoder value is
    never replaced.  Encoder-fault sessions are left alone by the caller.
    """
    features = record.get('features') or {}
    if features.get('speed_rpm_mean') is not None:
        return False
    rpm = estimate(model['coefficients'], record.get('pwm_percent'),
                   features.get('voltage_mean'), features.get('current_mean'))
    if rpm is None:
        return False
    features['speed_rpm_mean'] = rpm
    current = features.get('current_mean')
    if current is not None and rpm > 0:
        features['current_per_rpm'] = current / rpm
    nulls = record.get('null_reasons')
    if isinstance(nulls, dict):
        for name in FILLED:
            if features.get(name) is not None:
                nulls.pop(name, None)
    record['speed_source'] = 'virtual'
    if 'null_count' in record:
        record['null_count'] = sum(1 for value in features.values() if value is None)
    return True
