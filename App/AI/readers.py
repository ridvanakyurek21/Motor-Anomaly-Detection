"""Verified OpenBLDC CSV and existing UART-v1 SQLite adapters (read only)."""

import csv
from pathlib import Path
import re
import sqlite3

from App.PC.api_v1 import decode_sample
from .schema import Channel, Point, Record

OPENBLDC_NAME = re.compile(
    r"analize_(healthy|front_ball|rear_ball|misalignment)(\d+)"
    r"(?:_(ENV|SF))?_(\d+)rpm_(\d+)mA_(bat|mait)\.csv$"
)
OPENBLDC_COLUMNS = {
    "t_us", "ax", "ay", "az", "ax1", "ay1", "az1", "shunt_raw",
    "bus_raw", "curr_raw", "pg_rpm", "seq", "dt",
}


def openbldc_record(path, version, digest):
    path = Path(path)
    match = OPENBLDC_NAME.fullmatch(path.name)
    if not match:
        raise ValueError("Unrecognised OpenBLDC filename; no guessed labels")
    state, code, quality, rpm, load, supply = match.groups()
    # Upstream describes the prefix as motor identity, but its numeric example
    # contradicts that rule. Keep a provisional grouping, not a verified motor ID.
    prefix = code[:-1]
    if not prefix:
        raise ValueError("Missing motor prefix")
    label = "sensor_fault" if quality == "SF" else (
        "unknown" if quality == "ENV" else ("healthy" if state == "healthy" else "anomalous")
    )
    channels = tuple(
        Channel(axis, "acceleration", "g", "front_bearing_ring", "typical_128000_LSB_per_g")
        for axis in ("x", "y", "z")
    ) + (
        Channel("current", "dc_driver_input_current", "A", "before_BLDC_driver", "source_scale"),
        Channel("voltage", "dc_bus_voltage", "V", "before_BLDC_driver", "source_scale"),
    )
    return Record(
        "OpenBLDCData", version, path.stem, "openbldc:prefix:" + prefix,
        "provisional_filename_prefix; upstream numeric example inconsistent",
        "BLDC_57BYA54-24-01", label, "upstream_filename; not independently diagnosed",
        digest, channels,
        dict(speed_setpoint_rpm=int(rpm), brake_setting_ma=int(load), supply=supply,
             source_state=state, quality=quality or "clean", regime="source_steady_recording"),
        defect_instance=None if state == "healthy" else "openbldc:shared:" + state,
    )


def openbldc_points(path):
    with Path(path).open(newline="") as stream:
        reader = csv.DictReader(stream)
        if set(reader.fieldnames or ()) != OPENBLDC_COLUMNS:
            raise ValueError("Unexpected CSV columns")
        for row in reader:
            raw_axes = tuple(int(row[key]) for key in ("ax", "ay", "az"))
            rail_warning = any(x <= -524288 or x >= 524287 for x in raw_axes)
            yield Point(
                int(row["t_us"]), int(row["seq"]),
                tuple(x / 128000 for x in raw_axes)
                + (int(row["curr_raw"]) * (10 / 32768), int(row["bus_raw"]) * 0.00125),
                flags=4 if rail_warning else 0,
                sequence_bits=16,
            )


SQLITE_CHANNELS = {
    1: tuple(Channel(a, "acceleration_raw", "count", "unknown", "unverified") for a in "xyz"),
    2: (Channel("current", "dc_current", "A", "unverified_wiring", "unverified"),
        Channel("voltage", "dc_bus_voltage", "V", "unverified_wiring", "unverified"),
        Channel("power", "electrical_power", "W", "unverified_wiring", "unverified")),
    3: (Channel("temperature", "probe_temperature", "degC", "unknown", "Beta3950_assumed"),
        Channel("adc", "adc_code", "count", "PA0", "unverified"),
        Channel("resistance", "resistance", "ohm", "probe", "assumed_divider")),
    4: (Channel("temperature", "ambient_temperature_candidate", "degC", "unknown", "unverified"),
        Channel("pressure", "pressure", "Pa", "unknown", "factory"),
        Channel("humidity", "relative_humidity", "%RH", "unknown", "factory")),
    5: (Channel("rpm", "shaft_speed", "RPM", "gearbox_output_assumed", "CPR_assumed"),
        Channel("position", "position", "count", "gearbox_output_assumed", "CPR_assumed")),
}


class SQLiteReader:
    """Short read-only transaction; never constructs Store/DeviceClient or sends ACKs."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        self.db.execute("PRAGMA query_only=ON")

    def close(self):
        self.db.close()

    def records(self, digest):
        rows = self.db.execute(
            "SELECT device,boot,sensor,MIN(record),MAX(record) FROM samples "
            "GROUP BY device,boot,sensor ORDER BY device,boot,sensor"
        )
        for device, boot, sensor, low, high in rows:
            if sensor not in SQLITE_CHANNELS:
                raise ValueError("Unsupported sensor")
            yield Record(
                "STM32_UART_v1", "API1.1/schema1", f"{device}:{boot}:{sensor}",
                "stm32:" + device, "device UID only; motor replacement history unknown",
                "unknown", "unknown", "no health annotation", digest, SQLITE_CHANNELS[sensor],
                dict(device=device, boot=boot, sensor=sensor, first_record=low, last_record=high),
            )

    def points(self, record):
        c = record.conditions
        rows = self.db.execute(
            "SELECT raw FROM samples WHERE device=? AND boot=? AND sensor=? "
            "ORDER BY record", (c["device"], c["boot"], c["sensor"]),
        )
        for (raw,) in rows:
            sample = decode_sample(raw)
            values = sample["values"]
            yield Point(sample["timestamp_us"], sample["sequence"],
                        tuple(values.values()) if values is not None else None,
                        sample["status"], sample["flags"])
