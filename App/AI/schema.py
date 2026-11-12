"""Shared acquisition schema. Unknown identity/health is never inferred as healthy."""

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path

SCHEMA_VERSION = 1


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


@dataclass(frozen=True)
class Channel:
    name: str
    quantity: str
    unit: str
    location: str
    calibration: str


@dataclass(frozen=True)
class Record:
    source: str
    version: str
    run_id: str
    asset_group: str
    identity_evidence: str
    motor_family: str
    label: str
    label_source: str
    file_sha256: str
    channels: tuple[Channel, ...]
    conditions: dict = field(default_factory=dict)
    defect_instance: str | None = None
    synthetic: bool = False
    schema_version: int = SCHEMA_VERSION

    def dictionary(self):
        return asdict(self)


@dataclass(frozen=True)
class Point:
    timestamp_us: int
    sequence: int
    values: tuple[float, ...] | None
    status: int = 0
    flags: int = 0
    sequence_bits: int = 32


def validate_split(records, assignment):
    """Assign entire motor groups BEFORE windowing; refuse duplicate files/runs."""
    if set(assignment.values()) - {"train", "calibration", "test", "quarantine"}:
        raise ValueError("Unknown split")
    seen_files, seen_runs = {}, set()
    for record in records:
        if record.asset_group not in assignment:
            raise ValueError("Missing asset assignment")
        if record.run_id in seen_runs:
            raise ValueError("Duplicate run identity")
        seen_runs.add(record.run_id)
        if record.file_sha256 in seen_files:
            raise ValueError("Duplicate content, including renamed files")
        seen_files[record.file_sha256] = record.run_id
        role = assignment[record.asset_group]
        if role in ("train", "calibration") and record.label != "healthy":
            raise ValueError("Only source-labelled healthy runs may fit the normal reference")
        if record.synthetic and role == "test":
            raise ValueError("Synthetic data cannot be the real-world test")
    return {r.run_id: assignment[r.asset_group] for r in records}
