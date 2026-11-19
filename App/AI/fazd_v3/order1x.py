"""Order-tracked (shaft-angle locked) 1x current detector for imbalance.

A mass m on a horizontal output shaft at radius r loads the motor with a
gravity torque m*g*r*sin(theta) once per turn.  At 44-92 rpm the centrifugal
force is ~1-4 mN (not measurable), but this torque ripple shows up in the
supply current at exactly 1x of the shaft angle.

Method (order tracking / synchronous demodulation, as in field balancing):
  * shaft angle theta(t) from the encoder position (3960 counts per output turn),
    interpolated at every INA226 sample time;
  * running phasor of the mean-removed current at order 1:
        P1 = 2/N * sum (i - mean) * exp(-j*theta)
  * noise reference: the same phasor at six non-integer orders (0.61..1.43),
    which carry no shaft-locked content;
  * r^2 = |P1|^2 / mean |Pk|^2 follows F(2, 12) under "noise only", so
        p = (1 + r^2 / 6) ** -6
    is a p-value that needs no training data and no baseline.
Causal: at every window end only the samples of the current duty phase up to
that moment are used.  Needs a working encoder (S1-S3, S5); S4 has none.
"""
import cmath
import math
from bisect import bisect_left

CPR = 3960.0
NOISE_ORDERS = (0.61, 0.73, 0.87, 1.17, 1.29, 1.43)
ORDERS = (1.0,) + NOISE_ORDERS
MIN_TURNS = 20.0


def angles(enc, times):
    """Shaft angle [rad] at each time from (t_us, position) encoder samples; None outside the span."""
    et = [t for t, _ in enc]
    out = []
    for t in times:
        k = bisect_left(et, t)
        if k == 0 or k >= len(et):
            out.append(None)
            continue
        (t0, p0), (t1, p1) = enc[k - 1], enc[k]
        out.append(2 * math.pi * (p0 + (p1 - p0) * (t - t0) / (t1 - t0)) / CPR)
    return out


class Running:
    """Cumulative order-tracking accumulators for one duty phase."""

    def __init__(self):
        self.n = 0
        self.sx = 0.0
        self.sxe = [0j] * len(ORDERS)
        self.se = [0j] * len(ORDERS)
        self.theta0 = None
        self.theta = None

    def add(self, theta, x):
        if theta is None:
            return
        if self.theta0 is None:
            self.theta0 = theta
        self.theta = theta
        self.n += 1
        self.sx += x
        for k, o in enumerate(ORDERS):
            e = cmath.exp(-1j * o * theta)
            self.sxe[k] += x * e
            self.se[k] += e

    def turns(self):
        return 0.0 if self.theta is None else abs(self.theta - self.theta0) / (2 * math.pi)

    def phasors(self):
        m = self.sx / self.n
        return [2.0 / self.n * (self.sxe[k] - m * self.se[k]) for k in range(len(ORDERS))]

    def result(self):
        """dict(amp, phase_deg, r2, p, turns) or None before MIN_TURNS."""
        if self.n < 20 or self.turns() < MIN_TURNS:
            return None
        ph = self.phasors()
        noise = sum(abs(p) ** 2 for p in ph[1:]) / len(NOISE_ORDERS)
        if noise <= 0:
            return None
        r2 = abs(ph[0]) ** 2 / noise
        return dict(amp=abs(ph[0]), phase_deg=math.degrees(cmath.phase(ph[0])), r2=r2,
                    p=(1 + r2 / 6.0) ** -6, turns=self.turns())


def window_results(phases, enc, ina, windows):
    """Causal per-window order-1x results.

    phases:  [(duty, start_us, end_us)]
    enc:     [(t_us, position_counts)] sorted
    ina:     [(t_us, current_a)] sorted
    windows: [(start_us, end_us)]
    Returns a list aligned with windows: result dict or None.
    """
    th = angles(enc, [t for t, _ in ina]) if len(enc) >= 2 else [None] * len(ina)
    out = []
    for ws, we in windows:
        phase = next(((a, b) for d, a, b in phases if a <= ws and we <= b), None)
        if phase is None:
            out.append(None)
            continue
        run = Running()
        a = phase[0]
        for (t, x), theta in zip(ina, th):
            if t < a + 3_000_000:
                continue
            if t >= we:
                break
            run.add(theta, x)
        out.append(run.result())
    return out
