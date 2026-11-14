"""Physics-based rules, kept separate from the learned scorer.

Every rule is interpretable and has an explicit threshold.  The current-overload
rule is *baseline-relative*: it compares against the session's commissioning
baseline, so a motor that is healthy at 20 mA and one that is healthy at 60 mA
are both fine, while a +20 % rise against *its own* baseline is flagged.
"""
from . import config


class RuleEngine:
    def __init__(self, baselines=None, session_baseline=False):
        # baselines: {int(pwm): {'current_mean':, 'speed_rpm_mean':, 'thermal_rise':}}
        # session_baseline=False -> these are pooled *reference* medians, so the
        #   moderate (1.2x) current rule is disabled; only severe (2x) applies.
        # session_baseline=True  -> baselines came from this session's own
        #   commissioning run, so the 1.2x overload rule is meaningful.
        self.baselines = baselines or {}
        self.session_baseline = session_baseline

    def assess(self, f, pwm):
        pwm = int(pwm)
        base = self.baselines.get(pwm)
        out = {
            'thermal': False,
            'encoder': False,
            'current': False,
            'vibration': False,
            'thermal_excess_c': None,
            'current_ratio': None,
            'speed_ratio': None,
        }

        # thermal rise above the session baseline rise
        rise = f.get('thermal_rise')
        if rise is not None:
            ref_rise = base.get('thermal_rise') if base else None
            if ref_rise is not None:
                out['thermal_excess_c'] = rise - ref_rise
                out['thermal'] = out['thermal_excess_c'] >= config.THRESHOLDS['thermal_rise_excess_c']

        # encoder: commanded (pwm > 0) but no speed
        if pwm and f.get('speed_rpm_mean') is not None:
            out['encoder'] = f['speed_rpm_mean'] < config.THRESHOLDS['encoder_min_rpm']

        # current overload: only meaningful relative to a session baseline
        if base and base.get('current_mean'):
            current = f.get('current_mean')
            if current is not None:
                out['current_ratio'] = current / base['current_mean']
                speed = f.get('speed_rpm_mean')
                ref_speed = base.get('speed_rpm_mean')
                if ref_speed:
                    out['speed_ratio'] = speed / ref_speed if speed is not None else None
                ratio = out['current_ratio']
                speed_ok = (out['speed_ratio'] is None
                            or out['speed_ratio'] >= config.THRESHOLDS['speed_ratio_min'])
                if self.session_baseline:
                    out['current'] = ratio >= config.THRESHOLDS['current_overload_ratio'] and (
                        ratio >= config.THRESHOLDS['current_severe_ratio'] or speed_ok)
                else:
                    # reference baseline (pooled healthy medians): a healthy motor
                    # can legitimately sit at 20..60 mA, so absolute current cannot
                    # be judged against another session.  Only a commissioning
                    # session baseline enables the overload rule.
                    out['current'] = False

        return out

    def vibration(self, vibration_z):
        return vibration_z >= config.THRESHOLDS['vibration_z']
