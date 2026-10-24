#!/usr/bin/env python3
"""Evidence-based board qualification. Firmware is never flashed by this tool.

software: run all existing host driver suites and strict ARM compilation.
auto: attended motor checks, reconnect, then a motor-OFF streaming soak.
manual: guided physical/reference checks attached to a particular auto run.
review: print remaining failures and unverified items. No unlimited-health claim.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import select
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time

import hardware_test as hw

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "App/Validation"
RATES = {1: 100, 2: 10, 3: 5, 4: 1, 5: 20}
REQUIRED_PHYSICAL = {
    "ADXL345": ["adxl-six-faces"],
    "INA226": ["ina-voltage", "ina-current-reference"],
    "NTC": ["ntc-response", "ntc-reference-room", "ntc-reference-warm"],
    "BME280": ["bme-reference"],
    "ENCODER": ["encoder-turns"],
    "BTS7960": ["pwm-reference"],
    "SYSTEM": ["power-cycle", "missing-sensor", "firmware-identity"],
}
EXCLUSIONS = [
    "No certification of safety or absence of every possible defect.",
    "No deliberate stall, short circuit, thermal overload, destructive test or motor load test.",
    "No proof of vibration frequency accuracy above the configured 100Hz sample rate.",
    "A passing human/reference check depends on correct setup and reference accuracy.",
    "Host source/ELF hashes do not independently prove the firmware flashed on the board.",
    "PC current checks are sampled supervision, not hardware current limiting.",
]


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


def fingerprint():
    files = sorted(
        set(
            p
            for base in [
                "App/Src",
                "App/Inc",
                "Core",
                "Components",
                "Middlewares/Third_Party/FreeRTOS/Source",
            ]
            for p in (ROOT / base).rglob("*")
            if p.suffix in (".c", ".h", ".s") and p.is_file()
        )
    )
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes())
    elf = ROOT / "Debug/STM32_Motor_Monitoring.elf"
    return dict(
        source_sha256=digest.hexdigest(),
        source_files=len(files),
        elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest() if elf.exists() else None,
        harness_sha256=hashlib.sha256(
            Path(__file__).read_bytes() + Path(hw.__file__).read_bytes()
        ).hexdigest(),
    )


def output_folder(label):
    folder = VALIDATION / ("hardware-" + label + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True)
    return folder


def default_seed():
    return next(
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


def analyze_window(samples, start_ms, end_ms, previous=None):
    """Strict, declared screening criteria; no manufacturer accuracy claim."""
    details = {}
    bad = False
    previous = previous if previous is not None else {}
    for sensor, nominal in RATES.items():
        rows = [
            s
            for s in samples
            if s["sensor"] == sensor and start_ms <= s["timestamp_us"] // 1000 < end_ms
        ]
        verdict, detail = hw.sensor_verdict(sensor, rows)
        hz = len(rows) * 1000 / max(1, end_ms - start_ms)
        sequences = ([previous[sensor]] if sensor in previous else []) + [
            s["sequence"] for s in rows
        ]
        skips = sum(max(0, b - a - 1) for a, b in zip(sequences, sequences[1:]))
        backwards = sum(b <= a for a, b in zip(sequences, sequences[1:]))
        backwards_time = sum(b["timestamp_us"] <= a["timestamp_us"] for a, b in zip(rows, rows[1:]))
        if rows:
            previous[sensor] = rows[-1]["sequence"]
        detail.update(
            hz=round(hz, 3),
            nominal_hz=nominal,
            sequence_skips=skips,
            nonincreasing_sequences=backwards,
            nonincreasing_timestamps=backwards_time,
        )
        if (
            not 0.75 * nominal <= hz <= 1.25 * nominal
            or skips
            or backwards
            or backwards_time
            or detail["gap_samples"]
        ):
            verdict = "FAIL"
        detail["verdict"] = verdict
        details[hw.NAMES[sensor]] = detail
        bad |= verdict == "FAIL"
    return ("FAIL" if bad else "PASS"), details


def trim(bench):
    """Only the recent observation window stays in RAM; every row stays in SQLite."""
    rows = bench.g.store.samples
    if rows:
        cutoff = max(s["timestamp_us"] for s in rows) - 5_000_000
        bench.g.store.samples = [s for s in rows if s["timestamp_us"] >= cutoff]
    bench.checked_samples = len(bench.g.store.samples)
    bench.replies.clear()


def recorded_window(db, device, boot, start_ms, end_ms):
    """Read one exact device/session interval, including late UART deliveries."""
    return [
        dict(sensor=s, flags=f, timestamp_us=t, sequence=n, status=status, values=[a, b, c])
        for s, f, t, n, status, a, b, c in db.execute(
            "SELECT sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2 "
            "FROM samples WHERE device=? AND boot=? AND timestamp_us>=? AND timestamp_us<? ORDER BY record",
            (device, boot, start_ms * 1000, end_ms * 1000),
        )
    ]


def reanalyze(folder):
    """Preserve original evidence; publish a separate replay of completed windows."""
    folder = Path(folder)
    report = json.loads((folder / "qualification.json").read_text())
    if not report.get("finished"):
        raise ValueError("Only a completed capture can be reanalyzed")
    previous = {}
    windows = []
    db = sqlite3.connect((folder / "samples.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    try:
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        for original in report["checks"]:
            if original["test"] != "soak-window":
                continue
            d = original["detail"]
            verdict, sensors = analyze_window(
                recorded_window(
                    db, report["device"], report["boot"], d["start_device_ms"], d["end_device_ms"]
                ),
                d["start_device_ms"],
                d["end_device_ms"],
                previous,
            )
            health = d.get("health")
            telemetry_ok = (
                not d["uart_delta"]["invalid_payloads"]
                and not d["uart_delta"]["invalid_frames"]
                and health is not None
                and (
                    (d.get("health_observed_device_ms", d["end_device_ms"]) - health[0])
                    & 0xFFFFFFFF
                )
                <= 3000
                and health[8] == 0
                and health[9] == 0
                and d["max_status_ack_ms"] <= 500
            )
            windows.append(
                dict(
                    window=d["window"],
                    original_verdict=original["verdict"],
                    verdict=verdict if telemetry_ok else "FAIL",
                    sensors=sensors,
                    telemetry_ok=telemetry_ok,
                )
            )
    finally:
        db.close()
    result = dict(
        kind="completed-soak-reanalysis",
        utc=utc(),
        device=report["device"],
        boot=report["boot"],
        original_report_sha256=hashlib.sha256(
            (folder / "qualification.json").read_bytes()
        ).hexdigest(),
        analyzer_sha256=fingerprint()["harness_sha256"],
        sqlite_integrity=integrity,
        verdict=(
            "PASS"
            if windows and integrity == "ok" and all(w["verdict"] == "PASS" for w in windows)
            else "FAIL"
        ),
        windows=windows,
        scope="Recorded motor-OFF soak only; original motor checks and physical/calibration requirements remain separate.",
    )
    save(folder / "soak-reanalysis.json", result)
    lines = [
        "# Uzun akis kayitlarinin yeniden degerlendirmesi",
        "",
        f'**{result["verdict"]}**',
        "",
        f'{len(windows)} pencere; orijinal FAIL: {sum(w["original_verdict"]=="FAIL" for w in windows)}; '
        f'yeniden inceleme FAIL: {sum(w["verdict"]=="FAIL" for w in windows)}.',
        "",
        "Orijinal rapor ve ham kayitlar degistirilmedi. Gec gelen UART ornekleri, cihaz/oturum ve zaman araligi ile SQLite kayitlarindan tekrar degerlendirildi.",
        "",
        "| Sensor | Ornek | Sira kaybi | Surucu hatali ornek | Sonuc |",
        "|---|---:|---:|---:|---|",
    ]
    for name in hw.NAMES.values():
        rows = [w["sensors"][name] for w in windows if name in w["sensors"]]
        if rows:
            lines.append(
                f'| {name} | {sum(x["samples"] for x in rows)} | {sum(x["sequence_skips"] for x in rows)} | {sum(x["samples"]-x["valid"] for x in rows)} | {"PASS" if all(x["verdict"]=="PASS" for x in rows) else "FAIL"} |'
            )
    lines += [
        "",
        result["scope"],
        "",
        "Bu sonuc sensor kalibrasyonunu, fiziksel referans kontrollerini veya ilk motor asamalarindaki UART tani olaylarini dogrulamaz.",
    ]
    (folder / "soak-reanalysis.md").write_text("\n".join(lines) + "\n")
    print("RECORDED SOAK:", result["verdict"], "REPORT:", folder / "soak-reanalysis.md", flush=True)
    return result


class QualificationBench(hw.Bench):
    def __init__(self, port, out, seed=None):
        self.events = Path(out) / "events.jsonl"
        self.latencies = deque(maxlen=1024)
        self.ack_count = 0
        self.ack_max_ms = 0
        super().__init__(port, out, seed)

    def record(self, name, verdict, detail):
        super().record(name, verdict, detail)
        with self.events.open("a") as stream:
            stream.write(json.dumps(dict(utc=utc(), **self.results[-1]), ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def command(self, *args, **kwargs):
        start = hw.ms()
        result = super().command(*args, **kwargs)
        elapsed = hw.ms() - start
        self.latencies.append(elapsed)
        self.ack_count += 1
        self.ack_max_ms = max(self.ack_max_ms, elapsed)
        return result

    def checkpoint(self, phase):
        save(
            self.out / "checkpoint.json",
            dict(
                utc=utc(),
                phase=phase,
                boot=self.boot,
                device=self.g.store.device_id if self.g else None,
                checks=len(self.results),
                failures=[r["test"] for r in self.results if r["verdict"] == "FAIL"],
                buffered_samples=len(self.g.store.samples) if self.g else 0,
                motor_state=self.state,
                finished=False,
            ),
        )

    def connect_readonly(self, expected_uid=None):
        deadline = hw.ms() + 10000
        while self.g is None:
            if hw.ms() > deadline:
                raise TimeoutError("Device discovery timeout")
            self.pump(0.05)
        if expected_uid and self.g.store.device_id != expected_uid:
            raise RuntimeError("Connected device UID differs from qualification run")
        self.command(1)
        self.command(4)
        self.hb = False
        self.command(9)
        self.pump(1)

    def soak(self, seconds):
        self.hb = False
        self.command(4, expected_state=0, expected_faults=0)
        self.command(9)
        self.pump(2)
        self.command(1, expected_state=0, expected_faults=0)
        trim(self)
        start = self.command(1)["device_ms"]
        completed = 0
        previous = {}
        ep = self.g.endpoint
        counters = (self.g.invalid, ep.invalid_frames, ep.retransmits, ep.duplicates)
        window_index = 0
        while completed < seconds:
            if shutil.disk_usage(self.out).free < 256 * 1024 * 1024:
                raise RuntimeError("Less than 256MiB free disk space; capture stopped")
            duration = min(30, seconds - completed)
            # 5s slices allow progress and bounded cancellation/command latency.
            end_host = hw.ms() + int(duration * 1000)
            while hw.ms() < end_host:
                self.pump(min(5, (end_host - hw.ms()) / 1000))
                self.command(1, expected_state=0, expected_faults=0)
            end = self.command(1)["device_ms"]
            if end <= start:
                raise RuntimeError("Device time stopped or wrapped; do not trust this interval")
            # STATUS may overtake buffered samples near the boundary. Keep the
            # boundary fixed, drain UART, then use committed rows for this interval.
            self.pump(1)
            health_clock = self.command(1, expected_state=0, expected_faults=0)["device_ms"]
            verdict, details = analyze_window(
                recorded_window(self.g.store.db, self.g.store.device_id, self.boot, start, end),
                start,
                end,
                previous,
            )
            now_counters = (self.g.invalid, ep.invalid_frames, ep.retransmits, ep.duplicates)
            changes = dict(
                zip(
                    ["invalid_payloads", "invalid_frames", "retransmits", "duplicates"],
                    [b - a for a, b in zip(counters, now_counters)],
                )
            )
            if changes["invalid_payloads"] or changes["invalid_frames"]:
                verdict = "FAIL"
            health = self.g.store.health
            if (
                health is None
                or (health_clock - health[0]) & 0xFFFFFFFF > 3000
                or health[8] != 0
                or health[9] != 0
            ):
                verdict = "FAIL"
            completed += duration
            window_index += 1
            detail = dict(
                window=window_index,
                elapsed_seconds=completed,
                start_device_ms=start,
                end_device_ms=end,
                sensors=details,
                uart_delta=changes,
                health=health,
                health_observed_device_ms=health_clock,
                max_status_ack_ms=self.ack_max_ms,
            )
            if self.ack_max_ms > 500:
                verdict = "FAIL"
            self.results.append(dict(test="soak-window", verdict=verdict, detail=detail))
            with self.events.open("a") as stream:
                stream.write(json.dumps(dict(utc=utc(), **self.results[-1])) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            print(
                f"SOAK {verdict}: {completed/60:.1f}/{seconds/60:.1f} min; "
                + " ".join(f'{name}={d["hz"]}Hz/{d["verdict"]}' for name, d in details.items()),
                flush=True,
            )
            start = end
            counters = now_counters
            trim(self)
            self.checkpoint("motor-off-soak")
        check = self.g.store.db.execute("PRAGMA quick_check").fetchone()[0]
        self.record("Soak SQLite integrity", "PASS" if check == "ok" else "FAIL", check)

    def reconnect(self):
        """Logical serial reconnect with the motor stopped; not a cable/power test."""
        self.command(4, expected_state=0, expected_faults=0)
        self.command(10)
        self.pump(0.5)
        port_name = self.port.port
        self.port.close()
        time.sleep(0.3)
        self.port = self.serial_module.Serial(
            port_name, 115200, timeout=0, write_timeout=0, exclusive=True
        )
        self.frames.clear()
        self.offset = 0
        self.g.endpoint.transport_reset()
        self.command(1, expected_state=0, expected_faults=0)
        self.command(9)
        self.pump(1)
        self.record(
            "Logical serial reconnect",
            "PASS",
            dict(boot_unchanged=self.boot, physical_unplug_tested=False),
        )

    def prompt(self, text):
        """Keep UART/SQLite draining while the operator reads or moves a probe."""
        print("\n" + text + "\n> ", end="", flush=True)
        last_trim = hw.ms()
        while True:
            self.pump(0.02)
            if hw.ms() - last_trim > 5000:
                trim(self)
                last_trim = hw.ms()
                if shutil.disk_usage(self.out).free < 256 * 1024 * 1024:
                    raise RuntimeError("Disk space low")
            if select.select([sys.stdin], [], [], 0)[0]:
                line = sys.stdin.readline()
                if not line:
                    raise EOFError("Operator input closed")
                if line.strip().lower() in ("q", "quit"):
                    raise KeyboardInterrupt
                return line.strip()

    def capture(self, sensor, seconds=3):
        start = self.command(1)["device_ms"]
        self.pump(seconds)
        end = self.command(1)["device_ms"]
        rows = [
            s
            for s in self.g.store.samples
            if s["sensor"] == sensor and start <= s["timestamp_us"] // 1000 < end
        ]
        if len(rows) < max(2, int(seconds * RATES[sensor] * 0.6)) or any(s["status"] for s in rows):
            raise RuntimeError(f"Not enough valid fresh {hw.NAMES[sensor]} samples")
        return rows


def software(out):
    original = fingerprint()
    jobs = {
        name: ["sh", f"Tests/{name}/run.sh"]
        for name in [
            "ADXL345",
            "BME280",
            "NTC",
            "INA226",
            "Motor_Encoder",
            "BTS7960",
            "UART_Link",
            "Application",
        ]
    }
    jobs["BME280-equivalence"] = ["sh", "Tests/BME280/run_equivalence.sh"]
    jobs["ARM-strict"] = ["sh", "Tests/Application/check_arm.sh"]

    def run(item):
        name, cmd = item
        started = time.monotonic()
        try:
            result = subprocess.run(
                cmd,
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=600,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
            )
            (out / (name + ".log")).write_text(result.stdout)
            return name, dict(
                verdict="PASS" if result.returncode == 0 else "FAIL",
                returncode=result.returncode,
                seconds=round(time.monotonic() - started, 2),
            )
        except Exception as exc:
            return name, dict(verdict="FAIL", error=str(exc))

    results = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, result in pool.map(run, jobs.items()):
            results[name] = result
            print(name, result, flush=True)
    final = fingerprint()
    report = dict(
        kind="software",
        utc=utc(),
        fingerprint=original,
        checks=results,
        overall=(
            "PASS"
            if all(v["verdict"] == "PASS" for v in results.values()) and original == final
            else "FAIL"
        ),
    )
    save(out / "software.json", report)
    return report


def auto(args):
    out = output_folder("qualification")
    report = dict(
        kind="qualification",
        utc=utc(),
        fingerprint=fingerprint(),
        device=None,
        finished=False,
        profile=dict(soak_minutes=args.soak_minutes, cycles=args.cycles),
        checks=[],
        physical={},
        limitations=EXCLUSIONS,
    )
    save(out / "qualification.json", report)
    bench = None
    try:
        print(
            "Motor phases first: stay with the secured motor. The long soak runs with MOTOR OFF.",
            flush=True,
        )
        bench = QualificationBench(args.port, out, args.seed_db or default_seed())
        bench.run(True, 20, full=True, duty_sweep=[70, 80, 90, 100], ramp_sweep=True)
        if any(r["verdict"] == "FAIL" for r in bench.results):
            raise RuntimeError("Prerequisite checks failed")
        bench.command(9)
        bench.pump(1)
        bench.full_motion(100, "stop", ramp=True, fine_from=70, hold_seconds=30)
        for cycle in range(args.cycles):
            for duty in (20, -20):
                bench.full_motion(duty, "stop")
            trim(bench)
            bench.checkpoint(f"motor-cycle-{cycle+1}")
        bench.reconnect()
        print("MOTOR PHASES FINISHED. Motor stopped; long streaming test begins.", flush=True)
        bench.checkpoint("motor-off-soak")
        bench.soak(args.soak_minutes * 60)
        report["finished"] = True
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = str(exc) or "Operator interrupted"
        print("STOPPED:", report["error"], flush=True)
    finally:
        if bench:
            try:
                bench.close()
            except Exception as exc:
                report["cleanup_error"] = str(exc)
            report["checks"] = bench.results
            report["device"] = bench.g.store.device_id if bench.g else None
            report["boot"] = bench.boot
            report["ack_stats"] = dict(
                count=bench.ack_count,
                max_ms=bench.ack_max_ms,
                last_1024_median_ms=statistics.median(bench.latencies) if bench.latencies else None,
            )
        report["ended_utc"] = utc()
        report["fingerprint_unchanged"] = report["fingerprint"] == fingerprint()
        report["automatic_verdict"] = (
            "PASS"
            if report["finished"]
            and not report.get("error")
            and not report.get("cleanup_error")
            and report["fingerprint_unchanged"]
            and not any(r["verdict"] == "FAIL" for r in report["checks"])
            else "FAIL"
        )
        save(out / "qualification.json", report)
        review(out)
    return 0 if report["automatic_verdict"] == "PASS" else 1


def numbers(bench, text, count):
    line = bench.prompt(text + " (atlamak icin bos Enter; cikis q)")
    if not line:
        return None
    try:
        values = [float(x.replace(",", ".")) for x in line.split()]
        if len(values) != count or not all(math.isfinite(x) for x in values):
            raise ValueError
        return values
    except ValueError:
        raise ValueError(f"Expected {count} finite numbers separated by spaces")


def evaluate_faces(faces):
    passed = True
    axes = {}
    for i, axis in enumerate("XYZ"):
        plus = faces["+" + axis]["mean_raw"][i]
        minus = faces["-" + axis]["mean_raw"][i]
        scale = (plus - minus) / 2
        offset = (plus + minus) / 2
        cross = max(
            abs(faces[sign + axis]["mean_raw"][j]) for sign in "+-" for j in range(3) if j != i
        )
        noise = max(max(faces[sign + axis]["noise_std_raw"]) for sign in "+-")
        ok = 192 <= scale <= 320 and abs(offset) <= 50 and cross <= 80 and noise <= 8
        axes[axis] = dict(
            gain_counts_per_g=scale,
            offset_counts=offset,
            cross_axis_counts=cross,
            max_noise_counts=noise,
            verdict="PASS" if ok else "FAIL",
        )
        passed &= ok
    return dict(
        verdict="PASS" if passed else "FAIL",
        faces=faces,
        axes=axes,
        criteria="Declared functional screen: gain192..320, offset<=50, cross<=80, std<=8 counts; not certified calibration",
    )


def six_faces(bench):
    faces = {}
    for face in ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]:
        bench.prompt(
            f"Motor gucu kapali kalsin. ADXL345 {face} ekseni yukari bakacak sekilde sabit duz zemine koy. Hazirsa Enter."
        )
        rows = bench.capture(1)
        means = [statistics.mean(s["values"][i] for s in rows) for i in range(3)]
        noise = [statistics.pstdev(s["values"][i] for s in rows) for i in range(3)]
        faces[face] = dict(mean_raw=means, noise_std_raw=noise, samples=len(rows))
        print(face, faces[face], flush=True)
        trim(bench)
    return evaluate_faces(faces)


EXTERNAL_CHECKS = [
    "ina-current-reference",
    "pwm-reference",
    "power-cycle",
    "missing-sensor",
    "firmware-identity",
]


def evaluate_external(check, data):
    """Validate transcribed independent observations, not arbitrary PASS labels."""
    rows = data.get("observations", [])

    def finite(*values):
        return all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in values
        )

    if check == "ina-current-reference":
        if not data.get("reference_instrument") or len(rows) < 2:
            return False
        references = []
        for row in rows:
            a, b = row.get("reference_mA"), row.get("ina_mA")
            if not finite(a, b) or abs(a) < 20 or abs(a - b) > max(2, abs(a) * 0.05):
                return False
            references.append(abs(a))
        return max(references) - min(references) >= 50
    if check == "pwm-reference":
        if not data.get("reference_instrument") or len(rows) < 2:
            return False
        targets = set()
        for row in rows:
            f, target, measured, high, low = (
                row.get("frequency_hz"),
                row.get("requested_duty_percent"),
                row.get("measured_duty_percent"),
                row.get("enable_high_V"),
                row.get("enable_low_after_stop_V"),
            )
            if not finite(f, target, measured, high, low):
                return False
            if (
                not 0 < target < 100
                or abs(f - 20000) > 200
                or abs(measured - target) > 2
                or not 2.4 <= high <= 3.6
                or not 0 <= low <= 0.4
            ):
                return False
            targets.add(target)
        return len(targets) >= 2 and max(targets) - min(targets) >= 20
    if check == "power-cycle":
        if len(rows) < 3:
            return False
        boots = set()
        for row in rows:
            boot = row.get("new_boot")
            if not isinstance(boot, int) or not 0 < boot < 2**32 or boot in boots:
                return False
            boots.add(boot)
            if (
                row.get("state") != 0
                or row.get("duty") != 0
                or row.get("token") != 0
                or row.get("faults") != 0
                or row.get("motor_moved") is not False
            ):
                return False
        return True
    if check == "missing-sensor":
        covered = set()
        for row in rows:
            sensor = row.get("sensor")
            status = row.get("missing_status")
            if sensor not in (1, 2, 3, 4) or not isinstance(status, int) or status >= 0:
                return False
            if (
                row.get("restored_status") != 0
                or row.get("motor_state") != 0
                or row.get("other_sensors_valid") is not True
            ):
                return False
            if sensor == 3:
                condition = row.get("condition")
                if (condition, status) not in (("open", -4), ("short", -5)):
                    return False
                covered.add(condition)
            else:
                covered.add(sensor)
        return {1, 2, 4, "open", "short"} <= covered
    if check == "firmware-identity":
        return (
            data.get("flash_sections_match") is True
            and data.get("comparison_method") == "GDB compare-sections: immutable flash sections"
        )
    return False


def external(args):
    parent = args.run.resolve()
    report = json.loads((parent / "qualification.json").read_text())
    data = json.loads(args.evidence.read_text())
    if data.get("device") != report.get("device") or data.get("check") != args.check:
        raise ValueError("Evidence device/check mismatch")
    if data.get("source_sha256") != report["fingerprint"]["source_sha256"]:
        raise ValueError("Evidence source fingerprint mismatch")
    files = data.get("evidence_files", [])
    if not files:
        raise ValueError("Independent trace/log files required; a PASS label is insufficient")
    traces = []
    evidence_dir = (
        parent
        / "evidence"
        / ("external-" + args.check + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    )
    evidence_dir.mkdir(parents=True)
    for index, filename in enumerate(files):
        path = (args.evidence.parent / filename).resolve()
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("Missing/empty evidence file")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        archived = evidence_dir / (f"{index:03d}" + path.suffix)
        shutil.copyfile(path, archived)
        traces.append(dict(file=str(archived), source_file=str(path), sha256=digest.hexdigest()))
    if (
        args.check == "firmware-identity"
        and data.get("elf_sha256") != report["fingerprint"]["elf_sha256"]
    ):
        raise ValueError("Compared ELF differs from qualification ELF")
    verdict = "PASS" if evaluate_external(args.check, data) else "FAIL"
    item = dict(
        utc=utc(),
        verdict=verdict,
        method="Operator supplied independent instrument/log evidence",
        data=data,
        traces=traces,
    )
    report.setdefault("physical", {}).setdefault(args.check, []).append(item)
    save(parent / "qualification.json", report)
    review(parent)
    return 0 if verdict == "PASS" else 1


def manual(args):
    parent = args.run.resolve()
    record = json.loads((parent / "qualification.json").read_text())
    if not record.get("device"):
        raise ValueError("Run has no known device UID")
    if fingerprint()["source_sha256"] != record["fingerprint"]["source_sha256"]:
        raise RuntimeError("Firmware source changed since this qualification; start a new run")
    out = output_folder("manual")
    bench = None
    evidence = dict(
        utc=utc(), check=args.check, verdict="NOT_RUN", device=record["device"], capture=str(out)
    )
    try:
        bench = QualificationBench(args.port, out, args.seed_db or default_seed())
        bench.connect_readonly(record["device"])
        evidence["boot"] = bench.boot
        if args.check == "adxl-six-faces":
            evidence.update(six_faces(bench))
        elif args.check == "encoder-turns":
            bench.prompt(
                "Motorun 12V gucunu kapat; STM32/encoder beslemesi acik kalsin. Cikis miline tur isareti koy. Elle rahat donmuyorsa ZORLAMA, q ile cik. Hazirsa Enter."
            )
            before = bench.capture(5, 1)
            start = hw.position(before[-1])
            bench.prompt(
                f"Isaretli CIKIS milini ayni yonde tam {args.turns} tur cevir. Son konum ayni isarette olsun. Motor sabitken Enter."
            )
            after = bench.capture(5, 1)
            delta = hw.position(after[-1]) - start
            cpt = abs(delta) / args.turns
            evidence.update(
                verdict="PASS" if abs(cpt - 3960) <= 39.6 else "FAIL",
                turns=args.turns,
                signed_delta=delta,
                observed_counts_per_turn=cpt,
                configured_counts_per_turn=3960,
                criteria="Within1% of3960; operator must count actual output-shaft turns",
            )
        elif args.check == "ntc-response":
            bench.prompt(
                "Motor beslemesi kapali. NTC metal probunu ortamda sabit tut; hazirsa Enter."
            )
            cold = bench.capture(3)
            bench.prompt(
                "Sadece NTC metal probunu parmaklarinla yaklasik20 saniye isit; kablolari cekme. Sonra Enter."
            )
            warm = bench.capture(3)
            t0 = statistics.median(s["values"][0] for s in cold) / 1000
            t1 = statistics.median(s["values"][0] for s in warm) / 1000
            r0 = statistics.median(s["values"][2] for s in cold)
            r1 = statistics.median(s["values"][2] for s in warm)
            evidence.update(
                verdict="PASS" if t1 - t0 >= 1 and r1 < r0 else "FAIL",
                ambient_C=t0,
                warm_C=t1,
                ambient_ohm=r0,
                warm_ohm=r1,
                criteria="Temperature rise>=1C and resistance decrease; insufficient warming can also fail",
            )
        elif args.check in (
            "ntc-reference-room",
            "ntc-reference-warm",
            "ina-voltage",
            "bme-reference",
        ):
            reference = bench.prompt(
                "Bagimsiz referans cihazin modelini ve bilinen dogrulugunu yaz. Ayni noktada/ortamda olcmeli; referans yoksa bos Enter."
            )
            if reference:
                if args.check.startswith("ntc-reference"):
                    values = numbers(
                        bench,
                        "NTC ve termometre ayni sicaklikta dengelendikten sonra referans sicakligi C olarak yaz. Warm icin oda sicakligindan farkli ikinci nokta kullan.",
                        1,
                    )
                    if values:
                        rows = bench.capture(3)
                        measured = statistics.median(s["values"][0] for s in rows) / 1000
                        evidence.update(
                            verdict="PASS" if abs(measured - values[0]) <= 2 else "FAIL",
                            reference_C=values[0],
                            measured_C=measured,
                            tolerance_C=2,
                            resistance_ohm=statistics.median(s["values"][2] for s in rows),
                        )
                elif args.check == "ina-voltage":
                    values = numbers(
                        bench,
                        "Multimetre DCV modunda INA226 VBUS ile ortak GND arasindaki voltaji V olarak yaz. Gerilim olcerken A/mA girisini kullanma.",
                        1,
                    )
                    if values:
                        if not 5 <= values[0] <= 36:
                            raise ValueError(
                                "Voltage reference needs an energized 5..36V supply; zero is not a gain check"
                            )
                        rows = bench.capture(2)
                        measured = statistics.median(s["values"][1] for s in rows) / 1000
                        tolerance = max(0.1, abs(values[0]) * 0.02)
                        evidence.update(
                            verdict="PASS" if abs(measured - values[0]) <= tolerance else "FAIL",
                            reference_V=values[0],
                            measured_V=measured,
                            tolerance_V=tolerance,
                        )
                else:
                    values = numbers(
                        bench,
                        "Bagimsiz referans sicaklik(C), GERCEK yerel basinc(hPa), nem(%RH) degerlerini yaz. Deniz seviyesine duzeltilmis hava tahmini basinci kullanma.",
                        3,
                    )
                    if values:
                        rows = bench.capture(4, 5)
                        measured = [
                            statistics.median(s["values"][i] for s in rows) / scale
                            for i, scale in enumerate([1000, 100, 1000])
                        ]
                        tol = [2, 3, 8]
                        evidence.update(
                            verdict=(
                                "PASS"
                                if all(abs(a - b) <= t for a, b, t in zip(measured, values, tol))
                                else "FAIL"
                            ),
                            reference=values,
                            measured=measured,
                            tolerance=tol,
                            units=["C", "hPa", "%RH"],
                        )
                evidence["reference_instrument"] = reference
                evidence["criteria_scope"] = (
                    "Engineering screening comparison; reference uncertainty is operator supplied"
                )
    except (Exception, KeyboardInterrupt) as exc:
        evidence.update(verdict="INCOMPLETE", error=str(exc) or "Operator interrupted")
    finally:
        if bench:
            try:
                bench.close()
            except Exception as exc:
                evidence.update(verdict="INCOMPLETE", cleanup_error=str(exc))
        save(out / "physical.json", evidence)
        # Keep failed attempts; a later pass must not erase earlier evidence.
        record = json.loads((parent / "qualification.json").read_text())
        record.setdefault("physical", {}).setdefault(args.check, []).append(evidence)
        save(parent / "qualification.json", record)
        review(parent)
    return 0 if evidence["verdict"] == "PASS" else 1


def review(folder):
    folder = Path(folder)
    report = json.loads((folder / "qualification.json").read_text())
    open_items = []
    physical = report.get("physical", {})
    for component, checks in REQUIRED_PHYSICAL.items():
        for check in checks:
            attempts = physical.get(check, [])
            if not attempts or attempts[-1].get("verdict") != "PASS":
                open_items.append(dict(component=component, check=check))
    room = physical.get("ntc-reference-room", [])
    warm = physical.get("ntc-reference-warm", [])
    if room and warm and room[-1].get("verdict") == warm[-1].get("verdict") == "PASS":
        if abs(room[-1]["reference_C"] - warm[-1]["reference_C"]) < 10:
            open_items.append(
                dict(component="NTC", check="reference-points-must-differ-by-at-least10C")
            )
    failures = sorted({r["test"] for r in report.get("checks", []) if r["verdict"] == "FAIL"})
    software_files = sorted(VALIDATION.glob("hardware-software-*/software.json"))
    matching = []
    for path in software_files:
        result = json.loads(path.read_text())
        if result["fingerprint"]["source_sha256"] == report["fingerprint"]["source_sha256"]:
            matching.append(result)
    software_ok = bool(matching and matching[-1]["overall"] == "PASS")
    if not software_ok:
        open_items.append(dict(component="SYSTEM", check="matching-software-tests"))
    manual_failures = [
        check
        for check, attempts in physical.items()
        if attempts and attempts[-1]["verdict"] == "FAIL"
    ]
    failed = report.get("automatic_verdict") == "FAIL" or failures or manual_failures
    verdict = (
        "OBSERVED_FAILURE"
        if failed
        else (
            "INCOMPLETE"
            if not report.get("finished")
            else (
                "AUTOMATIC_PASS_PHYSICAL_PENDING"
                if open_items
                else "VALIDATED_WITHIN_DECLARED_SCOPE"
            )
        )
    )
    components = {}
    windows = [r for r in report.get("checks", []) if r["test"] == "soak-window"]
    aliases = {"ENCODER": "Motor_Encoder"}
    for component in REQUIRED_PHYSICAL:
        if component == "SYSTEM":
            continue
        live = [
            r
            for r in report.get("checks", [])
            if r["test"] == component + " data"
            or component == "BTS7960"
            and r["test"]
            in (
                "Motor commands + STOP",
                "STOP while RUNNING",
                "ESTOP while RUNNING",
                "Heartbeat loss while RUNNING",
            )
        ]
        sustained = [r["detail"]["sensors"].get(component, {}) for r in windows]
        sw = (
            matching[-1]["checks"]
            .get(aliases.get(component, component), {})
            .get("verdict", "NOT_RUN")
            if matching
            else "NOT_RUN"
        )
        missing = [x["check"] for x in open_items if x["component"] == component]
        components[component] = dict(
            software=sw,
            live=(
                "FAIL"
                if any(r["verdict"] == "FAIL" for r in live)
                else "PASS" if live else "NOT_RUN"
            ),
            stream=(
                ("MOTOR_OFF_ONLY" if windows else "NOT_RUN")
                if component == "BTS7960"
                else (
                    "FAIL"
                    if any(d.get("verdict") == "FAIL" for d in sustained)
                    else (
                        "PASS"
                        if sustained and all(d.get("verdict") == "PASS" for d in sustained)
                        else "NOT_RUN"
                    )
                )
            ),
            bad_stream_windows=sum(d.get("verdict") == "FAIL" for d in sustained),
            physical_pending=missing,
        )
    summary = dict(
        verdict=verdict,
        device=report.get("device"),
        automatic=report.get("automatic_verdict", "NOT_FINISHED"),
        software="PASS" if software_ok else "NOT_VERIFIED",
        failures=failures,
        physical_failures=manual_failures,
        components=components,
        open_items=open_items,
        error=report.get("error"),
        limitations=EXCLUSIONS,
    )
    save(folder / "summary.json", summary)
    lines = [
        "# Kart dogrulama sonucu",
        "",
        f"**{verdict}**",
        "",
        f'Cihaz: {report.get("device")}',
        f'Otomatik: {summary["automatic"]}; yazilim: {summary["software"]}',
        "",
        "| Bilesen | Yazilim | Canli islev | Uzun akis | Eksik fiziksel kanit |",
        "|---|---|---|---|---|",
    ]
    for component, row in components.items():
        missing = [x["check"] for x in open_items if x["component"] == component]
        lines.append(
            f'| {component} | {row["software"]} | {row["live"]} | {row["stream"]} | {", ".join(missing) if missing else "Tanimli fiziksel kontroller tamam"} |'
        )
    lines += [
        "",
        "Sistem icin acik kanitlar: "
        + ", ".join(x["check"] for x in open_items if x["component"] == "SYSTEM"),
    ]
    lines += [
        "",
        "Gozlenen hatalar: "
        + (
            ", ".join(failures + manual_failures)
            or "Yok / tamamlanmamis bolumlere karar verilmedi."
        ),
        "",
    ]
    if report.get("error"):
        lines += ["Otomatik testin durma nedeni: " + report["error"], ""]
    if report.get("cleanup_error"):
        lines += ["Son durdurma teyidi sorunu: " + report["cleanup_error"], ""]
    lines += ["- " + x for x in EXCLUSIONS]
    (folder / "summary.md").write_text("\n".join(lines) + "\n")
    print("\nVERDICT:", verdict, "\nREPORT:", folder / "summary.md", flush=True)
    print("OPEN ITEMS:", ", ".join(x["check"] for x in open_items), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("software")
    run = sub.add_parser("auto")
    run.add_argument("port")
    run.add_argument("--soak-minutes", type=float, default=60)
    run.add_argument("--cycles", type=int, default=5)
    run.add_argument("--seed-db", type=Path)
    check = sub.add_parser("manual")
    check.add_argument("port")
    check.add_argument("--run", type=Path, required=True)
    check.add_argument(
        "--check",
        choices=[
            "adxl-six-faces",
            "encoder-turns",
            "ntc-response",
            "ntc-reference-room",
            "ntc-reference-warm",
            "ina-voltage",
            "bme-reference",
        ],
        required=True,
    )
    check.add_argument("--turns", type=int, default=10)
    check.add_argument("--seed-db", type=Path)
    inspect = sub.add_parser("review")
    inspect.add_argument("--run", type=Path, required=True)
    replay = sub.add_parser("reanalyze")
    replay.add_argument("--run", type=Path, required=True)
    attach = sub.add_parser("external")
    attach.add_argument("--run", type=Path, required=True)
    attach.add_argument("--check", choices=EXTERNAL_CHECKS, required=True)
    attach.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "software":
        out = output_folder("software")
        result = software(out)
        print("REPORT:", out / "software.json")
        return 0 if result["overall"] == "PASS" else 1
    if args.action == "auto":
        if not math.isfinite(args.soak_minutes) or not 0.5 <= args.soak_minutes <= 1000:
            parser.error("soak-minutes must be within0.5..1000")
        if not 1 <= args.cycles <= 20:
            parser.error("cycles must be within1..20")
        return auto(args)
    if args.action == "manual":
        if not 1 <= args.turns <= 100:
            parser.error("turns must be within1..100")
        return manual(args)
    if args.action == "external":
        return external(args)
    if args.action == "reanalyze":
        return 0 if reanalyze(args.run)["verdict"] == "PASS" else 1
    review(args.run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
