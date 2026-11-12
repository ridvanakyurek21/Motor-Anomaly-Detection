"""Evidence-aware acquisition records. Coexists with the frozen schema-1 pilot."""
from dataclasses import asdict, dataclass
import math
import re


@dataclass(frozen=True)
class FileRef:
    path: str
    sha256: str
    representation: str

    def __post_init__(self):
        if not self.path or not re.fullmatch('[0-9a-f]{64}', self.sha256):
            raise ValueError('File reference requires path and SHA-256')


@dataclass(frozen=True)
class ChannelV2:
    name: str
    quantity: str
    unit: str | None
    unit_evidence: str
    location: str
    calibration: str


@dataclass(frozen=True)
class RecordV2:
    record_id: str
    source: str
    source_version: str
    files: tuple[FileRef, ...]
    channels: tuple[ChannelV2, ...]
    motor_family: str
    physical_motor_id: str | None
    session_id: str | None
    conservative_asset_group: str
    equivalence_group: str
    health: str
    acquisition_quality: str
    annotation_evidence: str
    conditions: dict
    time_origin: str
    nominal_grid_hz: float
    audited_median_hz: float | None
    shared_defect_group: str | None = None
    seen_in_pilot: bool = False
    split: str | None = None
    schema_version: int = 2

    def __post_init__(self):
        if self.health not in {'healthy','anomalous','unknown','not_applicable'}:
            raise ValueError('Unknown health label')
        if self.time_origin not in {'source_timestamp','source_nominal_synthetic'}:
            raise ValueError('Unknown time origin')
        if not self.record_id or not self.files or not self.channels or not self.annotation_evidence:
            raise ValueError('Missing record evidence')
        if len({c.name for c in self.channels}) != len(self.channels):
            raise ValueError('Duplicate channel name')
        if not math.isfinite(self.nominal_grid_hz) or self.nominal_grid_hz<=0:
            raise ValueError('Invalid nominal rate')
        if self.split is not None:
            raise ValueError('Adapters do not assign experimental splits')

    def dictionary(self):
        return asdict(self)


@dataclass(frozen=True)
class SampleV2:
    index: int
    timestamp_us: int
    sequence: int
    raw_values: tuple[float | int, ...]
    values: tuple[float, ...]
    channel_issues: tuple[tuple[str, ...], ...]
    time_issues: tuple[str, ...] = ()
    time_estimated: bool = False

    def __post_init__(self):
        if not (len(self.raw_values)==len(self.values)==len(self.channel_issues)):
            raise ValueError('Channel alignment mismatch')

    def usable(self, indices):
        return all(not self.channel_issues[i] and math.isfinite(self.values[i]) for i in indices)
