"""Supplementary window features that the Faz B set does not have.

current_amp_1x: amplitude [A] of the supply current at the output-shaft
rotation frequency.  A mass on a horizontal output shaft loads the motor with a
gravity torque m*g*r*sin(theta) once per turn; at 44-92 rpm (0.7-1.5 Hz) this is
the measurable imbalance effect (the centrifugal force is ~4 mN).  The INA226
runs at 10 Hz, so a 10 s window holds 7-15 turns.  Timestamps are irregular,
so a direct DFT on the real sample times is used.  The rpm comes from the
encoder or the virtual encoder; on S4 the virtual estimate is 1-5 % low
(ADXL tone), hence the frequency scan of +-6 %.
"""
import math

SCAN = tuple(1.0 + k * 0.01 for k in range(-6, 7))
MIN_SAMPLES = 20


def tone_amplitude(points, frequency_hz):
    """Amplitude of a sine at frequency_hz in irregular (t_s, value) points (mean removed)."""
    n = len(points)
    mean = math.fsum(v for _, v in points) / n
    re = math.fsum((v - mean) * math.cos(2 * math.pi * frequency_hz * t) for t, v in points)
    im = math.fsum((v - mean) * math.sin(2 * math.pi * frequency_hz * t) for t, v in points)
    return 2.0 * math.hypot(re, im) / n


def current_amp_1x(points, rpm):
    """Largest 1x amplitude within the rpm scan; None without speed or samples."""
    if rpm is None or abs(rpm) < 5.0 or len(points) < MIN_SAMPLES:
        return None
    t0 = points[0][0]
    pts = [(t - t0, v) for t, v in points]
    f = abs(rpm) / 60.0
    return max(tone_amplitude(pts, f * s) for s in SCAN)
