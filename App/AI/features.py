"""Descriptive Faz B features for 10 s ADXL windows (standard library only).

Input is the dict produced by :mod:`App.AI.timebase`: ``x_raw``/``y_raw``/
``z_raw`` on a 100 Hz grid plus timestamped samples of the slow channels
(2 INA226, 3 NTC, 4 BME280, 5 encoder). Output is a flat dictionary of
descriptive numbers with explicit units, a null-reason map and validity flags.

Raw ADXL counts are not calibrated here: no health label, fault class, model
compatibility or training eligibility is produced.

Spectral contract
-----------------
* ``rfft`` is an exact mixed-radix (2/3/5) real transform of the 1000-sample
  grid, so bins sit on 0.1 Hz and no zero padding is used.
* A symmetric Hann window is applied after removing each axis mean. Band power
  is the sum of the three axes' one-sided power spectra.
* Only 0.5-50 Hz is analysed: DC and the Nyquist bin are excluded, so the six
  band fractions sum to one by construction.
* The 35-50 Hz band is alias contaminated at fs = 100 Hz (the 55 Hz gear mesh
  folds to 45 Hz). It is reported for completeness and must not be read as
  gear or bearing diagnosis.
* Harmonic amplitudes are evaluated with a windowed DFT at the exact frequency
  instead of a single FFT bin, so 1.83 Hz is not split between bins 18 and 19.
* The rpm-relative harmonic uses the encoder mean speed: 1x = |rpm| / 60. It is
  only defined when |rpm| is inside the analysis band (30..1499 rpm), because
  a stopped motor has no meaningful order frequency.
"""
import math
from functools import lru_cache

SCHEMA = 'faz-b-features-v1'
FEATURE_SET = 'faz-b-v1'
FS_HZ = 100.0

# Analysis bands in Hz; contiguous over 0.5-50 Hz, lower edge included.
BANDS = ((0.5, 2.0), (2.0, 5.0), (5.0, 10.0), (10.0, 20.0), (20.0, 35.0), (35.0, 50.0))
BAND_NAMES = ('vib_band_frac_0_2', 'vib_band_frac_2_5', 'vib_band_frac_5_10',
              'vib_band_frac_10_20', 'vib_band_frac_20_35', 'vib_band_frac_35_50')
BAND_LIMITS_HZ = (0.5, 50.0)

# Nominal shaft orders from the JGB37-520 nameplate (110 rpm -> 1.83 Hz).
HARMONIC_HZ = (1.83, 3.66, 5.49)
HARMONIC_NAMES = ('vib_amp_1x', 'vib_amp_2x', 'vib_amp_3x')
RATIO_NAMES = ('vib_ratio_2x_1x', 'vib_ratio_3x_1x')

ENCODER_CPR = 3960.0     # x4 counts per output revolution (nameplate default)
SPEED_BLOCK_S = 0.5      # block length for position-derived speed spread
RPM_GATE_MIN = 30.0       # 0.5 Hz, the lower analysis edge
RPM_GATE_MAX = 1499.0     # 2x = rpm/30 must stay below the 50 Hz Nyquist edge
RATIO_FLOOR_COUNT = 0.01  # division guard only; not a noise threshold
STANDSTILL_RPM = 5.0
LOW_SIGNAL_COUNT = 1.0    # one raw ADXL LSB; a descriptive flag, not a label

SENSOR_CURRENT = 2
SENSOR_NTC = 3
SENSOR_BME = 4
SENSOR_ENCODER = 5


def _spec(group, unit, requires, description, null_when):
    return dict(group=group, unit=unit, requires=list(requires),
                description=description, null_when=null_when)


FEATURE_SPECS = {
    # Vibration time domain (raw, uncalibrated counts).
    'vib_rms_x': _spec('vibration_time', 'raw_count', (1,),
                       'Demeaned x-axis RMS over the window', 'never'),
    'vib_rms_y': _spec('vibration_time', 'raw_count', (1,),
                       'Demeaned y-axis RMS over the window', 'never'),
    'vib_rms_z': _spec('vibration_time', 'raw_count', (1,),
                       'Demeaned z-axis RMS over the window', 'never'),
    'vib_kurtosis_x': _spec('vibration_time', 'dimensionless', (1,),
                            'Pearson kurtosis of demeaned x (Gaussian = 3)', 'zero_vibration'),
    'vib_kurtosis_y': _spec('vibration_time', 'dimensionless', (1,),
                            'Pearson kurtosis of demeaned y (Gaussian = 3)', 'zero_vibration'),
    'vib_kurtosis_z': _spec('vibration_time', 'dimensionless', (1,),
                            'Pearson kurtosis of demeaned z (Gaussian = 3)', 'zero_vibration'),
    'vib_crest_x': _spec('vibration_time', 'dimensionless', (1,),
                         'max |x| divided by RMS (sine = sqrt(2))', 'zero_vibration'),
    'vib_crest_y': _spec('vibration_time', 'dimensionless', (1,),
                         'max |y| divided by RMS (sine = sqrt(2))', 'zero_vibration'),
    'vib_crest_z': _spec('vibration_time', 'dimensionless', (1,),
                         'max |z| divided by RMS (sine = sqrt(2))', 'zero_vibration'),
    'vib_zcr_x': _spec('vibration_time', '1/s', (1,),
                       'Demeaned x zero crossings per second', 'never'),
    'vib_zcr_y': _spec('vibration_time', '1/s', (1,),
                       'Demeaned y zero crossings per second', 'never'),
    'vib_zcr_z': _spec('vibration_time', '1/s', (1,),
                       'Demeaned z zero crossings per second', 'never'),
    # Band power.
    'vib_power_total': _spec('vibration_band', 'raw_count^2', (1,),
                             'Mean-square vibration power over 0.5-50 Hz (three axes)',
                             'never'),
    'vib_band_frac_0_2': _spec('vibration_band', 'fraction', (1,),
                               'Share of 0.5-50 Hz power in the 0.5-2 Hz band',
                               'zero_vibration'),
    'vib_band_frac_2_5': _spec('vibration_band', 'fraction', (1,),
                               'Share of 0.5-50 Hz power in the 2-5 Hz band',
                               'zero_vibration'),
    'vib_band_frac_5_10': _spec('vibration_band', 'fraction', (1,),
                                'Share of 0.5-50 Hz power in the 5-10 Hz band',
                                'zero_vibration'),
    'vib_band_frac_10_20': _spec('vibration_band', 'fraction', (1,),
                                 'Share of 0.5-50 Hz power in the 10-20 Hz band',
                                 'zero_vibration'),
    'vib_band_frac_20_35': _spec('vibration_band', 'fraction', (1,),
                                 'Share of 0.5-50 Hz power in the 20-35 Hz band',
                                 'zero_vibration'),
    'vib_band_frac_35_50': _spec('vibration_band', 'fraction', (1,),
                                 'Share of 0.5-50 Hz power in the 35-50 Hz band; '
                                 'alias contaminated (55 Hz gear mesh -> 45 Hz)',
                                 'zero_vibration'),
    # Harmonics: fixed nameplate orders and rpm-relative orders.
    'vib_amp_1x': _spec('vibration_harmonic', 'raw_count', (1,),
                        'Resultant single-sided amplitude at 1.83 Hz', 'never'),
    'vib_amp_2x': _spec('vibration_harmonic', 'raw_count', (1,),
                        'Resultant single-sided amplitude at 3.66 Hz', 'never'),
    'vib_amp_3x': _spec('vibration_harmonic', 'raw_count', (1,),
                        'Resultant single-sided amplitude at 5.49 Hz', 'never'),
    'vib_ratio_2x_1x': _spec('vibration_harmonic', 'dimensionless', (1,),
                             '2x amplitude divided by 1x amplitude',
                             '1x below division floor'),
    'vib_ratio_3x_1x': _spec('vibration_harmonic', 'dimensionless', (1,),
                             '3x amplitude divided by 1x amplitude',
                             '1x below division floor'),
    'vib_amp_1x_rpm': _spec('vibration_harmonic', 'raw_count', (1, 5),
                            'Resultant amplitude at |rpm|/60 (encoder order 1x)',
                            'missing encoder or speed outside 30-1499 rpm'),
    'vib_ratio_2x_1x_rpm': _spec('vibration_harmonic', 'dimensionless', (1, 5),
                                 'Rpm-relative 2x/1x amplitude ratio',
                                 'missing encoder, speed gate or 1x floor'),
    # Spectral shape of the summed three-axis spectrum.
    'vib_spectral_centroid': _spec('vibration_shape', 'Hz', (1,),
                                   'Power-weighted mean frequency over 0.5-50 Hz',
                                   'zero_vibration'),
    'vib_spectral_entropy': _spec('vibration_shape', 'fraction', (1,),
                                  'Normalised spectral entropy over 0.5-50 Hz (0-1)',
                                  'zero_vibration'),
    'vib_peak_frequency': _spec('vibration_shape', 'Hz', (1,),
                                'Interpolated frequency of the largest spectral peak',
                                'zero_vibration'),
    'vib_spectral_flatness': _spec('vibration_shape', 'fraction', (1,),
                                   'Geometric over arithmetic mean of band power (0-1)',
                                   'zero_vibration'),
    # Current and supply.
    'current_mean': _spec('current', 'A', (2,), 'Mean INA226 current in the window',
                          'missing channel 2'),
    'current_std': _spec('current', 'A', (2,), 'Population standard deviation of current',
                         'missing channel 2'),
    'current_peak': _spec('current', 'A', (2,), 'Largest absolute current sample',
                          'missing channel 2'),
    'voltage_mean': _spec('current', 'V', (2,), 'Mean INA226 bus voltage',
                          'missing channel 2'),
    'current_per_rpm': _spec('current', 'A/RPM', (2, 5), 'Mean current per mean |rpm|',
                             'missing channel 2/5 or speed outside 30-1499 rpm'),
    'thermal_motor_mean': _spec('thermal', 'degC', (3,), 'Mean NTC motor temperature',
                                'missing channel 3'),
    'thermal_ambient_mean': _spec('thermal', 'degC', (4,), 'Mean BME280 ambient temperature',
                                  'missing channel 4'),
    'thermal_rise': _spec('thermal', 'degC', (3, 4), 'NTC mean minus ambient mean',
                          'missing channel 3 or 4'),
    'thermal_slope': _spec('thermal', 'degC/min', (3,),
                           'Least-squares NTC slope over the window',
                           'fewer than 3 samples or under 5 s span'),
    # Speed from the encoder channel.
    'speed_rpm_mean': _spec('speed', 'RPM', (5,),
                            'Signed mean speed from encoder position counts',
                            'missing channel 5'),
    'speed_rpm_std': _spec('speed', 'RPM', (5,),
                           'Population standard deviation of 0.5 s block speeds '
                           '(rpm field fallback when positions are absent)',
                           'missing channel 5'),
    'speed_ripple': _spec('speed', 'fraction', (5,),
                          '(max - min) / |mean| of 0.5 s block speeds',
                          'missing channel 5 or |mean| below 5 rpm'),
}
FEATURE_ORDER = tuple(FEATURE_SPECS)


# ---------------------------------------------------------------------------
# FFT and spectra
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _twiddle(n):
    return [complex(math.cos(-2.0 * math.pi * k / n), math.sin(-2.0 * math.pi * k / n))
            for k in range(n)]


@lru_cache(maxsize=None)
def _hann(n):
    if n < 2:
        return [1.0]
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)) for i in range(n)]


def _dft_direct(values):
    n = len(values)
    table = _twiddle(n)
    out = [0j] * n
    for k in range(n):
        total = 0j
        for j in range(n):
            total += values[j] * table[(k * j) % n]
        out[k] = total
    return out


def _fft(values):
    """Complex mixed-radix FFT; exact for any length built from 2, 3 and 5."""
    n = len(values)
    if n <= 10:
        return _dft_direct(values)
    if n % 2 == 0:
        radix = 2
    elif n % 3 == 0:
        radix = 3
    elif n % 5 == 0:
        radix = 5
    else:
        raise ValueError('FFT length must factor into 2, 3 and 5: ' + str(n))
    m = n // radix
    subs = [_fft(values[j::radix]) for j in range(radix)]
    root = _twiddle(n)
    sub_root = _twiddle(radix)
    out = [0j] * n
    for k in range(m):
        terms = [subs[j][k] * root[(j * k) % n] for j in range(radix)]
        for q in range(radix):
            total = 0j
            for j in range(radix):
                total += terms[j] * sub_root[(q * j) % radix]
            out[k + q * m] = total
    return out


def rfft(values):
    """Real-input one-sided FFT of an even-length sequence (length n/2 + 1)."""
    n = len(values)
    if n < 2 or n % 2:
        raise ValueError('rfft requires an even length of at least two')
    half = n // 2
    packed = [complex(values[2 * i], values[2 * i + 1]) for i in range(half)]
    spectrum = _fft(packed)
    root = _twiddle(n)
    out = [0j] * (half + 1)
    for k in range(half + 1):
        zk = spectrum[k % half]
        zn = spectrum[(half - k) % half].conjugate()
        out[k] = 0.5 * (zk + zn) - 0.5j * root[k] * (zk - zn)
    return out


def power_spectrum(values):
    """One-sided power per bin (count^2) with Hann correction; length n/2+1."""
    n = len(values)
    if n < 8 or n % 2:
        raise ValueError('At least eight even samples required for a spectrum')
    mean = math.fsum(values) / n
    window = _hann(n)
    windowed = [(values[i] - mean) * window[i] for i in range(n)]
    spectrum = rfft(windowed)
    window_square = math.fsum(w * w for w in window) / n
    scale = 1.0 / (n * n * window_square)
    powers = [0.0] * (n // 2 + 1)
    powers[0] = abs(spectrum[0]) ** 2 * scale
    for k in range(1, n // 2):
        powers[k] = 2.0 * abs(spectrum[k]) ** 2 * scale
    powers[n // 2] = abs(spectrum[-1]) ** 2 * scale
    return powers


@lru_cache(maxsize=None)
def _analysis_bins(n, fs_hz):
    low, high = BAND_LIMITS_HZ
    return tuple(k for k in range(n // 2 + 1) if low <= k * fs_hz / n < high)


def band_powers(powers, fs_hz):
    """Sum power per contiguous band over the analysis range (0.5-50 Hz)."""
    n = (len(powers) - 1) * 2
    totals = [0.0] * len(BANDS)
    for k in _analysis_bins(n, fs_hz):
        frequency = k * fs_hz / n
        for index, (low, high) in enumerate(BANDS):
            if low <= frequency < high:
                totals[index] += powers[k]
                break
    return dict(zip(BAND_NAMES, totals))


def tone_amplitude(values, frequency_hz, fs_hz):
    """Single-sided amplitude of a tone at an exact frequency (windowed DFT)."""
    if not 0.0 < frequency_hz < fs_hz / 2.0:
        raise ValueError('Tone frequency must lie inside (0, Nyquist)')
    n = len(values)
    mean = math.fsum(values) / n
    window = _hann(n)
    step = complex(math.cos(-2.0 * math.pi * frequency_hz / fs_hz),
                   math.sin(-2.0 * math.pi * frequency_hz / fs_hz))
    accum = 0j
    z = 1 + 0j
    for i in range(n):
        accum += (values[i] - mean) * window[i] * z
        z *= step
    return 2.0 * abs(accum) / math.fsum(window)


# ---------------------------------------------------------------------------
# Time-domain statistics
# ---------------------------------------------------------------------------
def _demean(values):
    mean = math.fsum(values) / len(values)
    return [value - mean for value in values]


def _rms(values):
    return math.sqrt(math.fsum(value * value for value in values) / len(values))


def _kurtosis(values):
    n = len(values)
    mean = math.fsum(values) / n
    second = math.fsum((value - mean) ** 2 for value in values) / n
    if second <= 0.0:
        return None
    fourth = math.fsum((value - mean) ** 4 for value in values) / n
    return fourth / (second * second)


def _crest(values, rms):
    if rms <= 0.0:
        return None
    return max(abs(value) for value in values) / rms


def _zero_cross_rate(values, duration_s):
    crossings = sum(1 for a, b in zip(values, values[1:]) if (a < 0.0) != (b < 0.0))
    return crossings / duration_s


def _spectral_shape(powers, fs_hz):
    n = (len(powers) - 1) * 2
    bins = _analysis_bins(n, fs_hz)
    frequencies = [k * fs_hz / n for k in bins]
    values = [powers[k] for k in bins]
    total = math.fsum(values)
    if total <= 0.0:
        return dict(centroid=None, entropy=None, peak=None, flatness=None)
    centroid = math.fsum(f * p for f, p in zip(frequencies, values)) / total
    probabilities = [p / total for p in values]
    entropy = -math.fsum(p * math.log(p) for p in probabilities if p > 0.0)
    if len(values) > 1:
        entropy /= math.log(len(values))
    else:
        entropy = None
    index = max(range(len(values)), key=lambda i: values[i])
    peak = frequencies[index]
    if 0 < index < len(values) - 1:
        low = math.log(values[index - 1] + 1e-300)
        mid = math.log(values[index] + 1e-300)
        high = math.log(values[index + 1] + 1e-300)
        denominator = low - 2.0 * mid + high
        if denominator != 0.0:
            delta = 0.5 * (low - high) / denominator
            if -0.5 <= delta <= 0.5:
                peak += delta * fs_hz / n
    flatness = math.exp(math.fsum(math.log(p + 1e-300) for p in values) / len(values)) / (total / len(values))
    return dict(centroid=centroid, entropy=entropy, peak=peak, flatness=flatness)


# ---------------------------------------------------------------------------
# Slow channels
# ---------------------------------------------------------------------------
def _channel_rows(window, sensor):
    channels = window.get('channels') or {}
    rows = channels.get(sensor)
    if rows is None:
        rows = channels.get(str(sensor))
    return list(rows or [])


def _values(rows, key):
    out = []
    for row in rows:
        values = row.get('values') or {}
        value = values.get(key)
        if value is None:
            continue
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Non-finite ' + key + ' channel value')
        out.append(float(value))
    return out


def _mean_std(values):
    n = len(values)
    mean = math.fsum(values) / n
    variance = math.fsum((value - mean) ** 2 for value in values) / n
    return mean, math.sqrt(variance)


def _slope_per_minute(rows):
    points = []
    for row in rows:
        value = (row.get('values') or {}).get('temperature_c')
        if value is None:
            continue
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Non-finite thermal channel value')
        points.append((int(row['timestamp_us']), float(value)))
    if len(points) < 3:
        return None
    points.sort()
    span = points[-1][0] - points[0][0]
    if span < 5_000_000:
        return None
    origin = points[0][0]
    xs = [(stamp - origin) / 60_000_000.0 for stamp, _ in points]
    ys = [value for _, value in points]
    mean_x = math.fsum(xs) / len(xs)
    mean_y = math.fsum(ys) / len(ys)
    numerator = math.fsum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    denominator = math.fsum((x - mean_x) ** 2 for x in xs)
    if denominator <= 0.0:
        return None
    return numerator / denominator


def _encoder_speed(rows):
    """Signed speed from cumulative encoder position; rpm field is a fallback.

    The firmware rpm field is a per-sample estimate over a 20 Hz interval and
    spikes at low speed. Position deltas over the whole window are stable, so
    the mean comes from first/last position; the spread uses 0.5 s block speeds
    to reduce count quantisation. When positions are absent the old rpm field
    is used unchanged.
    """
    points = []
    for row in rows:
        values = row.get('values') or {}
        position = values.get('position_counts')
        stamp = row.get('timestamp_us')
        if position is None or type(stamp) is not int:
            continue
        if type(position) not in (int, float) or not math.isfinite(position):
            raise ValueError('Non-finite encoder position')
        points.append((stamp, float(position)))
    if len(points) >= 2:
        points.sort()
        span = (points[-1][0] - points[0][0]) / 1e6
        if span > 0:
            mean = (points[-1][1] - points[0][1]) / span * 60.0 / ENCODER_CPR
            blocks = []
            block_start = points[0]
            for stamp, position in points[1:]:
                dt = (stamp - block_start[0]) / 1e6
                if dt >= SPEED_BLOCK_S:
                    blocks.append((position - block_start[1]) / dt * 60.0 / ENCODER_CPR)
                    block_start = (stamp, position)
            if len(blocks) >= 2:
                block_mean = math.fsum(blocks) / len(blocks)
                std = math.sqrt(math.fsum((value - block_mean) ** 2 for value in blocks)
                                / len(blocks))
                ripple = ((max(blocks) - min(blocks)) / abs(mean)) if mean else None
            else:
                std = 0.0
                ripple = 0.0 if mean else None
            return dict(mean=mean, std=std, ripple=ripple, source='position')
    speeds = _values(rows, 'rpm')
    if not speeds:
        return None
    mean, std = _mean_std(speeds)
    ripple = ((max(speeds) - min(speeds)) / abs(mean)) if mean else None
    return dict(mean=mean, std=std, ripple=ripple, source='rpm_field')


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def _validate_window(window):
    if not isinstance(window, dict):
        raise ValueError('Window dict required')
    axes = []
    for key in ('x_raw', 'y_raw', 'z_raw'):
        values = window.get(key)
        if not isinstance(values, (list, tuple)) or not values:
            raise ValueError('Missing vibration axis: ' + key)
        for value in values:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Non-finite vibration sample in ' + key)
        axes.append([float(value) for value in values])
    if not len(axes[0]) == len(axes[1]) == len(axes[2]):
        raise ValueError('Vibration axes must have equal length')
    n = len(axes[0])
    if n < 8 or n % 2:
        raise ValueError('An even sample count of at least eight is required')
    fs_hz = window.get('grid_hz', FS_HZ)
    if type(fs_hz) not in (int, float) or not math.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError('Positive finite grid_hz required')
    fs_hz = float(fs_hz)
    if window.get('samples') is not None and window['samples'] != n:
        raise ValueError('Window samples field disagrees with the data length')
    return axes, n, fs_hz


def extract_features(window):
    """Return one descriptive feature row for a timebase window."""
    axes, n, fs_hz = _validate_window(window)
    duration = n / fs_hz
    features = {}
    reasons = {}

    def put(name, value, reason='unavailable'):
        if value is None:
            features[name] = None
            reasons[name] = reason
        else:
            if not math.isfinite(value):
                raise ValueError('Non-finite feature computed: ' + name)
            features[name] = float(value)

    # --- time domain -------------------------------------------------------
    demeaned = [_demean(axis) for axis in axes]
    rms = [_rms(axis) for axis in demeaned]
    vector_rms = math.sqrt(math.fsum(value * value for value in rms))
    for suffix, axis, value in zip('xyz', demeaned, rms):
        put('vib_rms_' + suffix, value)
        put('vib_kurtosis_' + suffix, _kurtosis(axis), 'zero_vibration')
        put('vib_crest_' + suffix, _crest(axis, value), 'zero_vibration')
        put('vib_zcr_' + suffix, _zero_cross_rate(axis, duration))

    # --- band power --------------------------------------------------------
    spectra = [power_spectrum(axis) for axis in axes]
    total = [sum(parts) for parts in zip(*spectra)]
    bands = band_powers(total, fs_hz)
    band_total = math.fsum(bands.values())
    put('vib_power_total', band_total)
    for name in BAND_NAMES:
        put(name, (bands[name] / band_total) if band_total > 0.0 else None,
            'zero_vibration')

    # --- spectral shape ----------------------------------------------------
    shape = _spectral_shape(total, fs_hz)
    put('vib_spectral_centroid', shape['centroid'], 'zero_vibration')
    put('vib_spectral_entropy', shape['entropy'], 'zero_vibration')
    put('vib_peak_frequency', shape['peak'], 'zero_vibration')
    put('vib_spectral_flatness', shape['flatness'], 'zero_vibration')

    # --- speed first: gates depend on it -----------------------------------
    speed_rows = _channel_rows(window, SENSOR_ENCODER)
    speed = _encoder_speed(speed_rows)
    rpm_mean = None
    if speed is not None:
        rpm_mean = speed['mean']
        put('speed_rpm_mean', rpm_mean)
        put('speed_rpm_std', speed['std'])
        if abs(rpm_mean) >= STANDSTILL_RPM:
            put('speed_ripple', speed['ripple'])
        else:
            put('speed_ripple', None, 'speed_below_ripple_gate')
    else:
        for name in ('speed_rpm_mean', 'speed_rpm_std', 'speed_ripple'):
            put(name, None, 'missing_channel_5')

    gate_ok = rpm_mean is not None and RPM_GATE_MIN <= abs(rpm_mean) <= RPM_GATE_MAX
    if rpm_mean is None:
        gate_reason = 'missing_channel_5'
    elif abs(rpm_mean) < RPM_GATE_MIN:
        gate_reason = 'speed_below_gate'
    elif abs(rpm_mean) > RPM_GATE_MAX:
        gate_reason = 'speed_above_range'
    else:
        gate_reason = None

    # --- harmonics ---------------------------------------------------------
    amplitudes = []
    for frequency in HARMONIC_HZ:
        amplitudes.append(math.sqrt(math.fsum(
            tone_amplitude(axis, frequency, fs_hz) ** 2 for axis in axes)))
    for name, value in zip(HARMONIC_NAMES, amplitudes):
        put(name, value)
    for name, value in zip(RATIO_NAMES, amplitudes[1:]):
        if amplitudes[0] > RATIO_FLOOR_COUNT:
            put(name, value / amplitudes[0])
        else:
            put(name, None, 'denominator_below_floor')

    if gate_ok:
        order_1x = abs(rpm_mean) / 60.0
        order_2x = 2.0 * order_1x
        amp_1x_rpm = math.sqrt(math.fsum(
            tone_amplitude(axis, order_1x, fs_hz) ** 2 for axis in axes))
        amp_2x_rpm = math.sqrt(math.fsum(
            tone_amplitude(axis, order_2x, fs_hz) ** 2 for axis in axes))
        put('vib_amp_1x_rpm', amp_1x_rpm)
        if amp_1x_rpm > RATIO_FLOOR_COUNT:
            put('vib_ratio_2x_1x_rpm', amp_2x_rpm / amp_1x_rpm)
        else:
            put('vib_ratio_2x_1x_rpm', None, 'denominator_below_floor')
    else:
        put('vib_amp_1x_rpm', None, gate_reason)
        put('vib_ratio_2x_1x_rpm', None, gate_reason)

    # --- current and supply ------------------------------------------------
    current_rows = _channel_rows(window, SENSOR_CURRENT)
    currents = _values(current_rows, 'current_a')
    voltages = _values(current_rows, 'voltage_v')
    if currents:
        current_mean, current_std = _mean_std(currents)
        put('current_mean', current_mean)
        put('current_std', current_std)
        put('current_peak', max(abs(value) for value in currents))
        put('voltage_mean', (math.fsum(voltages) / len(voltages)) if voltages else None,
            'channel_values_unavailable')
        if gate_ok:
            put('current_per_rpm', current_mean / abs(rpm_mean))
        else:
            put('current_per_rpm', None, gate_reason)
    else:
        for name in ('current_mean', 'current_std', 'current_peak', 'voltage_mean',
                     'current_per_rpm'):
            put(name, None, 'missing_channel_2')

    # --- thermal -----------------------------------------------------------
    ntc_rows = _channel_rows(window, SENSOR_NTC)
    motor_temperatures = _values(ntc_rows, 'temperature_c')
    ambient_temperatures = _values(_channel_rows(window, SENSOR_BME), 'temperature_c')
    motor_mean = (math.fsum(motor_temperatures) / len(motor_temperatures)
                  if motor_temperatures else None)
    ambient_mean = (math.fsum(ambient_temperatures) / len(ambient_temperatures)
                    if ambient_temperatures else None)
    put('thermal_motor_mean', motor_mean, 'missing_channel_3')
    put('thermal_ambient_mean', ambient_mean, 'missing_channel_4')
    if motor_mean is not None and ambient_mean is not None:
        put('thermal_rise', motor_mean - ambient_mean)
    else:
        put('thermal_rise', None, 'missing_channel_3' if motor_mean is None
            else 'missing_channel_4')
    slope = _slope_per_minute(ntc_rows) if ntc_rows else None
    put('thermal_slope', slope, 'insufficient_samples')

    # --- flags -------------------------------------------------------------
    flags = dict(
        standstill=None if rpm_mean is None else abs(rpm_mean) < STANDSTILL_RPM,
        reversed=None if rpm_mean is None else rpm_mean < 0.0,
        speed_gate_ok=gate_ok,
        low_signal=vector_rms < LOW_SIGNAL_COUNT,
        alias_band_35_50_contaminated=True,
    )

    channels = window.get('channels') or {}
    missing = [sensor for sensor in (2, 3, 4, 5)
               if not _channel_rows(window, sensor)]
    channel_samples = {str(sensor): len(_channel_rows(window, sensor))
                       for sensor in (2, 3, 4, 5)}

    return dict(schema=SCHEMA, feature_set=FEATURE_SET, fs_hz=fs_hz, samples=n,
                window_s=duration, features=features, null_reasons=reasons,
                missing_channels=missing, channel_samples=channel_samples,
                flags=flags, time_estimated=bool(window.get('time_estimated', True)),
                health='unknown', physical_calibration_verified=False,
                training_reference_eligible=False)
