"""Faz D v2 configuration.

Feature philosophy (from real-world condition monitoring, e.g. Azure PdM,
MatPiech motor-fault-diagnosis, MCSA):

  * Vibration, speed and *thermal rise* are the context-invariant fault
    signals — a healthy motor at 20 mA and a healthy motor at 60 mA produce
    the same vibration/speed profile, so only these enter the one-class score.
  * Absolute ambient/motor temperature and absolute current are *context*:
    they vary with weather, load and motor-to-motor spread.  They are excluded
    from the one-class score.
  * Current is used only (a) as a *baseline-relative* overload rule and
    (b) inside the supervised fault classifier, where class labels make the
    context explicit.
"""

# Prefix / name groups used at fit time (kept prefix-based so new features
# added to the feature extractor are picked up automatically).
VIBRATION_PREFIX = 'vib_'
SPEED_PREFIX = 'speed_'
CURRENT_PREFIX = 'current_'
THERMAL_SIGNAL = ('thermal_rise', 'thermal_slope')
THERMAL_ABSOLUTE = ('thermal_ambient_mean', 'thermal_motor_mean')

PWM_STEPS = (40, 60, 80)

THRESHOLDS = {
    # one-class anomaly: alarm when score >= 99th percentile of healthy scores
    'anomaly_quantile': 0.99,
    # physics rules
    'thermal_rise_excess_c': 10.0,   # degC above session baseline rise
    'vibration_z': 45.0,             # robust-z ceiling on vibration features
    'encoder_min_rpm': 1.0,          # commanded but (near) zero speed => encoder
    # current overload vs a *session* baseline (14 Nov 2026 bench data):
    # healthy same-boot session pairs shift the mean current by up to x1.27
    # (warm-up, healthy-03 vs healthy-02) but keep the current std within
    # ~x1.9; hand-applied friction raises both (overload-01: mean x1.16-1.32,
    # std x1.4-4).  Thresholds are chosen from the healthy pairs only.
    'current_overload_ratio': 1.15,  # mean current / baseline at or above this ...
    'current_std_ratio': 2.0,        # ... AND current std / baseline at or above this
    'current_severe_ratio': 2.0,     # severe overload on the mean alone
    'speed_ratio_min': 0.98,         # below this the rise is load, not overload
    # supply / operating-point gates
    'supply_min_v': 11.0,            # INA bus voltage below this => 12 V supply loss
    'running_min_a': 0.015,          # motor counts as driven above this mean current
    # alarm policy
    'persistence_windows': 2,        # consecutive windows before an alarm
    'hysteresis_off_ratio': 0.8,     # clear when score drops below 80% of threshold
}

CLASSES = ('healthy', 'imbalance', 'encoder')

# Supervised classifier uses the anomaly features plus current (labels exist).
CLASSIFIER_EXTRA = ('current_mean', 'current_std', 'current_peak', 'current_per_rpm')

# kNN neighbour count for the fault-type classifier.
CLASSIFIER_K = 3
