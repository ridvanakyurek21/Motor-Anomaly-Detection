"""Faz D v2 — hybrid motor condition monitoring.

Design (see docs/FAZ_D_V2_MIMARI.md):

  anomaly    one-class scorer over context-invariant signals
             (vibration, speed, thermal rise) — robust to ambient and
             absolute-current drift (healthy 20..60 mA is not a fault).
  rules      physics limits (thermal rise, vibration ceiling, encoder,
             baseline-relative current overload) — separate from the learned
             scorer so thresholds stay interpretable.
  classifier session-grouped supervised fault-type labeler (centroid + kNN)
             for *known* faults, where labels make the context explicit.
  alarm      persistence + hysteresis, applied after the three heads.

Everything is pure Python so it runs on the edge without numpy/sklearn.
"""
from .pipeline import FazDV2
from .config import THRESHOLDS, PWM_STEPS

__all__ = ['FazDV2', 'THRESHOLDS', 'PWM_STEPS']
