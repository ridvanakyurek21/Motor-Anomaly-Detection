"""Physics-based rules, kept separate from the learned scorer.

Every rule is interpretable and has an explicit threshold.  The current-overload
rule is *baseline-relative*: it compares against the session's commissioning
baseline, so a motor that is healthy at 20 mA and one that is healthy at 60 mA
are both fine, while a rise against *its own* baseline is flagged.

Bench findings behind the rules (14 Nov 2026):
  * the 12 V supply can drop out while the firmware keeps commanding duty; the
    motor then stops, which used to look like an encoder fault -> ``supply``
    rule, and the encoder rule only runs while the bus is up and the motor
    draws current;
  * warm-up shifts the mean current of a healthy motor by up to ~27 % between
    sessions of the same boot, but not its ripple; mechanical friction raises
    both -> overload needs mean AND std above the session baseline.
"""
from . import config


class RuleEngine:
    def __init__(self, baselines=None, session_baseline=False):
        # baselines: {int(pwm): {'current_mean':, 'current_std':, 'speed_rpm_mean':,
        #                        'thermal_rise':}}
        # session_baseline=False -> these are pooled *reference* medians, so the
        #   current overload rule is disabled (absolute current is context).
        # session_baseline=True  -> baselines came from this session's own
        #   commissioning run, so the overload rule is meaningful.
        self.baselines = baselines or {}
        self.session_baseline = session_baseline

    def assess(self, f, pwm):
        pwm = int(pwm)
        th = config.THRESHOLDS
        base = self.baselines.get(pwm)
        out = {
            'thermal': False,
            'encoder': False,
            'current': False,
            'vibration': False,
            'supply': False,
            'thermal_excess_c': None,
            'current_ratio': None,
            'current_std_ratio': None,
            'speed_ratio': None,
        }

        # supply: the 12 V bus is gone -> the motor is not at the commanded
        # operating point; every other rule would only see the consequence.
        voltage = f.get('voltage_mean')
        out['supply'] = bool(pwm and voltage is not None and voltage < th['supply_min_v'])
        current = f.get('current_mean')
        running = current is None or current >= th['running_min_a']

        # thermal rise above the session baseline rise
        rise = f.get('thermal_rise')
        if rise is not None:
            ref_rise = base.get('thermal_rise') if base else None
            if ref_rise is not None:
                out['thermal_excess_c'] = rise - ref_rise
                out['thermal'] = out['thermal_excess_c'] >= th['thermal_rise_excess_c']

        # encoder: commanded, supplied and driven, but no speed reported.  A
        # missing speed feature (masked dropout / encoder disabled) is not a
        # fault signal on its own.
        speed = f.get('speed_rpm_mean')
        if pwm and speed is not None and not out['supply'] and running:
            out['encoder'] = speed < th['encoder_min_rpm']

        # current overload: only meaningful relative to a session baseline
        if base and base.get('current_mean') and current is not None and not out['supply']:
            ratio = current / base['current_mean']
            out['current_ratio'] = ratio
            std, ref_std = f.get('current_std'), base.get('current_std')
            std_ratio = std / ref_std if (std is not None and ref_std) else None
            out['current_std_ratio'] = std_ratio
            ref_speed = base.get('speed_rpm_mean')
            if ref_speed and speed is not None:
                out['speed_ratio'] = speed / ref_speed
            speed_ok = (out['speed_ratio'] is None
                        or out['speed_ratio'] >= th['speed_ratio_min'])
            if self.session_baseline:
                severe = ratio >= th['current_severe_ratio']
                rough = std_ratio is not None and std_ratio >= th['current_std_ratio']
                out['current'] = severe or (ratio >= th['current_overload_ratio']
                                            and rough and speed_ok)
            else:
                # reference baseline (pooled healthy medians): a healthy motor
                # can legitimately sit at 20..60 mA, so absolute current cannot
                # be judged against another session.  Only a commissioning
                # session baseline enables the overload rule.
                out['current'] = False

        return out

    def vibration(self, vibration_z):
        return vibration_z >= config.THRESHOLDS['vibration_z']
