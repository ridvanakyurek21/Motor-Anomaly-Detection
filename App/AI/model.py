"""Small normal-reference baseline; no fault probabilities or online learning."""

from collections import deque
import math
import statistics

FEATURE_SCHEMA = "front_accel_g_fir35_100Hz_4s_log_rms_peak_difference_v1"


def sequence_contiguous(previous, current):
    if previous.sequence_bits != current.sequence_bits or current.sequence_bits not in (16, 32):
        return False
    modulus = 1 << current.sequence_bits
    return (0 <= previous.sequence < modulus and 0 <= current.sequence < modulus
            and (current.sequence - previous.sequence) % modulus == 1)


def audit(points):
    previous = None
    count = errors = gaps = backwards = seq_gaps = estimated = warning = nonfinite = 0
    deltas, first, last = [], None, None
    for p in points:
        count += 1
        first = p.timestamp_us if first is None else first
        last = p.timestamp_us
        errors += bool(p.status)
        gaps += bool(p.flags & 2)
        estimated += bool(p.flags & 1)
        warning += bool(p.flags & 4)
        nonfinite += p.values is not None and not all(math.isfinite(x) for x in p.values)
        if previous:
            dt = p.timestamp_us - previous.timestamp_us
            backwards += dt <= 0
            if dt > 0:
                deltas.append(dt)
            seq_gaps += not sequence_contiguous(previous, p)
        previous = p
    median = statistics.median(deltas) if deltas else None
    return dict(samples=count, status_errors=errors, gap_flags=gaps,
                sequence_discontinuities=seq_gaps, nonmonotonic=backwards,
                time_estimated=estimated, calibration_or_range_warning=warning,
                nonfinite=nonfinite, first_us=first, last_us=last,
                elapsed_s=(last-first)/1e6 if count > 1 else 0,
                median_interval_us=median, median_rate_hz=1e6/median if median else None,
                max_interval_us=max(deltas, default=None),
                intervals_over_1_5_median=sum(d > 1.5*median for d in deltas) if median else 0)


def fir_coefficients(fs, taps=255, cutoff=35):
    if fs < 200 or taps % 2 != 1:
        raise ValueError("Unsupported filter input rate")
    middle = (taps - 1) / 2
    h = []
    for i in range(taps):
        x = i - middle
        ideal = 2*cutoff/fs if not x else math.sin(2*math.pi*cutoff/fs*x)/(math.pi*x)
        h.append(ideal * (0.54 - 0.46*math.cos(2*math.pi*i/(taps-1))))
    total = sum(h)
    return [x / total for x in h]


def lowrate(points, fs):
    """Causal FIR on timestamp-interpolated grid; no zero-phase/offline future window.

    Interpolation is emitted only when the right endpoint has arrived. Timestamps
    record availability, including that <=1 input-interval interpolation latency.
    Long gaps/reset/sequence errors reset the FIR and its warmup.
    """
    factor = round(fs / 100)
    if abs(fs - factor*100) > 1:
        raise ValueError("First reader supports an approximately integer multiple of 100 Hz")
    h = fir_coefficients(fs)
    history = deque(maxlen=len(h))
    previous, tick, index = None, None, 0
    step = 1e6/fs
    for p in points:
        good = p.status == 0 and p.values is not None and not p.flags & 6
        good = good and all(math.isfinite(x) for x in p.values[:3])
        if not good:
            previous = tick = None
            history.clear()
            continue
        if previous is None:
            previous, tick = p, p.timestamp_us
            continue
        dt = p.timestamp_us - previous.timestamp_us
        if dt <= 0 or dt > 1.5*step or not sequence_contiguous(previous, p):
            history.clear()
            previous, tick, index = p, p.timestamp_us, 0
            continue
        while tick <= p.timestamp_us:
            fraction = (tick-previous.timestamp_us)/dt
            v = tuple(previous.values[a] + fraction*(p.values[a]-previous.values[a]) for a in range(3))
            history.append(v)
            index += 1
            if len(history) == len(h) and index % factor == 0:
                values = tuple(sum(weight*v[a] for weight, v in zip(h, history)) for a in range(3))
                yield max(int(round(tick)), p.timestamp_us), values
            tick += step
        previous = p


def features(values):
    means = [statistics.fmean(v[a] for v in values) for a in range(3)]
    energy = [sum((v[a]-means[a])**2 for a in range(3)) for v in values]
    rms = math.sqrt(statistics.fmean(energy))
    peak = math.sqrt(max(energy))
    difference = math.sqrt(statistics.fmean(
        sum((b[a]-a0[a])**2 for a in range(3)) for a0, b in zip(values, values[1:])
    ))
    return [math.log(max(x, 1e-12)) for x in (rms, peak, difference)]


def windows(points, fs, seconds=4):
    values, start, last = [], None, None
    for stamp, value in lowrate(points, fs):
        if last is not None and stamp-last > 30000:
            values, start = [], None
        last = stamp
        if start is None:
            start = stamp
        values.append(value)
        if len(values) == seconds*100:
            elapsed = (stamp-start)/1e6
            if abs(elapsed-(seconds-0.01)) <= 0.04:
                yield dict(start_us=start, end_us=stamp, exposure_s=seconds,
                           features=features(values), feature_schema=FEATURE_SCHEMA)
            values, start = [], None


def fit_reference(train, calibration):
    if len(train) < 3 or len(calibration) < 3:
        raise ValueError("Insufficient independent windows for a smoke baseline")
    center = [statistics.median(w["features"][i] for w in train) for i in range(3)]
    scale = [max(1.4826*statistics.median(abs(w["features"][i]-center[i]) for w in train), 0.05)
             for i in range(3)]
    model = dict(feature_schema=FEATURE_SCHEMA, center=center, scale=scale,
                 score_meaning="maximum robust deviation, not probability")
    # Predeclared conservative pilot policy, never selected on test anomalies.
    scores = sorted(score(model, w) for w in calibration)
    model["threshold"] = max(3.0, scores[math.ceil(0.99*len(scores))-1])
    return model


def score(model, window):
    if window["feature_schema"] != model["feature_schema"]:
        raise ValueError("Incompatible feature schema")
    if len(window["features"]) != 3 or not all(math.isfinite(x) for x in window["features"]):
        raise ValueError("Invalid feature vector")
    return max(abs(x-c)/s for x, c, s in zip(window["features"], model["center"], model["scale"]))


def applicability(model, record):
    """Fail closed on units, mounting, calibration, family or working-condition mismatch."""
    if record.motor_family != model.get("motor_family"):
        return "unsupported_condition"
    if [vars(c) for c in record.channels] != list(model.get("channels", ())):
        return "unsupported_condition"
    condition = record.conditions.copy()
    condition.pop("source_state", None)
    if condition != model.get("supported_conditions"):
        return "unsupported_condition"
    return "research_only" if not model.get("deployment_approved", False) else "compatible"


def evaluate_run(model, record, ws, elapsed_s):
    """Two consecutive positive windows; gaps break persistence. Run is one episode.

    File labels contain NO onset time, so real fault-onset delay remains null.
    Warmup, discarded windows and incomplete tails remain in coverage denominator.
    """
    alarms, streak, active, previous = [], 0, False, None
    for w in ws:
        if previous is not None and w["start_us"]-previous > 30000:
            streak, active = 0, False
        positive = score(model, w) > model["threshold"]
        streak = streak+1 if positive else 0
        if streak >= 2 and not active:
            alarms.append(w["end_us"])
            active = True
        if not positive:
            active = False
        previous = w["end_us"]
    exposure = sum(w["exposure_s"] for w in ws)
    return dict(run_id=record.run_id, label=record.label, windows=len(ws),
                alarm_events=len(alarms), decided_s=exposure, elapsed_s=elapsed_s,
                coverage=min(1.0, exposure/elapsed_s) if elapsed_s else 0,
                first_alert_since_record_start_s=(alarms[0]/1e6) if alarms else None,
                fault_onset_delay_s=None,
                episode_detected=bool(alarms) if record.label == "anomalous" else None,
                window_scores=[score(model, w) for w in ws])
