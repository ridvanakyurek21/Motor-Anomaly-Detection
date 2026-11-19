"""Vibration tachometer: output-shaft angle from the ADXL motor-shaft tone (no encoder).

The ADXL345 on the motor sees the motor-shaft tone at f_m = 90 x f_out
(64-139 Hz), aliased by its ~96.5 Hz sample clock.  Because the ADXL samples
on a regular internal clock, sample n carries the shaft phase theta_m(n) modulo
2*pi exactly, whatever the alias.  So:
  1. coarse cycles per sample c0 = f_m_coarse / fs, f_m_coarse from the virtual
     encoder (1-5 % off; anything better than +-50 % of one cycle/sample works);
  2. complex demodulation z_n = (x_n - mean) * exp(-j*2*pi*c0*n), low-pass over
     ~0.5 s, residual phase phi_n = unwrap(arg z_n);
  3. theta_m(n) = 2*pi*c0*n + phi_n,  theta_out = theta_m / 90.
Errors of theta_m shrink 90x at the output shaft: a full motor-shaft cycle slip
is 4 degrees there.  Sample index comes from the ADXL sequence counter, so a
dropped sample does not shift the phase.

Step 0 (frequency refinement): the coarse estimate can be 2-5 % off, which
puts the tone outside the +-1 Hz demodulation band, so the tone frequency is
first located by a fine scan (+-6 %) of the whole-phase spectrum, per axis.

Mirror images: x is real, so a tone at c cycles/sample also appears at
k - c (and k + 1 - c around half-integers).  Near 60 % duty the alias sits
next to 0 Hz and its mirror falls inside the scan (62 instead of 66 rpm).  A
candidate is only kept if it is closer to the coarse estimate than its mirror.

Quality: spectral peak power / median power of the scan.  The axis with the
best ratio is used; below MIN_PEAK_RATIO no angle is returned and the order-1x
test abstains (no decision instead of a guess).
"""
import math

import numpy as np

GEAR = 90.0
LPF_S = 0.5
SCAN = 0.06
MIN_PEAK_RATIO = 50.0      # board-mounted ADXL reaches 13-46 with wrong angles; motor-mounted 110-2400
PAD = 4


def _moving_average(z, half):
    c = np.concatenate([[0], np.cumsum(z)])
    n = len(z)
    i = np.arange(n)
    a = np.clip(i - half, 0, n)
    b = np.clip(i + half + 1, 0, n)
    return (c[b] - c[a]) / (b - a)


def track(samples, rpm_coarse, gear=GEAR):
    """samples: [(t_us, sequence, x, y, z)] sorted, one duty phase.

    Returns dict(points=[(t_us, theta_out_rad)] or None, peak_ratio, axis, rpm).
    """
    if len(samples) < 200 or not rpm_coarse or rpm_coarse < 5:
        return None
    arr = np.array([(s[0], s[1], s[2], s[3], s[4]) for s in samples], dtype=float)
    seq = np.array([s[1] for s in samples], dtype=np.int64)
    idx = ((seq - seq[0]) & 0xffffffff).astype(float)
    span_us = arr[-1, 0] - arr[0, 0]
    if span_us <= 0 or idx[-1] <= 0:
        return None
    fs = idx[-1] * 1e6 / span_us
    c0 = gear * rpm_coarse / 60.0 / fs
    length = int(idx[-1]) + 1
    nfft = 1 << int(math.ceil(math.log2(length * PAD)))
    grid = np.arange(c0 * (1 - SCAN), c0 * (1 + SCAN), 1.0 / nfft)
    mirrors = np.minimum(np.abs(2 * np.round(grid) - grid - c0), np.abs(2 * np.floor(grid) + 1 - grid - c0))
    grid = grid[np.abs(grid - c0) < mirrors]          # keep the side of the coarse estimate
    if len(grid) < 8:
        return dict(points=None, peak_ratio=0.0, axis=None, rpm=None)
    bins = np.round((grid % 1.0) * nfft).astype(int) % nfft
    best = None
    for axis in (2, 3, 4):
        x = arr[:, axis] - arr[:, axis].mean()
        dense = np.zeros(length)
        dense[idx.astype(int)] = x                       # dropped samples stay zero
        power = np.abs(np.fft.fft(dense, nfft))[bins] ** 2
        k = int(np.argmax(power))
        ratio = float(power[k] / max(np.median(power), 1e-12))
        if best is None or ratio > best[0]:
            best = (ratio, axis, float(grid[k]), x)
    ratio, axis, c, x = best
    if ratio < MIN_PEAK_RATIO:
        return dict(points=None, peak_ratio=ratio, axis=axis, rpm=None)
    half = max(2, int(LPF_S * fs / 2))
    lz = _moving_average(x * np.exp(-2j * np.pi * c * idx), half)
    phi = np.unwrap(np.angle(lz))
    theta_out = (2 * np.pi * c * idx + phi) / gear
    pts = list(zip(arr[:, 0].astype(np.int64).tolist(), theta_out.tolist()))
    rpm = (theta_out[-1] - theta_out[0]) / (2 * math.pi) / (span_us / 6e7)
    return dict(points=pts, peak_ratio=ratio, axis=axis, rpm=float(rpm), c=c, fs=fs, seq0=int(seq[0]))


def tone_amplitude(samples, tr):
    """Motor-shaft tone amplitude [counts] in a sample slice at the tracked frequency (max over axes).

    Loose mounting raises the mount transfer, i.e. this tone; hand shaking (2-8 Hz) and knocks
    (broadband) spread over the spectrum and barely touch one 0.1 Hz bin.
    """
    if not samples or not tr or tr.get('c') is None:
        return None
    arr = np.array([(s[1], s[2], s[3], s[4]) for s in samples], dtype=float)
    n = ((arr[:, 0].astype(np.int64) - tr['seq0']) & 0xffffffff).astype(float)
    e = np.exp(-2j * np.pi * tr['c'] * n)
    amps = [2.0 / len(n) * abs(np.dot(arr[:, k] - arr[:, k].mean(), e)) for k in (1, 2, 3)]
    return float(max(amps))


def as_encoder(points, cpr=3960.0):
    """Angle points -> pseudo encoder samples [(t_us, counts)] for order1x.window_results."""
    return [(t, theta / (2 * math.pi) * cpr) for t, theta in points]


TONE_HISTORY = 10          # windows (~20 s): loose mounting is persistent, a shake is not
MAX_SPAN_US = 120_000_000   # sliding limit: long phases (thermal runs, 40 min) stay O(window)


def causal_order1x(phases, adxl, ina, windows, coarse_rpm, min_turns=20.0):
    """Order-1x test with the vibration angle, causal per window.

    phases:     [(duty, start_us, end_us)]
    adxl:       [(t_us, sequence, x, y, z)] sorted
    ina:        [(t_us, current_a)] sorted
    windows:    [(start_us, end_us)]
    coarse_rpm: {duty: rpm} virtual-encoder estimate
    For every window the tachometer only sees ADXL samples from the phase start
    (+3 s spin-up) to the window end.  Returns aligned dicts (order1x result +
    peak_ratio, vib_rpm) or None.
    """
    from bisect import bisect_left
    from App.AI.fazd_v3.order1x import window_results
    at = [s[0] for s in adxl]
    it = [x[0] for x in ina]
    out = []
    history = {}
    for ws, we in windows:
        phase = next(((d, a, b) for d, a, b in phases if a <= ws and we <= b), None)
        if phase is None or not coarse_rpm.get(phase[0]):
            out.append(None)
            continue
        d, a, b = phase
        lo = max(a + 3_000_000, we - MAX_SPAN_US)
        seg = adxl[bisect_left(at, lo):bisect_left(at, we)]
        if we - lo < 5_000_000:
            out.append(None)
            continue
        tr = track(seg, coarse_rpm[d])
        if not tr or tr['points'] is None:
            out.append(None)
            continue
        win = adxl[bisect_left(at, ws):bisect_left(at, we)]
        tone = tone_amplitude(win, tr)
        hist = history.setdefault((d, a), [])
        if tone is not None:
            hist.append(tone)
        tone_med = float(np.median(hist[-TONE_HISTORY:])) if len(hist) >= TONE_HISTORY // 2 else None
        res = None
        if (we - lo) >= min_turns / (coarse_rpm[d] / 60.0) * 1e6:
            sub_ina = ina[bisect_left(it, lo):bisect_left(it, we)]
            res = window_results([(d, lo - 3_000_000, b)], as_encoder(tr['points']), sub_ina, [(ws, we)])[0]
        res = dict(res or dict(p=None, amp=None, phase_deg=None, r2=None, turns=None),
                   peak_ratio=tr['peak_ratio'], vib_rpm=tr['rpm'], tone_amp=tone, tone_med=tone_med,
                   alias_hz=min(tr['c'] % 1.0, 1.0 - tr['c'] % 1.0) * tr['fs'])
        out.append(res)
    return out

