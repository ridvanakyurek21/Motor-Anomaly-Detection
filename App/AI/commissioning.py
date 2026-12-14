"""Bounded wait for the existing monitor's calibration sample requirements."""
MINIMUM_SECONDS = 30.0
EXTRA_SECONDS = 10.0


def phase_complete(monitor, duty):
    # Match hybrid.Monitor.finish_commissioning; never weaken its acceptance criteria.
    return (sum(rec['pwm_percent'] == duty for rec in monitor.comm_recs) >= 5
            and len(monitor.comm_fast.get(duty, [])) >= 10)


def wait_for_phase(monitor, duty, now, until, requested_seconds):
    # Explicit short diagnostic runs still finish and report insufficient data.
    return (requested_seconds >= MINIMUM_SECONDS and 0 <= now - until < EXTRA_SECONDS
            and not phase_complete(monitor, duty))
