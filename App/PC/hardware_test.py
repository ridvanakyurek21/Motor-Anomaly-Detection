#!/usr/bin/env python3
"""Live commissioning tests: short pulses or --high-speed-30s profile.

Uses the existing gateway/protocol; never flashes or changes firmware. Close
console.py first. Results are observations, not sensor calibration certificates.
"""

import argparse
from contextlib import closing
from collections import deque
import json
from pathlib import Path
import sqlite3
import statistics
import struct
import time

if __package__:
    from . import gateway
    from .console import discover
else:
    import gateway
    from console import discover

NAMES = {1: "ADXL345", 2: "INA226", 3: "NTC", 4: "BME280", 5: "ENCODER"}


def ms():
    return time.monotonic_ns() // 1_000_000


def position(sample):
    value = ((sample["values"][2] & 0xFFFFFFFF) << 32) | (sample["values"][1] & 0xFFFFFFFF)
    return value - (1 << 64) if value & (1 << 63) else value


def motion_sample_unsafe(sample, allow_zero_bus_voltage=False):
    return sample["status"] != 0 or (
        sample["sensor"] == 2
        and (
            bool(sample["flags"] & 4)
            or abs(sample["values"][0]) >= 750000
            or (sample["values"][1] < 1000
                and not (allow_zero_bus_voltage and sample["values"][1] == 0))
        )
    )


def motor_supply_mv(samples):
    values = [s["values"][1] for s in samples if s["sensor"] == 2 and s["status"] == 0]
    return statistics.median(values) if values else None


def ramp_steps(duty, fine_from=None):
    if not 1 <= abs(duty) <= 100:
        raise ValueError("Ramp duty must be nonzero and within -100..100")
    sign = 1 if duty > 0 else -1
    if fine_from is not None:
        if not 20 <= fine_from <= abs(duty):
            raise ValueError("Fine ramp start must be within 20..target")
        return [sign * d for d in range(20, fine_from, 5)] + [
            sign * d for d in range(fine_from, abs(duty) + 1)
        ]
    return [sign * d for d in range(20, abs(duty), 5)] + [duty]


def sensor_verdict(sensor, samples):
    rows = [s for s in samples if s["sensor"] == sensor]
    good = [s for s in rows if s["status"] == 0]
    detail = {
        "samples": len(rows),
        "valid": len(good),
        "driver_errors": sorted({s["status"] for s in rows if s["status"]}),
        "gap_samples": sum(bool(s["flags"] & 2) for s in rows),
        "calibration_or_range_warning": any(s["flags"] & 4 for s in rows),
    }
    if not rows:
        return "FAIL", dict(detail, reason="No fresh samples")
    if len(good) != len(rows):
        return "FAIL", dict(detail, reason="Driver returned an error")
    if len({s["sequence"] for s in good}) < 2 or len({s["timestamp_us"] for s in good}) < 2:
        return "FAIL", dict(detail, reason="Sample counter or timestamp did not advance")
    detail["last_values"] = good[-1]["values"]
    # Broad plausibility checks, deliberately not accuracy/calibration checks.
    checks = {
        1: lambda v: 32 <= sum(x * x for x in v) ** 0.5 <= 2048,
        2: lambda v: 0 <= v[1] <= 36000,
        3: lambda v: -40000 <= v[0] <= 125000 and 0 < v[1] < 4095 and v[2] > 0,
        4: lambda v: -40000 <= v[0] <= 85000 and 30000 <= v[1] <= 110000 and 0 <= v[2] <= 100000,
        5: lambda v: True,
    }
    if not all(checks[sensor](s["values"]) for s in good):
        return "FAIL", dict(detail, reason="Outside broad plausibility bounds")
    return "PASS", dict(detail, reason="Fresh valid data; physical accuracy not verified")


class ObservedStore(gateway.Store):
    def __init__(self, filename, uid):
        super().__init__(filename, uid, "bench-" + uid, "motor", "bench:v2")
        self.samples = []
        self.health = None
        self.info = None

    def commit_sample(self, payload):
        if len(payload) != 40:
            raise ValueError("sample format")
        boot, record, stamp, seq, status, a, b, c = struct.unpack_from("<IIQIiiii", payload, 4)
        known = self.db.execute(
            "SELECT 1 FROM samples WHERE device=? AND boot=? AND record=?",
            (self.device_id, boot, record),
        ).fetchone()
        ack = super().commit_sample(payload)
        if known is None:
            self.samples.append(
                dict(
                    sensor=payload[2],
                    flags=payload[3],
                    record=record,
                    timestamp_us=stamp,
                    sequence=seq,
                    status=status,
                    values=[a, b, c],
                    host_ms=ms(),
                )
            )
        return ack

    def message(self, payload):
        super().message(payload)
        if payload[1] == 131 and len(payload) == 52:
            self.health = list(struct.unpack_from("<11I", payload, 8))
        if payload[1] == 128 and len(payload) == 76:
            self.info = payload.hex()


def restore_history(store, candidates, *, preserve_installations=False, boot=None):
    """Merge durable records from earlier runs; never invent ACK coverage."""
    # Streaming merge: history size must not determine Python RAM usage.
    ownership_check="" if preserve_installations else " OR s.installation != NEW.installation"
    store.db.executescript("""CREATE TEMP TRIGGER qualification_identity_guard
      BEFORE INSERT ON samples WHEN EXISTS(
        SELECT 1 FROM samples s WHERE s.device=NEW.device AND s.boot=NEW.boot
          AND s.record=NEW.record AND (s.raw != NEW.raw"""+ownership_check+"""))
      BEGIN SELECT RAISE(ABORT,'History record identity collision'); END;""")
    with store.db:
        for path in candidates:
            if not path.is_file():
                continue
            with closing(
                sqlite3.connect("file:" + str(path.resolve()) + "?mode=ro", uri=True)
            ) as source:
                cursor = source.execute("SELECT * FROM samples WHERE device=?" + (" AND boot=?" if boot is not None else ""), (store.device_id,boot) if boot is not None else (store.device_id,))
                while True:
                    batch = cursor.fetchmany(512)
                    if not batch:
                        break
                    if not preserve_installations and any(row[3] != store.installation for row in batch):
                        raise ValueError("History installation mismatch")
                    store.db.executemany(
                        "INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", batch
                    )
        for (boot,) in store.db.execute(
            "SELECT DISTINCT boot FROM samples WHERE device=?", (store.device_id,)
        ).fetchall():
            contiguous = 0
            for (record,) in store.db.execute(
                "SELECT record FROM samples WHERE device=? AND boot=? ORDER BY record",
                (store.device_id, boot),
            ):
                if record != contiguous + 1:
                    break
                contiguous = record
            store.db.execute(
                "INSERT OR REPLACE INTO streams VALUES(?,?,?)", (store.device_id, boot, contiguous)
            )
    store.db.execute("DROP TRIGGER qualification_identity_guard")
    if preserve_installations:store.ack_existing_history=True
    count = store.db.execute(
        "SELECT count(*) FROM samples WHERE device=?", (store.device_id,)
    ).fetchone()[0]
    print(f"History restored: {count} records from previous console/tests", flush=True)


def history_candidates(out, seed=None):
    """Every bench report family must participate in durable ACK continuity."""
    out = Path(out)
    current = (out / "samples.sqlite").resolve()
    paths = {
        p.resolve()
        for pattern in ("hardware-*/samples.sqlite", "api-v1-hardware-*/samples.sqlite")
        for p in out.parent.glob(pattern)
        if p.resolve() != current
    }
    # One durable history replaces duplicated databases from earlier test runs.
    # Resolve relative to the report tree so isolated tests never read live data.
    canonical = out.parent.parent / "Data/bench-history.sqlite"
    if canonical.is_file() and canonical.resolve() != current:
        paths.add(canonical.resolve())
    if seed is not None and Path(seed).resolve() != current:
        paths.add(Path(seed).resolve())
    return sorted(paths)


class Bench:
    def __init__(self, port, out, seed=None):
        import serial

        self.port = serial.Serial(port, 115200, timeout=0, write_timeout=0, exclusive=True)
        self.serial_module = serial
        self.g = None
        self.boot = None
        self.frames = deque()
        self.offset = 0
        self.hb = False
        self.last_hb = 0
        self.last_hb_device = None
        self.state = None
        self.replies = {}
        self.results = []
        self.out = out
        self.seed = seed
        self.encoded = bytearray()
        self.motor_deadline = None
        self.checked_samples = 0
        self.allow_zero_bus_voltage = False

    def record(self, name, verdict, detail):
        self.results.append(dict(test=name, verdict=verdict, detail=detail))
        print(f"{verdict:10} {name}: {json.dumps(detail, ensure_ascii=False)}", flush=True)

    def write(self, frame):
        if len(self.frames) >= 8:
            return False
        self.frames.append(frame)
        return True

    def pump(self, duration):
        end = ms() + int(duration * 1000)
        while ms() < end:
            now = ms()
            if self.motor_deadline is not None and now >= self.motor_deadline:
                self.motor_deadline = None
                self.hb = False
                self.g.command(4, now)
                raise TimeoutError(
                    "Motor test wall-clock limit reached; STOP queued, heartbeat disabled"
                )
            data = self.port.read(8192)
            if self.g is None:
                uid, frame = discover(data, self.encoded)
                if uid:
                    db = self.out / "samples.sqlite"
                    self.g = gateway.Gateway(ObservedStore(db, uid))
                    candidates = history_candidates(self.out, self.seed)
                    restore_history(self.g.store, candidates)
                    data = frame
                    print("Device UID=" + uid, flush=True)
            if self.g:
                self.g.feed(data, now)
                new_samples = self.g.store.samples[self.checked_samples :]
                self.checked_samples = len(self.g.store.samples)
                if self.motor_deadline is not None:
                    unsafe = next((s for s in new_samples if motion_sample_unsafe(s, self.allow_zero_bus_voltage)), None)
                    if unsafe is not None:
                        self.hb = False
                        self.motor_deadline = None
                        self.g.command(6, now)
                        raise RuntimeError(
                            f"Motion aborted: sensor/supply error or INA226 R100 current/range limit: {unsafe}"
                        )
                if self.boot is None:
                    self.boot = self.g.boot
                elif self.g.boot != self.boot:
                    self.hb = False
                    raise RuntimeError("Device reset during test; test aborted")
                while self.g.results:
                    payload = self.g.results.popleft()
                    boot, request, state, duty, faults, token, device_ms = struct.unpack_from(
                        "<IIIiIII", payload, 4
                    )
                    self.state = state
                    reply = dict(
                        op=payload[2],
                        result=payload[3],
                        state=state,
                        duty=duty,
                        faults=faults,
                        token=token,
                        device_ms=device_ms,
                    )
                    if payload[2] == 8 and payload[3] == 0:
                        self.last_hb_device = device_ms
                    else:
                        self.replies[request] = reply
                if self.hb and self.state in (1, 2) and now - self.last_hb >= 100:
                    if self.g.command(8, now) is not None:
                        self.last_hb = now
                self.g.service(now, self.write)
            if self.frames:
                try:
                    n = self.port.write(self.frames[0][self.offset :])
                except self.serial_module.SerialTimeoutException:
                    n = 0
                self.offset += n
                if self.offset == len(self.frames[0]):
                    self.frames.popleft()
                    self.offset = 0
            time.sleep(0.001)

    def command(self, op, arg=0, expected_state=None, expected_result=0, expected_faults=None):
        request = self.g.command(op, ms(), arg)
        if request is None:
            raise RuntimeError(f"Command {op} could not be queued")
        deadline = ms() + 2000
        while request not in self.replies:
            if ms() >= deadline:
                raise TimeoutError(f"Command {op} ACK timeout")
            self.pump(0.005)
        reply = self.replies.pop(request)
        if (
            reply["result"] != expected_result
            or expected_state is not None
            and reply["state"] != expected_state
            or expected_faults is not None
            and reply["faults"] != expected_faults
        ):
            raise RuntimeError(f"Unexpected command response: {reply}")
        return reply

    def wait_stationary(self):
        deadline = ms() + 4000
        while ms() < deadline:
            now = self.command(1)["device_ms"]
            self.pump(0.2)
            rows = [
                s
                for s in self.g.store.samples
                if s["sensor"] == 5
                and s["status"] == 0
                and now - 500 <= s["timestamp_us"] // 1000 <= now
            ]
            if len(rows) >= 4 and rows[-1]["timestamp_us"] - rows[0]["timestamp_us"] >= 250000:
                spread = max(position(s) for s in rows) - min(position(s) for s in rows)
                if spread <= 4 and max(abs(s["values"][0]) for s in rows) <= 1000:
                    self.record(
                        "Encoder stationary after stop",
                        "PASS",
                        dict(count_spread=spread, samples=len(rows)),
                    )
                    return
        raise RuntimeError(
            "Encoder did not confirm stationary motor within 4 seconds; further motion skipped"
        )

    def full_motion(self, duty, ending, ramp=False, fine_from=None, hold_seconds=1.2):
        """One bounded motion phase; no automatic reversal while running."""
        self.command(7, expected_state=0, expected_faults=0)
        self.hb = True
        self.command(2, expected_state=1)
        self.pump(0.2)  # explicit off interval before any direction change
        steps = ramp_steps(duty, fine_from) if ramp else [duty]
        self.motor_deadline = (
            ms() + 2000 + int(max(0, hold_seconds - 1.2) * 1000) + (len(steps) * 300 if ramp else 0)
        )
        started = None
        for index, step in enumerate(steps):
            applied = self.command(3, step * 100, expected_state=2, expected_faults=0)
            if applied["duty"] != step * 100:
                raise RuntimeError("Requested DUTY mismatch")
            if started is None:
                started = applied
            if fine_from is not None and abs(step) >= fine_from:
                print(f"PWM: {step}%", flush=True)
            if index != len(steps) - 1:
                self.pump(0.2)
        target_ms = applied["device_ms"]
        if ramp:
            self.record(
                f"Ramp to {duty:+d}%", "PASS", dict(steps_percent=steps, target_device_ms=target_ms)
            )
        if ending == "heartbeat":
            self.pump(0.6)
        else:
            hold_start = ms()
            hold_end = hold_start + int(hold_seconds * 1000)
            while ms() < hold_end:
                self.pump(min(5, (hold_end - ms()) / 1000))
                self.command(1, expected_state=2, expected_faults=0)
                if hold_seconds > 5:
                    print(
                        f"HOLD {duty}%: {min(hold_seconds, (ms()-hold_start)/1000):.1f}/{hold_seconds:g}s",
                        flush=True,
                    )
        if ending == "heartbeat":
            self.hb = False
            self.pump(0.15)
            last_hb = self.last_hb_device
            timeout_end = ms() + 1000
            while True:
                stopped = self.command(1)
                if stopped["state"] == 3:
                    break
                if ms() > timeout_end:
                    raise RuntimeError("Moving motor heartbeat stop was not confirmed")
                self.pump(0.025)
            elapsed = None if last_hb is None else (stopped["device_ms"] - last_hb) & 0xFFFFFFFF
            if (
                stopped["faults"] != 2
                or stopped["duty"] != 0
                or elapsed is None
                or not 500 <= elapsed <= 750
            ):
                raise RuntimeError(
                    f"Unexpected moving heartbeat fault: {stopped}, elapsed={elapsed}"
                )
            self.record(
                "Heartbeat loss while RUNNING", "PASS", dict(observed_ms=elapsed, reply=stopped)
            )
        else:
            op = 6 if ending == "estop" else 4
            stopped = self.command(
                op, expected_state=3 if op == 6 else 0, expected_faults=1 if op == 6 else 0
            )
            if stopped["duty"] != 0:
                raise RuntimeError("Stop duty did not become zero")
            self.record(("ESTOP" if op == 6 else "STOP") + " while RUNNING", "PASS", stopped)
        self.motor_deadline = None
        self.pump(0.3)
        rows = [
            s
            for s in self.g.store.samples
            if s["sensor"] == 5
            and s["status"] == 0
            and started["device_ms"] <= s["timestamp_us"] // 1000 <= stopped["device_ms"]
        ]
        delta = position(rows[-1]) - position(rows[0]) if len(rows) >= 2 else 0
        peak = max((abs(s["values"][0]) / 1000 for s in rows), default=0)
        seen = len(rows) >= 4 and abs(delta) >= 4 and peak > 0
        self.record(
            f"Motion {duty:+d}% ending={ending}",
            "PASS" if seen else "UNVERIFIED",
            dict(signed_count_delta=delta, max_rpm=peak, samples=len(rows)),
        )
        load = [
            s
            for s in self.g.store.samples
            if s["sensor"] == 2
            and s["status"] == 0
            and target_ms + 100 <= s["timestamp_us"] // 1000 <= stopped["device_ms"]
        ]
        current = [s["values"][0] / 1000 for s in load]
        voltage = [s["values"][1] / 1000 for s in load]
        self.record(
            f"Electrical measurements at {duty:+d}%",
            "OBSERVED" if load else "UNVERIFIED",
            dict(
                samples=len(load),
                current_min_mA=min(current, default=None),
                current_median_mA=statistics.median(current) if current else None,
                current_max_mA=max(current, default=None),
                voltage_min_V=min(voltage, default=None),
                voltage_max_V=max(voltage, default=None),
                note="Sampled values; brief inrush peaks may be missed",
            ),
        )
        held_rpm = [
            abs(s["values"][0]) / 1000 for s in rows if s["timestamp_us"] // 1000 >= target_ms + 100
        ]
        observed_hold = ((stopped["device_ms"] - target_ms) & 0xFFFFFFFF) / 1000
        hold_ok = ending == "heartbeat" or hold_seconds <= observed_hold <= hold_seconds + 1
        self.record(
            f"Target hold at {duty:+d}%",
            "PASS" if hold_ok else "FAIL",
            dict(
                requested_seconds=0.6 if ending == "heartbeat" else hold_seconds,
                observed_device_seconds=observed_hold,
                encoder_samples=len(held_rpm),
                median_rpm=statistics.median(held_rpm) if held_rpm else None,
            ),
        )
        if not hold_ok:
            raise RuntimeError("Target hold duration outside expected interval")
        if not seen:
            raise RuntimeError("Motion not confirmed; further automatic motion skipped")
        self.wait_stationary()
        self.hb = False
        self.command(3, duty * 100, expected_result=4)
        if ending != "stop":
            self.command(2, expected_state=3, expected_result=3)
        self.command(7, expected_state=0, expected_faults=0)
        self.command(3, duty * 100, expected_state=0, expected_result=4)
        self.record("No motion without a new ARM after " + ending, "PASS", {})
        return delta

    def ramp_80s(self):
        self.timed_ramp(50, 30)

    def timed_ramp(self, ramp_seconds=30, hold_seconds=10):
        """Attended ramp in 2-point steps, then hold and STOP; no preliminary pulse."""
        if (ramp_seconds, hold_seconds) not in ((30, 10), (50, 30)):
            raise ValueError("Supported ramp/hold profiles: 30/10 or 50/30 seconds")
        interval_ms = ramp_seconds * 1000 // 50
        total_seconds = ramp_seconds + hold_seconds
        deadline = ms() + 10000
        while self.g is None:
            if ms() >= deadline:
                raise TimeoutError("No discovery")
            self.pump(0.02)
        self.command(4)
        self.command(10)
        initial = self.command(1)
        if initial["duty"] != 0 or initial["token"] != 0:
            raise RuntimeError(f"Initial STOP not confirmed: {initial}")
        # Recover only a disconnected controller's link watchdog latch.
        # ESTOP, driver/task faults and combinations must remain latched.
        if initial["state"] == 3 and initial["faults"] == 2:
            print("Recovering previous heartbeat timeout while PWM=0 and control revoked", flush=True)
            cleared = self.command(7, expected_state=0, expected_faults=0)
            if cleared["duty"] != 0 or cleared["token"] != 0:
                raise RuntimeError(f"CLEAR did not leave motor disarmed: {cleared}")
            self.record("Previous heartbeat fault cleared while stopped", "PASS", cleared)
        self.command(1, expected_state=0, expected_faults=0)
        self.command(9)
        start_device = self.command(1)["device_ms"]
        start_host = ms()
        self.pump(3)
        fresh = [s for s in self.g.store.samples
                 if s["host_ms"] >= start_host
                 and s["timestamp_us"] // 1000 >= start_device]
        for sensor, name in NAMES.items():
            verdict, detail = sensor_verdict(sensor, fresh)
            self.record(name + " ramp prerequisite", verdict, detail)
            if verdict != "PASS":
                raise RuntimeError("Fresh valid data required from all five sensors")
        if any(motion_sample_unsafe(s, self.allow_zero_bus_voltage) for s in fresh):
            raise RuntimeError("Unsafe sensor/current/supply sample; motion skipped (check INA226/VBS)")

        def check_live():
            now_device = self.command(1, expected_faults=0)["device_ms"]
            for sensor in NAMES:
                latest = next((s for s in reversed(self.g.store.samples)
                               if s["sensor"] == sensor), None)
                # Device time rejects replayed packets, even if received just now.
                age = (now_device - latest["timestamp_us"] // 1000) & 0xFFFFFFFF if latest else None
                if age is None or age > (3000 if sensor == 4 else 1500):
                    raise RuntimeError(f"Stale/missing {NAMES[sensor]} data; aborting motion")
                if motion_sample_unsafe(latest, self.allow_zero_bus_voltage):
                    raise RuntimeError(f"Unsafe {NAMES[sensor]} sample")

        check_live()
        self.hb = True
        self.motor_deadline = ms() + (total_seconds + 3) * 1000
        self.command(2, expected_state=1, expected_faults=0)
        zero = self.command(3, 0, expected_faults=0)
        if zero["duty"] != 0:
            raise RuntimeError("Initial PWM was not zero")
        origin = ms()
        steps = []
        print(f"PWM t=0s: 0%; +2 percentage points each {interval_ms}ms", flush=True)
        for step in range(1, 51):
            due = origin + step * interval_ms
            while ms() < due:
                self.pump(min(0.05, (due - ms()) / 1000))
            if ms() - due > 250:
                raise TimeoutError("Ramp schedule delayed >250ms; refusing to skip/rush PWM steps")
            duty = step * 2
            applied = self.command(3, duty * 100, expected_state=2, expected_faults=0)
            if applied["duty"] != duty * 100 or ms() - due > 250:
                raise RuntimeError("PWM mismatch or delayed ACK; ramp aborted")
            steps.append(dict(percent=duty, host_elapsed_ms=ms()-origin,
                              device_ms=applied["device_ms"]))
            check_live()
            if ms() - due > 500:
                raise TimeoutError("Status check delayed ramp; aborting")
            if duty >= 30:
                rows = [s for s in self.g.store.samples if s["sensor"] == 5
                        and s["status"] == 0
                        and 0 <= applied["device_ms"] - s["timestamp_us"] // 1000 <= 1500]
                if len(rows) < 2 or max(position(s) for s in rows) - min(position(s) for s in rows) < 4:
                    raise RuntimeError("No encoder motion at >=30% PWM; inspect motor/encoder")
            print(f"PWM t={step * interval_ms / 1000:g}s: {duty}%", flush=True)
        target = applied
        # Count the hold from the 100% ACK.
        hold_start = ms()
        for second in range(1, hold_seconds + 1):
            due = hold_start + second * 1000
            while ms() < due:
                self.pump(min(0.05, (due - ms()) / 1000))
            if second != hold_seconds:
                check_live()
            if second % 5 == 0:
                print(f"HOLD 100%: {second}/{hold_seconds}s", flush=True)
        stopped = self.command(4, expected_state=0, expected_faults=0)
        self.motor_deadline = None
        self.hb = False
        if stopped["duty"] != 0:
            raise RuntimeError("Final STOP duty is nonzero")
        hold_ms = (stopped["device_ms"] - target["device_ms"]) & 0xFFFFFFFF
        total_ms = (stopped["device_ms"] - zero["device_ms"]) & 0xFFFFFFFF
        if not hold_seconds * 1000 <= hold_ms <= hold_seconds * 1000 + 1000 or not total_seconds * 1000 <= total_ms <= total_seconds * 1000 + 1500:
            raise RuntimeError(f"Timing outside tolerance: hold={hold_ms}ms total={total_ms}ms")
        self.record(f"{total_seconds}s ramp + hold + STOP", "PASS",
                    dict(steps=steps, hold_device_ms=hold_ms, total_device_ms=total_ms,
                         note=f"{ramp_seconds}s ramp + {hold_seconds}s hold; UART ACK latency is measured"))
        self.wait_stationary()

    def endurance(self, seconds=30):
        self.hb = False
        self.command(4, expected_state=0)
        self.pump(0.5)
        start = self.command(1)["device_ms"]
        ep = self.g.endpoint
        before = dict(
            invalid_payloads=self.g.invalid,
            invalid_frames=ep.invalid_frames,
            retransmits=ep.retransmits,
            duplicates=ep.duplicates,
        )
        print(f"STREAM TEST: {seconds}s, motor disarmed", flush=True)
        remaining = seconds
        while remaining > 0:
            duration = min(5, remaining)
            self.pump(duration)
            self.command(1, expected_state=0, expected_faults=0)
            remaining -= duration
            print(f"STREAM TEST: {seconds-remaining}/{seconds}s", flush=True)
        end = self.command(1)["device_ms"]
        rates = {1: 100, 2: 10, 3: 5, 4: 1, 5: 20}
        for sensor, nominal in rates.items():
            rows = [
                s
                for s in self.g.store.samples
                if s["sensor"] == sensor and start <= s["timestamp_us"] // 1000 <= end
            ]
            verdict, detail = sensor_verdict(sensor, rows)
            hz = len(rows) * 1000 / max(end - start, 1)
            detail.update(observed_hz=round(hz, 3), nominal_hz=nominal)
            if not 0.75 * nominal <= hz <= 1.25 * nominal:
                verdict = "FAIL"
                detail["reason"] = "Observed rate outside 75%-125% of nominal"
            detail["sequence_skips"] = sum(
                max(0, b["sequence"] - a["sequence"] - 1) for a, b in zip(rows, rows[1:])
            )
            self.record(NAMES[sensor] + " endurance", verdict, detail)
        after = dict(
            invalid_payloads=self.g.invalid,
            invalid_frames=ep.invalid_frames,
            retransmits=ep.retransmits,
            duplicates=ep.duplicates,
        )
        change = {k: after[k] - before[k] for k in before}
        self.record(
            "UART stream integrity",
            "PASS" if change["invalid_payloads"] == 0 and change["invalid_frames"] == 0 else "FAIL",
            change,
        )
        check = self.g.store.db.execute("PRAGMA quick_check").fetchone()[0]
        self.record("SQLite integrity", "PASS" if check == "ok" else "FAIL", check)
        stop_at = self.command(10)["device_ms"]
        self.pump(1)
        after_stop = [s for s in self.g.store.samples if s["timestamp_us"] // 1000 > stop_at + 200]
        self.record(
            "STOP_ACQ stops new samples",
            "PASS" if not after_stop else "FAIL",
            dict(new_samples_after_grace=len(after_stop)),
        )

    def run(
        self,
        motor_test,
        motor_duty=10,
        full=False,
        duty_sweep=None,
        ramp_sweep=False,
        fine_from=None,
        sweep_hold=1.2,
    ):
        deadline = ms() + 6000
        while self.g is None:
            if ms() >= deadline:
                raise TimeoutError("No discovery: check running firmware, UART wiring and port")
            self.pump(0.02)
        initial = self.command(1)
        self.record("UART status", "PASS", initial)
        self.command(4, expected_faults=None)  # explicit initial stop, preserves any fault
        self.command(10)
        self.command(7, expected_state=0, expected_faults=0)
        self.command(3, 1000, expected_state=0, expected_result=4)
        self.record("DUTY without ARM rejected", "PASS", {})
        self.command(9)
        start_device = self.command(1)["device_ms"]
        start_host = ms()
        self.pump(8)
        # Filter old replayed records after reconnect using device timestamps.
        fresh = [
            s
            for s in self.g.store.samples
            if s["timestamp_us"] // 1000 >= start_device and s["host_ms"] >= start_host
        ]
        for sensor, name in NAMES.items():
            verdict, detail = sensor_verdict(sensor, fresh)
            self.record(name + " data", verdict, detail)
        if motor_test:
            supply_mv = motor_supply_mv(fresh)
            present = supply_mv is not None and supply_mv >= 1000
            self.record(
                "Motor supply present",
                "PASS" if present else "FAIL",
                dict(
                    median_bus_mV=supply_mv,
                    nominal_bus_mV=12000,
                    note="Below 1V means absent/incorrectly measured supply; not a full supply regulation test",
                ),
            )
            if not present:
                raise RuntimeError("Motor supply not confirmed by INA226; all motion skipped")
        self.hb = True
        self.command(2, expected_state=1)
        self.pump(0.8)
        self.command(1, expected_state=1, expected_faults=0)
        self.record("ARM + heartbeat maintained", "PASS", {})
        self.hb = False
        # Drain already queued heartbeats, then measure from last acknowledged HB.
        self.pump(0.15)
        last_hb = self.last_hb_device
        timeout_end = ms() + 1500
        while True:
            r = self.command(1)
            if r["state"] == 3:
                break
            if ms() > timeout_end:
                raise TimeoutError("Heartbeat did not fault")
            self.pump(0.025)
        elapsed = None if last_hb is None else (r["device_ms"] - last_hb) & 0xFFFFFFFF
        ok = r["faults"] == 2 and r["duty"] == 0 and elapsed is not None and 500 <= elapsed <= 750
        self.record(
            "Heartbeat timeout",
            "PASS" if ok else "FAIL",
            dict(reply=r, observed_ms=elapsed, expected_ms=500, polling_tolerance_ms=250),
        )
        if not ok:
            raise RuntimeError("Heartbeat protection check failed; motion test skipped")
        self.command(7, expected_state=0, expected_faults=0)
        self.hb = True
        self.command(2, expected_state=1)
        if motor_test:
            if any(r["verdict"] == "FAIL" for r in self.results):
                raise RuntimeError("Sensor validation failed; nonzero PWM test skipped")
            self.motor_deadline = ms() + 2000
            motion_start = self.command(3, motor_duty * 100, expected_state=2, expected_faults=0)
            self.pump(1.2)
            stopped = self.command(4, expected_state=0, expected_faults=0)
            self.motor_deadline = None
            if motion_start["duty"] != motor_duty * 100 or stopped["duty"] != 0:
                raise RuntimeError("DUTY/STOP value mismatch")
            self.pump(0.3)
            moving = [
                s
                for s in self.g.store.samples
                if s["sensor"] == 5
                and s["status"] == 0
                and motion_start["device_ms"] <= s["timestamp_us"] // 1000 <= stopped["device_ms"]
            ]
            delta = max((position(s) for s in moving), default=0) - min(
                (position(s) for s in moving), default=0
            )
            rpm = max((abs(s["values"][0]) / 1000 for s in moving), default=0)
            observed = len(moving) >= 2 and delta >= 4 and rpm > 0
            self.record("Motor commands + STOP", "PASS", dict(start=motion_start, stop=stopped))
            self.record(
                "Motor / encoder physical motion",
                "PASS" if observed else "UNVERIFIED",
                dict(
                    count_delta=delta,
                    max_rpm=rpm,
                    samples=len(moving),
                    duty_percent=motor_duty,
                    reason=(
                        "Motion observed; RPM scale uncalibrated"
                        if observed
                        else "No confirmed motion; motor, wiring, start torque and encoder require inspection"
                    ),
                ),
            )
            current = [
                s["values"][0]
                for s in self.g.store.samples
                if s["sensor"] == 2
                and s["status"] == 0
                and motion_start["device_ms"] <= s["timestamp_us"] // 1000 <= stopped["device_ms"]
            ]
            self.record(
                "INA226 during PWM",
                "OBSERVED" if current else "UNVERIFIED",
                dict(
                    samples=len(current),
                    min_uA=min(current, default=None),
                    max_uA=max(current, default=None),
                    reason="Current path and shunt accuracy need physical verification",
                ),
            )
            if not observed:
                raise RuntimeError(
                    f"Initial {motor_duty}% motion not confirmed; higher PWM stages skipped"
                )
        else:
            self.command(4, expected_state=0)
            self.record(
                "Motor / encoder physical motion",
                "SKIP",
                "Use --motor-test for a short 10% PWM test",
            )
        self.command(6, expected_state=3, expected_faults=1)
        self.command(2, expected_state=3, expected_result=3)
        self.record("ESTOP locks ARM", "PASS", {})
        self.command(7, expected_state=0, expected_faults=0)
        self.record("CLEAR leaves motor disarmed", "PASS", {})
        if duty_sweep:
            if not motor_test or any(r["verdict"] == "FAIL" for r in self.results):
                raise RuntimeError("Sweep requires --motor-test and passed prerequisite checks")
            self.wait_stationary()
            for duty in duty_sweep:
                print(
                    f"DUTY SWEEP: {duty}%, ramp={ramp_sweep}, target hold {sweep_hold:g}s, then STOP",
                    flush=True,
                )
                self.full_motion(
                    duty, "stop", ramp=ramp_sweep, fine_from=fine_from, hold_seconds=sweep_hold
                )
        if full:
            if motor_test:
                self.wait_stationary()
                positive = self.full_motion(motor_duty, "stop")
                negative = self.full_motion(-motor_duty, "stop")
                opposite = positive * negative < 0
                self.record(
                    "Encoder direction reverses with DUTY sign",
                    "PASS" if opposite else "FAIL",
                    dict(positive_delta=positive, negative_delta=negative),
                )
                if not opposite:
                    raise RuntimeError("Encoder direction mismatch; remaining motion skipped")
                self.full_motion(motor_duty, "estop")
                self.full_motion(motor_duty, "heartbeat")
            self.endurance()
        ep = self.g.endpoint
        self.record(
            "UART diagnostics",
            "OBSERVED",
            dict(
                invalid_payloads=self.g.invalid,
                invalid_frames=ep.invalid_frames,
                retransmits=ep.retransmits,
                duplicates=ep.duplicates,
                last_health=self.g.store.health,
            ),
        )
        self.record(
            "Sensor calibration / PWM waveform / loaded current accuracy",
            "UNVERIFIED",
            "Requires physical reference measurements; command ACK alone does not prove electrical output",
        )

    def close(self):
        self.hb = False
        self.motor_deadline = None
        if self.g:
            try:
                stopped = self.command(4)
                if stopped["state"] not in (0, 3) or stopped["duty"] != 0 or stopped["token"] != 0:
                    raise RuntimeError("Final STOP did not revoke motor control")
                self.command(10)
                self.record("Final STOP + STOP_ACQ", "PASS", stopped)
            except Exception as exc:
                self.record("Final stop confirmation", "FAIL", str(exc))
                try:
                    self.g.command(6, ms())
                    self.pump(0.3)
                except Exception:
                    pass
            self.g.store.db.close()
        self.port.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    ramp_group = parser.add_mutually_exclusive_group()
    ramp_group.add_argument("--ramp-40s", action="store_true",
                            help="Standalone motion: 0 to 100%% in 30s, hold 10s, STOP")
    ramp_group.add_argument(
        "--ramp-80s", action="store_true",
        help="Standalone motion: 0%%, +2 points/s to 100%% at 50s, hold 30s, STOP",
    )
    parser.add_argument(
        "--motor-test", action="store_true", help="Apply selected PWM for about 1.2 s, then STOP"
    )
    parser.add_argument(
        "--motor-duty",
        type=int,
        choices=range(1, 31),
        default=10,
        metavar="1..30",
        help="PWM percent for --motor-test, default 10",
    )
    parser.add_argument(
        "--duty-sweep",
        nargs="+",
        type=int,
        choices=range(1, 101),
        metavar="1..100",
        help="Extra forward PWM stages, e.g. 70 80 90 100; requires --motor-test",
    )
    parser.add_argument(
        "--ramp-sweep",
        action="store_true",
        help="Start each sweep at 20%%, add 5 percentage points every 200ms, then hold target 1.2s",
    )
    parser.add_argument(
        "--high-speed-30s",
        action="store_true",
        help="Motor test: soft start to 70%%, 70/71/.../100%% every 200ms, hold 100%% for 30s, STOP",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="30s streaming; with --motor-test also both directions and moving ESTOP/heartbeat tests",
    )
    parser.add_argument(
        "--seed-db",
        type=Path,
        help="Existing console DB, copied read-only to preserve contiguous ACK history",
    )
    parser.add_argument(
        "--allow-zero-bus-voltage", action="store_true",
        help="Timed ramps only: allow exactly 0mV from disconnected VBS after external supply verification",
    )
    args = parser.parse_args()
    timed_profile = args.ramp_40s or args.ramp_80s
    if args.allow_zero_bus_voltage and not timed_profile:
        parser.error("--allow-zero-bus-voltage requires --ramp-40s or --ramp-80s")
    if timed_profile and (args.motor_test or args.full or args.duty_sweep or args.ramp_sweep or args.high_speed_30s):
        parser.error("Timed ramp is standalone; omit other motion options")
    if args.high_speed_30s:
        if args.full or args.duty_sweep:
            parser.error("--high-speed-30s is a standalone profile; omit --full/--duty-sweep")
        args.motor_test = True
        args.motor_duty = 20
        args.duty_sweep = [100]
        args.ramp_sweep = True
    if args.duty_sweep and not args.motor_test:
        parser.error("--duty-sweep requires --motor-test")
    if args.ramp_sweep and not args.duty_sweep:
        parser.error("--ramp-sweep requires --duty-sweep")
    if args.duty_sweep and args.duty_sweep != sorted(set(args.duty_sweep)):
        parser.error("--duty-sweep stages must be unique and increasing")
    out = (
        Path(__file__).resolve().parents[1] / "Validation" / time.strftime("hardware-%Y%m%d-%H%M%S")
    )
    out.mkdir(parents=True, exist_ok=False)
    seed = args.seed_db
    if seed is None:
        seed = next(
            (
                p
                for p in [
                    Path.home() / "Masaüstü/motor-bench.sqlite",
                    Path.home() / "Desktop/motor-bench.sqlite",
                    Path.cwd() / "motor-bench.sqlite",
                ]
                if p.is_file()
            ),
            None,
        )
    bench = None
    report = dict(
        port=args.port,
        motor_test=args.motor_test or timed_profile,
        motor_duty=args.motor_duty,
        full=args.full,
        duty_sweep=args.duty_sweep,
        ramp_sweep=args.ramp_sweep,
        high_speed_30s=args.high_speed_30s,
        ramp_80s=args.ramp_80s,
        ramp_40s=args.ramp_40s,
        allow_zero_bus_voltage=args.allow_zero_bus_voltage,
        results=[],
    )
    try:
        print(
            "Close other UART consoles. "
            + (
                f"MOTOR TEST: {args.motor_duty}% PWM, short pulse, automatic STOP."
                if args.motor_test
                else f"MOTOR TEST: {30 if args.ramp_40s else 50}s ramp + {10 if args.ramp_40s else 30}s at 100%, automatic STOP. Stay with motor."
                if timed_profile
                else "No nonzero PWM will be applied."
            ),
            flush=True,
        )
        if args.high_speed_30s:
            print(
                "HIGH SPEED PROFILE: soft start, 70/71/.../100%, HOLD 100% for 30s, then automatic STOP.",
                flush=True,
            )
        bench = Bench(args.port, out, seed)
        bench.allow_zero_bus_voltage = args.allow_zero_bus_voltage
        if args.allow_zero_bus_voltage:
            bench.record("INA226 zero bus voltage override", "UNVERIFIED",
                         "External supply verified by operator; VBS=0 accepted. Voltage/power unverified; current, range, data freshness and stop checks remain active.")
        if args.duty_sweep:
            print(
                "Extra PWM stages: " + ", ".join(str(d) + "%" for d in args.duty_sweep), flush=True
            )
        if timed_profile:
            bench.timed_ramp(30, 10) if args.ramp_40s else bench.ramp_80s()
        else:
            bench.run(
                args.motor_test,
                args.motor_duty,
                args.full,
                args.duty_sweep,
                args.ramp_sweep,
                fine_from=70 if args.high_speed_30s else None,
                sweep_hold=30 if args.high_speed_30s else 1.2,
            )
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = str(exc) or "Interrupted"
        print("ABORT: " + report["error"], flush=True)
    finally:
        if bench:
            try:
                bench.close()
            except Exception as exc:
                report["error"] = "Cleanup failed: " + str(exc)
            report["results"] = bench.results
            report["boot"] = bench.boot
        report["overall"] = (
            "FAIL"
            if report.get("error") or any(r["verdict"] == "FAIL" for r in report["results"])
            else "COMPLETED_WITH_LIMITATIONS"
        )
        (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        print("REPORT: " + str(out / "report.json"), flush=True)
    return 1 if report["overall"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
