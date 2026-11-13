import cmath
import json
import math
import unittest

from App.AI.features import (BANDS, BAND_NAMES, FEATURE_ORDER, FEATURE_SPECS,
                             extract_features, power_spectrum, rfft)
from App.AI.timebase import TimeBasePolicy, TimeBaseWindows

FS = 100.0
N = 1000


def sine(frequency, amplitude=10.0, n=N, fs=FS, phase=0.0):
    return [amplitude * math.sin(2.0 * math.pi * frequency * i / fs + phase)
            for i in range(n)]


def make_window(x, *, y=None, z=None, fs=FS, channels=None):
    n = len(x)
    zero = [0.0] * n
    return dict(schema='timebase-adxl-windows-v1', device='d', boot=1, run=1,
                grid_hz=fs, samples=n, time_estimated=True,
                x_raw=list(x), y_raw=list(y if y is not None else zero),
                z_raw=list(z if z is not None else zero), channels=dict(channels or {}))


def channel(values, key, start_s=0.0, step_s=0.2):
    rows = []
    for index, value in enumerate(values):
        stamp = int(round((start_s + index * step_s) * 1e6))
        rows.append(dict(timestamp_us=stamp, values={key: value}))
    return rows


def naive_dft(values, k):
    n = len(values)
    return sum(values[j] * cmath.exp(-2j * math.pi * k * j / n) for j in range(n))


class FftTests(unittest.TestCase):
    def test_real_fft_matches_naive_dft(self):
        for n in (10, 20, 100, 1000):
            values = [math.sin(0.31 * i) + 0.4 * math.cos(0.07 * i) for i in range(n)]
            spectrum = rfft(values)
            self.assertEqual(len(spectrum), n // 2 + 1)
            for k in (0, 1, n // 4, n // 2):
                reference = naive_dft(values, k)
                self.assertAlmostEqual(abs(spectrum[k] - reference), 0.0, places=6)

    def test_spectrum_length_and_odd_input(self):
        with self.assertRaises(ValueError):
            rfft([1.0, 2.0, 3.0])
        with self.assertRaises(ValueError):
            power_spectrum([1.0] * 7)

    def test_power_integrates_to_mean_square(self):
        values = sine(1.83, amplitude=10.0)
        total = sum(power_spectrum(values))
        self.assertAlmostEqual(total, 50.0, delta=1.0)


class SyntheticToneTests(unittest.TestCase):
    def test_1x_amplitude_and_band(self):
        row = extract_features(make_window(sine(1.83, amplitude=10.0)))
        features = row['features']
        self.assertAlmostEqual(features['vib_amp_1x'], 10.0, delta=0.15)
        self.assertGreater(features['vib_band_frac_0_2'], 0.98)
        self.assertLess(features['vib_ratio_2x_1x'], 0.01)
        self.assertAlmostEqual(features['vib_peak_frequency'], 1.83, delta=0.06)
        self.assertAlmostEqual(features['vib_power_total'], 50.0, delta=1.5)
        for name in ('vib_rms_x', 'vib_amp_1x', 'vib_peak_frequency', 'vib_power_total',
                     'vib_band_frac_0_2', 'vib_spectral_centroid'):
            self.assertIsNotNone(features[name], msg=name)

    def test_band_membership(self):
        cases = ((1.5, 'vib_band_frac_0_2'), (3.0, 'vib_band_frac_2_5'),
                 (7.0, 'vib_band_frac_5_10'), (15.0, 'vib_band_frac_10_20'),
                 (25.0, 'vib_band_frac_20_35'), (45.0, 'vib_band_frac_35_50'))
        for frequency, expected in cases:
            row = extract_features(make_window(sine(frequency, amplitude=8.0)))
            self.assertGreater(row['features'][expected], 0.9, msg=str(frequency))

    def test_band_edges_are_contiguous(self):
        edges = [BANDS[0][0]]
        for low, high in BANDS:
            self.assertEqual(low, edges[-1])
            edges.append(high)
        self.assertEqual(edges[0], 0.5)
        self.assertEqual(edges[-1], 50.0)
        row = extract_features(make_window(sine(1.83)))
        self.assertAlmostEqual(math.fsum(row['features'][name] for name in BAND_NAMES), 1.0,
                               places=9)

    def test_alias_folds_60_hz_to_40_hz(self):
        # fs = 100 Hz: a 60 Hz tone is indistinguishable from 40 Hz and lands in
        # the 35-50 Hz band, which is exactly why that band is not a diagnosis.
        row = extract_features(make_window(sine(60.0, amplitude=10.0)))
        self.assertAlmostEqual(row['features']['vib_peak_frequency'], 40.0, delta=0.1)
        self.assertGreater(row['features']['vib_band_frac_35_50'], 0.9)


class TimeDomainTests(unittest.TestCase):
    def test_kurtosis_and_crest_of_a_sine(self):
        row = extract_features(make_window(sine(1.83, amplitude=10.0)))
        self.assertAlmostEqual(row['features']['vib_kurtosis_x'], 1.5, delta=0.03)
        self.assertAlmostEqual(row['features']['vib_crest_x'], math.sqrt(2.0), delta=0.02)
        self.assertAlmostEqual(row['features']['vib_rms_x'], 10.0 / math.sqrt(2.0), delta=0.05)

    def test_zero_crossing_rate(self):
        row = extract_features(make_window(sine(2.0, amplitude=5.0)))
        self.assertAlmostEqual(row['features']['vib_zcr_x'], 4.0, delta=0.15)

    def test_zero_vibration_is_explicit(self):
        row = extract_features(make_window([5.0] * N))
        for name in ('vib_kurtosis_x', 'vib_crest_x', 'vib_spectral_centroid',
                     'vib_spectral_entropy', 'vib_peak_frequency',
                     'vib_spectral_flatness'):
            self.assertIsNone(row['features'][name], msg=name)
            self.assertEqual(row['null_reasons'][name], 'zero_vibration')
        self.assertEqual(row['features']['vib_power_total'], 0.0)
        for name in BAND_NAMES:
            self.assertIsNone(row['features'][name])


def position_channel(rpm, *, n=40, step_s=0.05, cpr=3960):
    rows = []
    position = 0.0
    for index in range(n):
        rows.append(dict(timestamp_us=int(round(index * step_s * 1e6)),
                         values=dict(rpm=0.0, position_counts=position)))
        position += rpm / 60.0 * cpr * step_s
    return rows


class EncoderSpeedTests(unittest.TestCase):
    def test_speed_from_position_ignores_noisy_rpm_field(self):
        rows = position_channel(40.0)
        for row in rows:
            row['values']['rpm'] = 0.0
        features = extract_features(make_window(sine(1.83), channels={5: rows}))['features']
        self.assertAlmostEqual(features['speed_rpm_mean'], 40.0, delta=0.1)
        self.assertLess(features['speed_rpm_std'], 0.5)
        self.assertLess(abs(features['speed_ripple']), 0.05)

    def test_speed_preserves_direction(self):
        rows = position_channel(-25.0)
        features = extract_features(make_window(sine(1.83), channels={5: rows}))['features']
        self.assertAlmostEqual(features['speed_rpm_mean'], -25.0, delta=0.1)
        self.assertIsNotNone(features['speed_ripple'])

    def test_missing_position_falls_back_to_rpm_field(self):
        rows = [dict(timestamp_us=i * 100_000, values=dict(rpm=100.0)) for i in range(20)]
        features = extract_features(make_window(sine(1.83), channels={5: rows}))['features']
        self.assertAlmostEqual(features['speed_rpm_mean'], 100.0)


class ChannelTests(unittest.TestCase):
    def test_missing_channels_are_null_with_reasons(self):
        row = extract_features(make_window(sine(1.83)))
        for name in ('current_mean', 'current_std', 'current_peak', 'voltage_mean',
                     'current_per_rpm', 'thermal_motor_mean', 'thermal_ambient_mean',
                     'thermal_rise', 'thermal_slope', 'speed_rpm_mean', 'speed_rpm_std',
                     'speed_ripple', 'vib_amp_1x_rpm', 'vib_ratio_2x_1x_rpm'):
            self.assertIsNone(row['features'][name], msg=name)
        self.assertEqual(row['missing_channels'], [2, 3, 4, 5])
        self.assertIsNone(row['flags']['standstill'])
        self.assertIsNone(row['flags']['reversed'])
        self.assertFalse(row['flags']['speed_gate_ok'])
        self.assertEqual(set(row['null_reasons']),
                         {name for name, value in row['features'].items() if value is None})

    def test_speed_and_current_statistics(self):
        channels = {
            5: channel([100.0, 110.0, 90.0], 'rpm'),
            2: [dict(timestamp_us=i * 100_000,
                     values=dict(current_a=value, voltage_v=12.0))
                for i, value in enumerate((0.1, 0.2, 0.3))],
        }
        row = extract_features(make_window(sine(1.83), channels=channels))
        features = row['features']
        self.assertAlmostEqual(features['speed_rpm_mean'], 100.0)
        self.assertAlmostEqual(features['speed_rpm_std'], math.sqrt((100 + 0 + 100) / 3.0))
        self.assertAlmostEqual(features['speed_ripple'], 0.2)
        self.assertAlmostEqual(features['current_mean'], 0.2)
        self.assertAlmostEqual(features['current_std'], math.sqrt((0.01 + 0 + 0.01) / 3.0))
        self.assertAlmostEqual(features['current_peak'], 0.3)
        self.assertAlmostEqual(features['voltage_mean'], 12.0)
        self.assertAlmostEqual(features['current_per_rpm'], 0.002)
        self.assertTrue(row['flags']['speed_gate_ok'])

    def test_thermal_rise_and_slope(self):
        ntc = [dict(timestamp_us=int(i * 0.2 * 1e6),
                    values=dict(temperature_c=25.0 + 0.2 * i * 0.2))
               for i in range(51)]
        ambient = [dict(timestamp_us=int(i * 1e6), values=dict(temperature_c=24.0))
                   for i in range(11)]
        row = extract_features(make_window(sine(1.83), channels={3: ntc, 4: ambient}))
        features = row['features']
        self.assertAlmostEqual(features['thermal_ambient_mean'], 24.0)
        self.assertAlmostEqual(features['thermal_motor_mean'], 26.0, delta=0.01)
        self.assertAlmostEqual(features['thermal_rise'], 2.0, delta=0.01)
        self.assertAlmostEqual(features['thermal_slope'], 12.0, delta=1e-6)

    def test_rpm_relative_harmonic_uses_encoder_speed(self):
        channels = {5: channel([120.0] * 50, 'rpm')}
        row = extract_features(make_window(sine(2.0, amplitude=10.0), channels=channels))
        self.assertAlmostEqual(row['features']['vib_amp_1x_rpm'], 10.0, delta=0.15)
        self.assertLess(row['features']['vib_ratio_2x_1x_rpm'], 0.01)
        self.assertIsNotNone(row['features']['vib_ratio_2x_1x_rpm'])

    def test_rpm_relative_is_null_when_stopped(self):
        row = extract_features(make_window(sine(1.83), channels={5: channel([0.0] * 50, 'rpm')}))
        self.assertIsNone(row['features']['vib_amp_1x_rpm'])
        self.assertEqual(row['null_reasons']['vib_amp_1x_rpm'], 'speed_below_gate')
        self.assertIsNone(row['features']['current_per_rpm'])
        self.assertTrue(row['flags']['standstill'])
        self.assertIsNone(row['features']['speed_ripple'])

    def test_non_finite_inputs_raise(self):
        bad = make_window(sine(1.83))
        bad['x_raw'][10] = float('nan')
        with self.assertRaises(ValueError):
            extract_features(bad)
        with self.assertRaises(ValueError):
            extract_features(make_window(sine(1.83), y=[0.0] * (N - 1)))
        nan_channel = {2: [dict(timestamp_us=0, values=dict(current_a=float('inf')))]}
        with self.assertRaises(ValueError):
            extract_features(make_window(sine(1.83), channels=nan_channel))


class ResamplingTests(unittest.TestCase):
    def test_969_to_100_hz_preserves_a_183_hz_tone(self):
        rate = 96.9
        builder = TimeBaseWindows(TimeBasePolicy())
        output = []
        stamp = 0
        for n in range(1211):
            stamp = int(round(n * 1e6 / rate))
            sample = dict(sensor=1, boot=1, record=n + 1, sequence=n, timestamp_us=stamp,
                          status=0, flags=1,
                          values=dict(x_raw=10.0 * math.sin(2.0 * math.pi * 1.83 * n / rate),
                                      y_raw=0.0, z_raw=0.0))
            output += builder.push('d', sample)
        output += builder.finish()
        self.assertEqual(len(output), 2)
        self.assertEqual(builder.stats['windows'], 2)
        for window in output:
            row = extract_features(window)
            self.assertAlmostEqual(row['features']['vib_peak_frequency'], 1.83, delta=0.06)
            self.assertAlmostEqual(row['features']['vib_amp_1x'], 10.0, delta=0.3)
        # Assuming a 100 Hz sequence instead would put the peak near 1.89 Hz.
        self.assertNotAlmostEqual(output[0]['native_rate_hz'], 100.0, delta=1.0)


class ContractTests(unittest.TestCase):
    def test_dictionary_covers_every_emitted_feature(self):
        row = extract_features(make_window(sine(1.83)))
        self.assertEqual(set(row['features']), set(FEATURE_SPECS))
        self.assertEqual(tuple(FEATURE_ORDER), tuple(FEATURE_SPECS))
        for name, spec in FEATURE_SPECS.items():
            self.assertTrue(spec['unit'], msg=name)
            self.assertTrue(spec['description'], msg=name)
            self.assertIn('requires', spec)

    def test_rows_are_json_serialisable_and_deterministic(self):
        window = make_window(sine(1.83), channels={5: channel([100.0] * 50, 'rpm')})
        first = extract_features(window)
        second = extract_features(window)
        self.assertEqual(first, second)
        text = json.dumps(first, allow_nan=False, sort_keys=True)
        self.assertEqual(json.loads(text)['schema'], 'faz-b-features-v1')
        self.assertEqual(first['health'], 'unknown')
        self.assertFalse(first['training_reference_eligible'])


if __name__ == '__main__':
    unittest.main()
