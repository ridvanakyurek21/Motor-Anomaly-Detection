"""Rebuild a uniform time base from estimated ADXL stamps and emit windows.

The firmware stamps every ADXL sample with one-millisecond resolution and
subtracts an estimated FIFO age, so consecutive intervals alternate around the
true sample period (measured mean 10.32 ms, about 96.9 Hz) instead of staying
at exactly 10000 us. This module validates continuity with sensor_sequence,
splits at real discontinuities and resamples the raw counts onto a fixed 100 Hz
grid using the recorded stamps.

Sequence numbers prove ordering only; they are not treated as a 100 Hz clock,
because assigning 10 ms per index would shift every measured frequency by
about 3.1 percent. Units stay in raw ADXL counts. No physical calibration,
health label, model compatibility or training eligibility is claimed.
"""
import math
from bisect import bisect_left
from collections import Counter

SENSOR_ADXL = 1
SENSOR_IDS = (1, 2, 3, 4, 5)
ADXL_ALLOWED_FLAGS = 1  # TIME_ESTIMATED; GAP, UNCALIBRATED and unknown bits split


class TimeBasePolicy:
    def __init__(self, *, fs_hz=100.0, window_s=10.0, hop_s=2.0, max_gap_us=50_000,
                 grace_us=1_000_000, min_rate_hz=10.0, max_rate_hz=200.0):
        for name, value in (('fs_hz', fs_hz), ('window_s', window_s), ('hop_s', hop_s)):
            if type(value) is bool or type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError('Positive finite ' + name + ' required')
        if fs_hz > 1000:
            raise ValueError('fs_hz above 1000 is not supported')
        period = 1e6 / fs_hz
        if period != int(period):
            raise ValueError('Sample period must be a whole number of microseconds')
        window_samples = window_s * fs_hz
        hop_samples = hop_s * fs_hz
        if window_samples != int(window_samples) or hop_samples != int(hop_samples):
            raise ValueError('Window and hop must contain a whole number of grid samples')
        self.fs_hz = float(fs_hz)
        self.period_us = int(round(period))
        self.window_samples = int(round(window_samples))
        self.hop_samples = int(round(hop_samples))
        if self.window_samples < 2 or self.hop_samples < 1 or self.hop_samples > self.window_samples:
            raise ValueError('Window must hold at least two samples; hop must be inside the window')
        self.window_us = self.window_samples * self.period_us
        self.hop_us = self.hop_samples * self.period_us
        for name, value in (('max_gap_us', max_gap_us), ('grace_us', grace_us)):
            if type(value) is not int or value < 0:
                raise ValueError('Nonnegative integer ' + name + ' required')
        if max_gap_us <= self.period_us:
            raise ValueError('max_gap_us must exceed one nominal sample period')
        self.max_gap_us = max_gap_us
        self.grace_us = grace_us
        if not 0 < min_rate_hz < max_rate_hz:
            raise ValueError('Invalid native rate bounds')
        self.min_rate_hz = float(min_rate_hz)
        self.max_rate_hz = float(max_rate_hz)


class TimeBaseWindows:
    """Streaming ADXL windows; one 10 s window per completed 2 s hop."""

    def __init__(self, policy=None):
        self.policy = policy or TimeBasePolicy()
        self.identity = None
        self.run_index = 0
        self.run = []
        self.channels = {sensor: [] for sensor in (2, 3, 4, 5)}
        self.next_start_us = None
        self.stats = Counter(input_samples=0, accepted_samples=0, rejected_samples=0,
                             runs=0, windows=0, grid_samples=0, covered_samples=0,
                             uncovered_samples=0, discarded_windows=0)
        self.reasons = Counter()
        self.channel_seen = Counter()
        self._run_covered = 0
        self._run_lost = 0
        self._run_last_end = None
        self._run_windows = 0

    def push(self, device, sample):
        if type(device) is not str or not device:
            raise ValueError('Device identity required')
        sensor = sample.get('sensor')
        if sensor not in SENSOR_IDS:
            raise ValueError('Unsupported sensor')
        output = []
        identity = (device, sample['boot'])
        if self.identity is not None and identity != self.identity:
            output += self._end_run()
            self.reasons['identity_change'] += 1
        self.identity = identity
        if sensor == SENSOR_ADXL:
            output += self._push_adxl(sample)
        else:
            self._push_channel(sensor, sample)
        return output

    def finish(self):
        return self._end_run()

    def _push_channel(self, sensor, sample):
        if sample['status'] != 0:
            self.reasons['channel_status'] += 1
            return
        buffer = self.channels[sensor]
        buffer.append(sample)
        self.channel_seen[sensor] += 1
        if len(buffer) > 4096:
            del buffer[:1024]

    def _push_adxl(self, sample):
        self.stats['input_samples'] += 1
        flags = sample['flags']
        if type(flags) is not int or type(sample['timestamp_us']) is not int:
            raise ValueError('Integer ADXL flags and timestamp required')
        if sample['status'] != 0:
            return self._reject('status')
        if flags != ADXL_ALLOWED_FLAGS:
            return self._reject('gap_flag' if flags & 2 else 'unexpected_flags')
        output = []
        if self.run:
            previous = self.run[-1]
            if (sample['sequence'] - previous['sequence']) & 0xffffffff != 1:
                return self._reject('sequence_break')
            if sample['record'] <= previous['record']:
                return self._reject('record_order')
            delta = sample['timestamp_us'] - previous['timestamp_us']
            if delta <= 0:
                return self._reject('nonpositive_dt')
            if delta > self.policy.max_gap_us:
                output += self._end_run()
                self.reasons['long_gap'] += 1
        self._add(sample)
        return output + self._emit_ready(grace=True)

    def _reject(self, reason):
        output = self._end_run()
        self.stats['rejected_samples'] += 1
        self.reasons[reason] += 1
        return output

    def _add(self, sample):
        if not self.run:
            self.run_index += 1
            self.next_start_us = sample['timestamp_us']
            self._run_covered = 0
            self._run_lost = 0
            self._run_last_end = None
            self._run_windows = 0
        self.run.append(sample)
        self.stats['accepted_samples'] += 1

    def _emit_ready(self, grace):
        output = []
        if self.next_start_us is None or not self.run:
            return output
        limit = self.run[-1]['timestamp_us'] - (self.policy.grace_us if grace else 0)
        while self.next_start_us + self.policy.window_us <= limit:
            window = self._build_window()
            if window is None:
                self.stats['discarded_windows'] += 1
                self.reasons['grid_not_covered'] += 1
            else:
                output.append(window)
                self.stats['windows'] += 1
                self.stats['grid_samples'] += self.policy.window_samples
                self._run_windows += 1
                self._run_last_end = window['end_us']
            self.next_start_us += self.policy.hop_us
            self._trim(covered=window is not None)
        return output

    def _end_run(self):
        if not self.run:
            return []
        output = self._emit_ready(grace=False)
        kept = 0
        if self._run_last_end is not None:
            kept = sum(1 for s in self.run if s['timestamp_us'] < self._run_last_end)
        self.stats['covered_samples'] += self._run_covered + kept
        self.stats['uncovered_samples'] += len(self.run) - kept + self._run_lost
        self.stats['runs'] += 1
        if self._run_windows == 0:
            self.reasons['short_run'] += 1
        self.run = []
        self.next_start_us = None
        self._run_covered = 0
        self._run_lost = 0
        self._run_last_end = None
        self._run_windows = 0
        for sensor in self.channels:
            self.channels[sensor] = []
        return output

    def _trim(self, covered):
        if self.next_start_us is None or not self.run:
            return
        index = bisect_left(self.run, self.next_start_us, key=lambda s: s['timestamp_us'])
        keep = max(0, index - 1)  # last sample before the next start brackets interpolation
        if keep:
            if covered:
                self._run_covered += keep
            else:
                self._run_lost += keep
            self.run = self.run[keep:]
        for sensor, buffer in self.channels.items():
            if buffer:
                self.channels[sensor] = [s for s in buffer
                                         if s['timestamp_us'] >= self.next_start_us]

    def _build_window(self):
        policy = self.policy
        start = self.next_start_us
        end = start + policy.window_us
        index = 0
        while index + 1 < len(self.run) and self.run[index + 1]['timestamp_us'] <= start:
            index += 1
        if self.run[index]['timestamp_us'] > start:
            return None
        xs, ys, zs = [], [], []
        for step in range(policy.window_samples):
            grid = start + step * policy.period_us
            while index + 1 < len(self.run) and self.run[index + 1]['timestamp_us'] <= grid:
                index += 1
            if index + 1 >= len(self.run):
                return None
            left = self.run[index]
            right = self.run[index + 1]
            left_stamp = left['timestamp_us']
            span = right['timestamp_us'] - left_stamp
            if span <= 0:
                return None
            fraction = 0.0 if left_stamp == grid else (grid - left_stamp) / span
            if not 0 <= fraction <= 1:
                return None
            a, b = left['values'], right['values']
            xs.append(a['x_raw'] + (b['x_raw'] - a['x_raw']) * fraction)
            ys.append(a['y_raw'] + (b['y_raw'] - a['y_raw']) * fraction)
            zs.append(a['z_raw'] + (b['z_raw'] - a['z_raw']) * fraction)
        native = [s for s in self.run if start <= s['timestamp_us'] < end]
        if len(native) < 2:
            return None
        native_span = native[-1]['timestamp_us'] - native[0]['timestamp_us']
        if native_span <= 0:
            return None
        native_rate = (len(native) - 1) * 1e6 / native_span
        max_gap = max((b['timestamp_us'] - a['timestamp_us'] for a, b in zip(native, native[1:])), default=0)
        channels = {}
        for sensor, buffer in self.channels.items():
            picked = [s for s in buffer if start <= s['timestamp_us'] < end]
            if picked:
                channels[sensor] = picked
        return dict(schema='timebase-adxl-windows-v1', device=self.identity[0], boot=self.identity[1],
                    run=self.run_index, start_us=start, end_us=end, grid_hz=policy.fs_hz,
                    samples=policy.window_samples, units='raw_count',
                    x_raw=xs, y_raw=ys, z_raw=zs,
                    native_samples=len(native), native_rate_hz=native_rate,
                    rate_within_bounds=policy.min_rate_hz <= native_rate <= policy.max_rate_hz,
                    max_gap_us=max_gap, first_record=native[0]['record'],
                    last_record=native[-1]['record'], first_sequence=native[0]['sequence'],
                    last_sequence=native[-1]['sequence'], time_estimated=True,
                    channels=channels, pilot_model_compatible=False,
                    training_reference_eligible=False, health='unknown')

    def summary(self):
        total = self.stats['input_samples']
        if not self.run:
            assert self.stats['covered_samples'] + self.stats['uncovered_samples'] == self.stats['accepted_samples']
            assert self.stats['accepted_samples'] + self.stats['rejected_samples'] == total
        policy = self.policy
        return dict(schema='timebase-adxl-window-summary-v1',
                    policy=dict(fs_hz=policy.fs_hz, window_s=policy.window_samples / policy.fs_hz,
                                hop_s=policy.hop_samples / policy.fs_hz, max_gap_us=policy.max_gap_us,
                                grace_us=policy.grace_us,
                                native_rate_bounds_hz=[policy.min_rate_hz, policy.max_rate_hz]),
                    input_samples=total, rejected_samples=self.stats['rejected_samples'],
                    accepted_samples=self.stats['accepted_samples'], runs=self.stats['runs'],
                    windows=self.stats['windows'], grid_samples=self.stats['grid_samples'],
                    covered_samples=self.stats['covered_samples'],
                    uncovered_samples=self.stats['uncovered_samples'],
                    sample_coverage=(self.stats['covered_samples'] / total) if total else 0.0,
                    discarded_windows=self.stats['discarded_windows'],
                    reasons=dict(self.reasons),
                    channel_samples=dict(self.channel_seen),
                    coverage_basis='unique ADXL samples inside emitted windows; overlap counted once',
                    time_estimated=True, physical_calibration_verified=False,
                    training_reference_eligible=False, health='unknown')
