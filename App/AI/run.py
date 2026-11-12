"""Reproducible offline pilot: python3 -m App.AI.run --help."""

import argparse
import json
from pathlib import Path
import platform
import sqlite3

from .model import FEATURE_SCHEMA, applicability, audit, evaluate_run, fit_reference, windows
from .readers import SQLiteReader, openbldc_points, openbldc_record
from .schema import sha256, validate_split, write_json

ROOT = Path(__file__).resolve().parent


def pilot(dataset, output):
    manifest_path = dataset / "download_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest["license"] != "CC-BY-4.0":
        raise ValueError("Unexpected source licence; review before training")
    records, paths = [], {}
    for item in manifest["files"]:
        path = (dataset / item["path"]).resolve()
        if not path.is_relative_to(dataset.resolve()):
            raise ValueError("Manifest path escapes dataset")
        if sha256(path) != item["sha256"] or path.stat().st_size != item["bytes"]:
            raise ValueError("Source checksum/size mismatch: " + str(path))
        record = openbldc_record(path, manifest["version"], item["sha256"])
        records.append(record)
        paths[record.run_id] = path
    # Fixed before feature extraction. No anomaly in train/calibration; no
    # threshold/window/feature selection on test labels. SF stays quarantined.
    main = [r for r in records if r.label != "sensor_fault"]
    roles = {"openbldc:prefix:1": "train", "openbldc:prefix:2": "calibration",
             "openbldc:prefix:3": "test"}
    split = validate_split(main, roles)
    split.update({r.run_id: "quarantine" for r in records if r.label == "sensor_fault"})
    write_json(output / "split.json", dict(
        unit="provisional_motor_filename_prefix", assignment=split,
        independent_motor_claim=False,
        reason="Upstream motor-number example contradicts prefix rule; shared defects across motors",
    ))
    metadata, extracted, quality = {}, {}, {}
    for r in records:
        q = audit(openbldc_points(paths[r.run_id]))
        quality[r.run_id] = q
        metadata[r.run_id] = r.dictionary()
        if split[r.run_id] == "quarantine":
            extracted[r.run_id] = []
            continue
        if q["nonmonotonic"] or q["nonfinite"]:
            raise ValueError("Invalid raw timestamps/values")
        fs = round(q["median_rate_hz"] / 100)*100
        if abs(fs/q["median_rate_hz"]-1) > 0.01:
            raise ValueError("Input sample rate outside first reader support")
        extracted[r.run_id] = list(windows(openbldc_points(paths[r.run_id]), fs))
        quality[r.run_id]["filter_input_grid_hz"] = fs
        quality[r.run_id]["eligible_windows"] = len(extracted[r.run_id])
    train = [w for r in records if split[r.run_id] == "train" for w in extracted[r.run_id]]
    calibration = [w for r in records if split[r.run_id] == "calibration" for w in extracted[r.run_id]]
    model = fit_reference(train, calibration)
    train_records = [r for r in records if split[r.run_id] == "train"]
    signature = train_records[0].conditions.copy()
    signature.pop("source_state")
    model.update(model_version="pilot-mad-v1", deployment_approved=False,
                 motor_family=train_records[0].motor_family, channels=metadata[train_records[0].run_id]["channels"],
                 supported_conditions=signature, source_version=manifest["version"],
                 adaptation="frozen reference; no automatic healthy labels or online update",
                 threshold_policy="max(3, normal calibration 99th percentile); 2 consecutive 4s windows")
    results = []
    for r in records:
        if split[r.run_id] != "test":
            continue
        if applicability(model, r) != "research_only":
            raise ValueError("Test condition outside fitted scope")
        results.append(evaluate_run(model, r, extracted[r.run_id], quality[r.run_id]["elapsed_s"]))
    normal = [r for r in results if r["label"] == "healthy"]
    anomalous = [r for r in results if r["label"] == "anomalous"]
    normal_hours = sum(r["decided_s"] for r in normal)/3600
    report = dict(
        status="research_smoke_experiment_not_product_validation", independent_motor_claim=False,
        source_commit=manifest["version"], source_manifest_sha256=sha256(manifest_path),
        python=platform.python_version(), dependencies="Python standard library only",
        feature_schema=FEATURE_SCHEMA, split=split, train_windows=len(train),
        calibration_windows=len(calibration), test_runs=results,
        false_alarm_events=sum(r["alarm_events"] for r in normal), normal_decided_hours=normal_hours,
        false_alarms_per_decided_normal_hour=(sum(r["alarm_events"] for r in normal)/normal_hours) if normal_hours else None,
        anomalous_recording_episodes=len(anomalous),
        detected_recording_episodes=sum(r["episode_detected"] for r in anomalous),
        fault_onset_recall=None, fault_onset_delay_p50_s=None, fault_onset_delay_p95_s=None,
        limits=["Only one family, one selected speed/load/supply; six files, five used for modelling",
                "Motor groups provisional; shared fault specimen; no independent-defect generalisation",
                "File-level labels, no fault-onset timestamps: recording episodes are not fault events",
                "Short normal exposure does not validate a long-term false-alarm target",
                "Ideal causal FIR output is not an ADXL345 sensor emulation",
                "No STM32 inference: family, mounting and calibration bridge not validated",
                "Electrical channels are ingested, not model features; no invented thermal channels"],
    )
    write_json(output / "records.json", metadata)
    write_json(output / "quality.json", quality)
    write_json(output / "model.json", model)
    write_json(output / "features.json", extracted)
    write_json(output / "evaluation.json", report)
    source_files = sorted(ROOT.glob("*.py"))
    write_json(output / "reproduction.json", dict(
        command="python3 -m App.AI.run pilot", source_sha256={p.name: sha256(p) for p in source_files},
        raw_manifest_sha256=sha256(manifest_path),
        filter=dict(kind="causal Hamming FIR", taps=255, cutoff_hz=35, output_hz=100,
                    interpolation="timestamp linear; <=1 input interval availability delay",
                    warmup="discard full filter warmup after each discontinuity"),
        alarm=dict(consecutive_windows=2, window_s=4, merging="continuous positive windows only"),
    ))
    print(json.dumps({k: v for k, v in report.items() if k not in ("test_runs", "limits", "split")}, indent=2))


def sqlite_audit(path, output, model_path=None):
    model = json.loads(model_path.read_text()) if model_path else None
    reader = SQLiteReader(path)
    try:
        # SQLite backup produces a transactionally consistent scratch snapshot,
        # including committed WAL pages. The source is never checkpointed/written.
        snapshot = output / "sqlite_snapshot.sqlite"
        output.mkdir(parents=True, exist_ok=True)
        if snapshot.resolve() == path.resolve() or snapshot.exists():
            raise ValueError("Snapshot output must be a new file distinct from source")
        destination = sqlite3.connect(snapshot)
        try:
            reader.db.backup(destination)
        finally:
            destination.close()
    finally:
        reader.close()
    digest = sha256(snapshot)
    reader = SQLiteReader(snapshot)
    try:
        records = list(reader.records(digest))
        results = {r.run_id: dict(metadata=r.dictionary(), quality=audit(reader.points(r)),
                                  inference=applicability(model, r) if model else "not_evaluated_no_model",
                                  training_eligibility="unlabelled; quarantine from healthy training")
                   for r in records}
        write_json(output / "sqlite_quality.json", dict(
            snapshot_sha256=digest, records=results,
            total_samples=sum(r["quality"]["samples"] for r in results.values()),
            note="Same shared Record/Point schema; snapshot hash covers multiple sensor runs; no model transfer asserted",
        ))
        print(json.dumps(dict(total_samples=sum(r["quality"]["samples"] for r in results.values()),
                              runs=len(records), training_labels="unknown")))
    finally:
        reader.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pilot")
    p.add_argument("--dataset", type=Path, default=ROOT / "datasets/openbldc")
    p.add_argument("--output", type=Path, default=ROOT / "results/openbldc-pilot-v1")
    p = sub.add_parser("sqlite")
    p.add_argument("database", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--model", type=Path, help="Optional model; reports applicability, never moves motor")
    args = parser.parse_args()
    if args.command == "pilot":
        pilot(args.dataset, args.output)
    else:
        sqlite_audit(args.database, args.output, args.model)


if __name__ == "__main__":
    main()
