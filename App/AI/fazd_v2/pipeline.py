"""FazDV2 orchestrator: fit the hybrid model and assess a window.

Pipeline:
  1. context-invariant one-class anomaly score (vibration/speed/thermal rise)
  2. physics rules (thermal, vibration, encoder, baseline-relative current)
  3. supervised fault-type classifier (known faults; may use current)
  4. combined decision (anomaly OR rule OR known-fault classifier)

The AlarmPolicy (persistence + hysteresis) is applied by the caller on the
combined boolean, so a single transient window never raises an event.
"""
import json
from pathlib import Path

from . import config, stats
from .anomaly import AnomalyScorer
from .rules import RuleEngine
from .classifier import FaultClassifier
from .alarm import AlarmPolicy

RULE_KEYS = ('supply', 'thermal', 'encoder', 'current', 'vibration')


def _feature_groups(feature_names):
    vib = sorted(f for f in feature_names if f.startswith(config.VIBRATION_PREFIX))
    speed = sorted(f for f in feature_names if f.startswith(config.SPEED_PREFIX))
    thermal = [f for f in config.THERMAL_SIGNAL if f in feature_names]
    current = sorted(f for f in feature_names if f.startswith(config.CURRENT_PREFIX))
    anomaly = vib + speed + thermal
    return {
        'vibration': vib,
        'speed': speed,
        'thermal_signal': thermal,
        'current': current,
        'anomaly': anomaly,
        'classifier': anomaly + [f for f in config.CLASSIFIER_EXTRA if f in feature_names],
    }


class FazDV2:
    def __init__(self, groups, anomaly_scorer, anomaly_threshold,
                 rule_engine, classifier, thresholds=None):
        self.groups = groups
        self.anomaly = anomaly_scorer
        self.anomaly_threshold = anomaly_threshold
        self.rules = rule_engine
        self.classifier = classifier
        self.thresholds = thresholds or dict(config.THRESHOLDS)

    # -- fit ---------------------------------------------------------------
    @classmethod
    def fit(cls, rows, feature_names, classes=None, classifier_k=None):
        classes = classes or config.CLASSES
        groups = _feature_groups(feature_names)

        healthy = [r for r in rows if r.get('session_class') == 'healthy'
                   and r.get('pwm_percent') is not None]
        # pooled (across sessions) robust stats per PWM
        stats_per_pwm = {}
        for pwm in config.PWM_STEPS:
            stat = {}
            for f in groups['anomaly']:
                vals = [r['features'][f] for r in healthy
                        if r['pwm_percent'] == pwm and r['features'].get(f) is not None]
                if not vals:
                    continue
                m, s = stats.robust_scale(vals)
                if m is not None and s:
                    stat[f] = (m, s)
            stats_per_pwm[pwm] = stat

        anomaly_scorer = AnomalyScorer(stats_per_pwm, groups['anomaly'])

        healthy_scores = [s for r in healthy for s in
                          [anomaly_scorer.score(r['features'], r['pwm_percent'])]
                          if s is not None]
        anomaly_threshold = stats.percentile(
            healthy_scores, config.THRESHOLDS['anomaly_quantile'])

        # reference baselines from healthy medians (used until a commissioning
        # session baseline is supplied at runtime)
        baselines = {}
        for pwm in config.PWM_STEPS:
            base = {}
            for f in ('current_mean', 'speed_rpm_mean', 'thermal_rise'):
                vals = [r['features'][f] for r in healthy
                        if r['pwm_percent'] == pwm and r['features'].get(f) is not None]
                if vals:
                    base[f] = stats.median(vals)
            if base:
                baselines[pwm] = base
        rule_engine = RuleEngine(baselines, session_baseline=False)

        classifier = FaultClassifier.fit(rows, groups['classifier'],
                                         classes, k=classifier_k)

        return cls(groups, anomaly_scorer, anomaly_threshold, rule_engine, classifier)

    # -- assess ------------------------------------------------------------
    def assess(self, feature_dict, pwm, session_baseline=None):
        score = self.anomaly.score(feature_dict, pwm)
        vib_z = self.anomaly.vibration_score(feature_dict, pwm)
        anomaly_alarm = score is not None and score >= self.anomaly_threshold

        rule_engine = self.rules
        if session_baseline is not None:
            rule_engine = RuleEngine(session_baseline, session_baseline=True)
        rules = rule_engine.assess(feature_dict, pwm)
        # The vibration ceiling uses pooled (cross-session) scales.  With a
        # session baseline the deployment setup may differ from the training
        # majority (14 Nov 2026: ADXL moved from the board onto the motor ->
        # vibration x10-30), and the pooled ceiling then flags a healthy motor.
        # Until a baseline-relative vibration rule has enough on-motor data,
        # it only runs without a session baseline.
        rules['vibration'] = (rule_engine.vibration(vib_z)
                              if session_baseline is None else False)

        label, confidence = self.classifier.predict(feature_dict, pwm)
        known_fault = (label is not None and label != 'healthy' and confidence >= 0.5)

        rule_alarm = any(rules[k] for k in RULE_KEYS)
        # The classifier is a *diagnosis* head, not an alarm source: absolute
        # current cannot separate a healthy 60 mA motor from imbalance without a
        # session baseline.  It labels an alarm raised by the anomaly/rules.
        alarm = bool(anomaly_alarm or rule_alarm)

        reasons = []
        if anomaly_alarm:
            reasons.append('anomaly')
        for k in RULE_KEYS:
            if rules.get(k):
                reasons.append(k)
        if known_fault:
            reasons.append(f'diagnosis:{label}')

        fault_type = label if (known_fault and alarm) else ('unknown' if alarm else None)
        if rules.get('supply'):
            fault_type = 'supply_loss'   # physical cause outranks any learned label
        elif rules.get('current') and fault_type == 'unknown':
            fault_type = 'overload'

        return {
            'pwm': pwm,
            'anomaly_score': score,
            'anomaly_threshold': self.anomaly_threshold,
            'anomaly_alarm': anomaly_alarm,
            'vibration_z': vib_z,
            'rules': rules,
            'classifier': label,
            'classifier_confidence': confidence,
            'alarm': alarm,
            'fault_type': fault_type,
            'reasons': reasons,
            'top_features': self.anomaly.top_features(feature_dict, pwm),
        }

    # -- persistence -------------------------------------------------------
    def new_alarm_policy(self):
        return AlarmPolicy(self.anomaly_threshold)

    # -- serialization -----------------------------------------------------
    def to_dict(self):
        return {
            'schema': 'faz-d-v2',
            'thresholds': self.thresholds,
            'anomaly_threshold': self.anomaly_threshold,
            'groups': self.groups,
            'anomaly': {
                'features': self.anomaly.features,
                'stats_per_pwm': {str(p): {f: [m, s] for f, (m, s) in stat.items()}
                                  for p, stat in self.anomaly.stats_per_pwm.items()},
            },
            'baselines': {str(p): b for p, b in self.rules.baselines.items()},
            'classifier': self.classifier.to_dict(),
        }

    @classmethod
    def from_dict(cls, d):
        groups = d['groups']
        stats_per_pwm = {int(p): {f: (m, s) for f, (m, s) in stat.items()}
                         for p, stat in d['anomaly']['stats_per_pwm'].items()}
        anomaly = AnomalyScorer(stats_per_pwm, d['anomaly']['features'])
        rules = RuleEngine({int(p): b for p, b in d.get('baselines', {}).items()},
                           session_baseline=False)
        classifier = FaultClassifier.from_dict(d['classifier'])
        return cls(groups, anomaly, d['anomaly_threshold'], rules, classifier,
                   thresholds=d.get('thresholds'))

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + '\n')

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text()))
