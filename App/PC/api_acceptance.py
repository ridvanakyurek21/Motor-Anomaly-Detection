#!/usr/bin/env python3
"""Attended API v1 acceptance on the board. Default: no ARM/no motor motion.
--motor-test adds the existing short +/-20% physical and stop/heartbeat tests.
Requires factory-default RAM settings; it never flashes firmware.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import api_v1
import hardware_test as hw


class ApiBench(hw.Bench):
    def final_stream(self, seconds):
        from qualification import analyze_window, recorded_window

        self.command(4, expected_state=0, expected_faults=0)
        self.command(9)
        self.pump(1)
        start = self.command(1)["device_ms"]
        deadline = hw.ms() + int(seconds * 1000)
        print(f"FINAL STREAM: {seconds}s; MOTOR OFF", flush=True)
        while hw.ms() < deadline:
            self.pump(min(5, (deadline - hw.ms()) / 1000))
            self.command(1, expected_state=0, expected_faults=0)
            print(f"FINAL STREAM: {max(0,(deadline-hw.ms())/1000):.0f}s remaining", flush=True)
        end = self.command(1)["device_ms"]
        self.pump(0.5)
        verdict, sensors = analyze_window(
            recorded_window(self.g.store.db, self.g.store.device_id, self.boot, start, end),
            start,
            end,
        )
        self.record(
            "Final motor-OFF stream", verdict, dict(seconds=(end - start) / 1000, sensors=sensors)
        )
        if verdict != "PASS":
            raise RuntimeError("Final sensor stream failed")
        stop_at = self.command(10)["device_ms"]
        self.pump(0.5)
        new = sum(s["timestamp_us"] // 1000 > stop_at + 200 for s in self.g.store.samples)
        self.record(
            "Final STOP_ACQ", "PASS" if not new else "FAIL", dict(new_samples_after_grace=new)
        )
        check = self.g.store.db.execute("PRAGMA quick_check").fetchone()[0]
        self.record("Final SQLite integrity", "PASS" if check == "ok" else "FAIL", check)

    def api(self, op, arg=0, expected=0):
        request = self.g.command(op, hw.ms(), arg)
        if request is None:
            raise RuntimeError("API command not queued")
        deadline = hw.ms() + 3000
        while hw.ms() < deadline:
            self.pump(0.005)
            while self.g.api_results:
                reply = self.g.api_results.popleft()
                self.state = reply["state"]
                if reply["id"] == request:
                    if expected is not None and reply["result"] != expected:
                        raise RuntimeError(f"Unexpected API response: {reply}")
                    return reply
        raise TimeoutError(f"API {op} timed out; verify the new ELF is flashed")

    def setting(self, key, value):
        # BUSY is expected while old measurements drain; each retry has a new ID.
        deadline = hw.ms() + 5000
        while True:
            reply = self.api(13, api_v1.setting_argument(key, value), expected=None)
            if reply["result"] == 0:
                return reply
            if reply["result"] != 8 or hw.ms() >= deadline:
                raise RuntimeError(f"Setting not applied: {reply}")
            self.pump(0.1)

    def stopped(self):
        self.command(4)
        self.command(10)
        self.pump(0.5)

    def defaults(self):
        deadline = hw.ms() + 5000
        while True:
            request = self.g.command(16, hw.ms())
            if request is None:
                raise RuntimeError("Defaults request not queued")
            while hw.ms() < deadline:
                self.pump(0.01)
                if self.g.api_results:
                    reply = self.g.api_results.popleft()
                    if reply["id"] != request:
                        continue
                    if reply["result"] == 0:
                        return reply
                    if reply["result"] != 8:
                        raise RuntimeError(f"Default reset denied: {reply}")
                    break
            if hw.ms() >= deadline:
                raise TimeoutError("Default reset did not become ready")


def run(args):
    final_profile = getattr(args, "final_3min", False)
    motor_test = args.motor_test or final_profile
    root = Path(__file__).resolve().parents[2]
    out = root / "App/Validation" / ("api-v1-hardware-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True)
    report = dict(
        kind="api-v1-hardware-acceptance",
        utc=datetime.now(timezone.utc).isoformat(),
        motor_test=motor_test,
        final_3min=final_profile,
        finished=False,
        checks=[],
    )
    bench = None
    reset_allowed = False
    started = None
    try:
        bench = ApiBench(args.port, out, None)
        started = hw.ms()
        if final_profile:
            print(
                "FINAL ~3 MIN: API + +/-20% + ramped 70/80/90/100% + 100% hold 10s + MOTOR-OFF stream. Stay with motor.",
                flush=True,
            )
        end = hw.ms() + 10000
        while bench.g is None:
            if hw.ms() >= end:
                raise TimeoutError("Discovery timed out")
            bench.pump(0.05)
        bench.command(1)
        bench.stopped()
        bench.command(7)
        caps = bench.api(11)["capabilities"]
        if (
            caps["api_major"] != 1
            or caps["api_minor"] < 1
            or caps["command_mask"] & 0x3FFFE != 0x3FFFE
        ):
            raise RuntimeError("Required API v1.1 capabilities absent")
        report["device"] = bench.g.store.device_id
        report["boot"] = bench.boot
        report["capabilities"] = caps
        uart_baseline = (bench.g.invalid, bench.g.endpoint.invalid_frames)
        report["uart_at_negotiation"] = dict(
            invalid_payloads=uart_baseline[0], invalid_frames=uart_baseline[1]
        )
        bench.record("API capabilities", "PASS", caps)
        initial = bench.api(12)
        expected = dict(
            zip(
                api_v1.SETTINGS.values(),
                [31, 100, 10, 5, 1, 20, 3960, 3950, 10000, 10000, 100000, 800],
            )
        )
        if initial["configuration"] != expected:
            if not final_profile:
                raise RuntimeError("Acceptance requires default RAM settings; reboot first")
            # The final profile explicitly owns its test settings. A previous
            # aborted run may have been unable to restore them until ACK history
            # was recovered. STOP/CLEAR/STOP_ACQ have already established safety.
            reset_allowed = True
            print(
                "PREPARE: restoring default RAM test settings; motor remains disarmed.", flush=True
            )
            bench.defaults()
            initial = bench.api(12)
            if initial["configuration"] != expected:
                raise RuntimeError("Default preparation failed")
            bench.record(
                "Prepared default RAM settings", "PASS", dict(revision=initial["revision"])
            )
        reset_allowed = True
        for sensor in range(1, 6):
            descriptor = bench.api(15, sensor)["sensor"]
            if descriptor["id"] != sensor:
                raise RuntimeError("Sensor descriptor mismatch")
            bench.record("Sensor descriptor " + api_v1.SENSORS[sensor], "PASS", descriptor)
        bench.api(13, api_v1.setting_argument("adxl_hz", 99), expected=1)
        if bench.api(12)["revision"] != initial["revision"]:
            raise RuntimeError("Rejected configuration changed revision")
        bench.record("Invalid setting leaves configuration unchanged", "PASS", {})
        for name, value in [("adxl_hz", 50), ("ina_hz", 2), ("ntc_hz", 1), ("encoder_hz", 5)]:
            bench.setting(name, value)
        bench.command(9)
        bench.api(13, api_v1.setting_argument("adxl_hz", 100), expected=3)
        start = bench.command(1)["device_ms"] + 1000
        bench.pump(8)
        end = bench.command(1)["device_ms"] - 500
        for sensor, hz in {1: 50, 2: 2, 3: 1, 4: 1, 5: 5}.items():
            rows = [
                s
                for s in bench.g.store.samples
                if s["sensor"] == sensor and start <= s["timestamp_us"] // 1000 < end
            ]
            verdict, detail = hw.sensor_verdict(sensor, rows)
            actual = len(rows) * 1000 / (end - start)
            if not 0.75 * hz <= actual <= 1.25 * hz:
                verdict = "FAIL"
            detail.update(expected_hz=hz, observed_hz=round(actual, 3))
            bench.record("Configured rate " + api_v1.SENSORS[sensor], verdict, detail)
            if verdict != "PASS":
                raise RuntimeError("Configured sample rate/quality failed")
        bench.stopped()
        bench.setting("sensor_mask", 8)
        bench.command(9)
        start = bench.command(1)["device_ms"] + 500
        bench.pump(3)
        end = bench.command(1)["device_ms"] - 200
        observed = {
            s["sensor"] for s in bench.g.store.samples if start <= s["timestamp_us"] // 1000 < end
        }
        if observed != {4}:
            raise RuntimeError(f"Sensor selection failed: {observed}")
        bench.record("Sensor mask selects BME280 only", "PASS", dict(observed=sorted(observed)))
        bench.stopped()
        bench.defaults()
        if bench.api(12)["configuration"] != expected:
            raise RuntimeError("Defaults not restored")
        if motor_test:
            bench.hb = True
            bench.command(2)
            bench.api(13, api_v1.setting_argument("adxl_hz", 50), expected=3)
            bench.command(4)
            bench.hb = False
            bench.record("Settings denied while ARMED", "PASS", {})
            bench.run(
                True,
                20,
                full=True,
                duty_sweep=[70, 80, 90, 100] if final_profile else None,
                ramp_sweep=final_profile,
            )
            if final_profile:
                bench.command(9)
                bench.pump(1)
                bench.full_motion(100, "stop", ramp=True, fine_from=70, hold_seconds=10)
                remaining = max(0, int(180 - (hw.ms() - started) / 1000 - 5))
                if remaining >= 5:
                    bench.final_stream(remaining)
        else:
            bench.record(
                "Motor movement and ARMED configuration guard",
                "NOT_RUN",
                "Use --motor-test for attended short pulses",
            )
        status = bench.api(17)["status"]
        if status["state"] != 0 or status["duty"] != 0 or status["faults"] != 0:
            raise RuntimeError("Final extended status unsafe")
        bench.record("Extended status", "PASS", status)
        for sensor in range(6):
            bench.record("Diagnostics " + str(sensor), "PASS", bench.api(14, sensor)["diagnostics"])
        uart_delta = dict(
            invalid_payloads=bench.g.invalid - uart_baseline[0],
            invalid_frames=bench.g.endpoint.invalid_frames - uart_baseline[1],
        )
        uart_ok = not any(uart_delta.values())
        bench.record(
            "UART integrity after capability negotiation", "PASS" if uart_ok else "FAIL", uart_delta
        )
        if not uart_ok:
            raise RuntimeError("New UART parsing errors during accepted API session")
        report["finished"] = True
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = str(exc) or "Operator interrupted"
        print("ABORT:", report["error"], flush=True)
    finally:
        if bench:
            if reset_allowed:
                try:
                    bench.stopped()
                    bench.defaults()
                except Exception as exc:
                    report["restore_error"] = str(exc)
            try:
                bench.close()
            except Exception as exc:
                report["cleanup_error"] = str(exc)
            report["checks"] = bench.results
        report["verdict"] = (
            "PASS"
            if report["finished"]
            and not any(k in report for k in ["error", "restore_error", "cleanup_error"])
            and not any(r["verdict"] == "FAIL" for r in report["checks"])
            else "FAIL"
        )
        report["scope"] = (
            "API behavior only; physical calibration and electrical waveform evidence remain separate."
        )
        if started is not None:
            report["elapsed_seconds"] = (hw.ms() - started) / 1000
        for folder in ["Debug", "Firmware"]:
            elf = root / folder / "STM32_Motor_Monitoring.elf"
            if elf.exists():
                report[folder.lower() + "_elf_sha256"] = hashlib.sha256(
                    elf.read_bytes()
                ).hexdigest()
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print("API ACCEPTANCE:", report["verdict"], "REPORT:", out / "report.json", flush=True)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--motor-test", action="store_true")
    parser.add_argument(
        "--final-3min",
        action="store_true",
        help="Attended ~180s comprehensive profile, including ramped 100%% PWM",
    )
    raise SystemExit(run(parser.parse_args()))
