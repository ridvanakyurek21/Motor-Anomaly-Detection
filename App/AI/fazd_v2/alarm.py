"""Alarm policy: persistence + hysteresis.

A single transient window must not raise an alarm; the underlying signal has to
stay anomalous for `persistence_windows` consecutive windows.  Once raised, the
alarm clears only when the score drops below `hysteresis_off_ratio` of the
threshold (prevents chattering).
"""
from . import config


class AlarmPolicy:
    def __init__(self, threshold, persistence=None, hysteresis_off_ratio=None):
        self.threshold = threshold
        self.persistence = (config.THRESHOLDS['persistence_windows']
                            if persistence is None else persistence)
        self.hysteresis_off_ratio = (config.THRESHOLDS['hysteresis_off_ratio']
                                     if hysteresis_off_ratio is None else hysteresis_off_ratio)
        self.streak = 0
        self.active = False

    def update(self, score):
        """Feed a scalar score; returns (new_state, state_changed)."""
        on = score is not None and score >= self.threshold
        off = score is not None and score < self.threshold * self.hysteresis_off_ratio

        if self.active:
            if off:
                self.active = False
                self.streak = 0
                return False, True
            return True, False

        self.streak = self.streak + 1 if on else 0
        if self.streak >= self.persistence:
            self.active = True
            return True, True
        return False, False

    def reset(self):
        self.streak = 0
        self.active = False
