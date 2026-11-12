"""Provenance-aware profiles and explicit applicability; no motor commands."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ProfileValue:
    value: str | float
    unit: str | None
    provenance: str
    source: str
    recorded_at: str
    user_approved: bool = False

    def __post_init__(self):
        if self.provenance not in {"user_reported", "manufacturer_verified", "measured", "estimated"}:
            raise ValueError("Unknown provenance; absent values should be omitted")
        if not self.source or not self.recorded_at:
            raise ValueError("Source and date required")
        if isinstance(self.value, (float, int)) and not math.isfinite(self.value):
            raise ValueError("Nonfinite profile value")


def readiness(*, module_compatible, required_channels_available, quality_ok,
              healthy_reference_verified=False, profile_available=False,
              population_model_validated=False, reference_conditions_covered=False):
    """A profile may route modules; it cannot establish normal behaviour by itself."""
    if not required_channels_available:
        return "insufficient_data"
    if not quality_ok:
        return "sensor_fault"
    if not module_compatible:
        return "unsupported_condition"
    if healthy_reference_verified and reference_conditions_covered:
        return "ready_with_installation_reference"
    if population_model_validated:
        return "ready_with_population_model"
    return "insufficient_evidence_profile_only" if profile_available else "insufficient_evidence"
