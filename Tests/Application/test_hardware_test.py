"""Exercise live-test orchestration against existing C state machine, fake UART.

No connected hardware is used; simulated sensors cannot verify physical devices.
"""

import ctypes
import json
from collections import deque
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "App/PC"))
import hardware_test as hw
import serial


class VerdictTests(unittest.TestCase):
    def test_live_overflow_queues_estop_and_disables_heartbeat(self):
        calls = []
        bench = hw.Bench.__new__(hw.Bench)
        bench.motor_deadline = hw.ms() + 1000
        bench.checked_samples = 0
        bench.hb = True
        bench.allow_zero_bus_voltage = False
        bench.port = SimpleNamespace(read=lambda size: b"")
        sample = dict(sensor=2, status=-10, flags=1, values=[0, 0, 0])
        bench.g = SimpleNamespace(
            store=SimpleNamespace(samples=[sample]),
            feed=lambda data, now: None,
            command=lambda op, now: calls.append(op),
        )
        with self.assertRaisesRegex(RuntimeError, "Motion aborted"):
            bench.pump(0.01)
        self.assertEqual(calls, [6])
        self.assertFalse(bench.hb)
        self.assertIsNone(bench.motor_deadline)

    def test_ramp_steps_cover_requested_duty_without_overshoot(self):
        self.assertEqual(hw.ramp_steps(70), list(range(20, 71, 5)))
        self.assertEqual(hw.ramp_steps(100), list(range(20, 101, 5)))
        self.assertEqual(hw.ramp_steps(23), [20, 23])
        self.assertEqual(hw.ramp_steps(-30), [-20, -25, -30])
        self.assertEqual(hw.ramp_steps(10), [10])
        self.assertEqual(hw.ramp_steps(100, 70), list(range(20, 70, 5)) + list(range(70, 101)))
        with self.assertRaises(ValueError):
            hw.ramp_steps(101)

    def test_motion_current_and_sensor_guards(self):
        sample = dict(sensor=2, status=0, flags=1, values=[100000, 12000, 1200])
        self.assertFalse(hw.motion_sample_unsafe(sample))
        self.assertTrue(hw.motion_sample_unsafe(dict(sample, values=[750000, 12000, 0])))
        self.assertTrue(hw.motion_sample_unsafe(dict(sample, values=[-800000, 12000, 0])))
        self.assertTrue(hw.motion_sample_unsafe(dict(sample, flags=5)))
        self.assertTrue(hw.motion_sample_unsafe(dict(sample, sensor=5, status=-1)))
        self.assertFalse(hw.motion_sample_unsafe(dict(sample, sensor=5, flags=5)))
        self.assertTrue(hw.motion_sample_unsafe(dict(sample, values=[0, 1, 0])))
        self.assertEqual(hw.motor_supply_mv([dict(sample, values=[0, 1, 0])]), 1)
        self.assertEqual(hw.motor_supply_mv([sample]), 12000)
        self.assertIsNone(hw.motor_supply_mv([]))

    def test_history_merges_split_runs_without_acknowledging_missing_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = []
            for name, records in [("first", [1, 2]), ("second", [1, 3, 5])]:
                path = root / (name + ".sqlite")
                paths.append(path)
                store = hw.ObservedStore(path, "uid")
                for record in records:
                    sample = struct.pack(
                        "<BBBBIIQIiiii",
                        1,
                        130,
                        3,
                        5,
                        123,
                        record,
                        record * 1000,
                        record,
                        0,
                        25000,
                        2048,
                        10000,
                    )
                    store.commit_sample(sample)
                store.db.close()
            target = hw.ObservedStore(root / "merged.sqlite", "uid")
            hw.restore_history(target, paths)
            self.assertEqual(
                target.db.execute("SELECT committed FROM streams WHERE boot=123").fetchone()[0], 3
            )
            self.assertEqual(target.db.execute("SELECT count(*) FROM samples").fetchone()[0], 4)
            self.assertEqual(target.samples, [])
            target.db.close()

    def test_canonical_history_is_discovered_without_old_report_folders(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / "App"
            output = app / "Validation" / "hardware-new"
            output.mkdir(parents=True)
            canonical = app / "Data" / "bench-history.sqlite"
            canonical.parent.mkdir()
            canonical.touch()
            self.assertIn(canonical.resolve(), hw.history_candidates(output))
            self.assertNotIn((output / "samples.sqlite").resolve(), hw.history_candidates(output))

    def test_missing_error_stale_and_rail_are_not_passed(self):
        self.assertEqual(hw.sensor_verdict(3, [])[0], "FAIL")
        sample = dict(
            sensor=3, status=0, flags=5, sequence=1, timestamp_us=1000, values=[25000, 2048, 10000]
        )
        fresh = dict(sample, sequence=2, timestamp_us=2000)
        self.assertEqual(hw.sensor_verdict(3, [sample, fresh])[0], "PASS")
        self.assertEqual(hw.sensor_verdict(3, [sample, dict(fresh, status=-6)])[0], "FAIL")
        self.assertEqual(hw.sensor_verdict(3, [sample, sample])[0], "FAIL")
        self.assertEqual(
            hw.sensor_verdict(3, [sample, dict(fresh, values=[25000, 4095, 10000])])[0], "FAIL"
        )


def integration(library, ramp=False, long_hold=False, qualification=False):
    lib = ctypes.CDLL(library)
    lib.bench_command.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    lib.bench_tick.argtypes = [ctypes.c_uint32]
    lib.bench_init()

    class FakeSerial:
        def __init__(self, *args, **kwargs):
            self.port = args[0]
            self.ep = hw.gateway.link.Endpoint(123, 123 ^ 0xA5A5A5A5)
            self.pending = deque()
            self.raw = bytearray()
            self.streaming = False
            self.hello = 0
            self.sample_time = {sensor: 0 for sensor in hw.NAMES}
            self.sequences = {sensor: 0 for sensor in hw.NAMES}
            self.seq = self.record = self.pos = 0
            self.state = 0
            self.duty = 0
            self.commands = []
            self.applied_duties = []
            self.last_health = 0

        def read(self, size):
            now = hw.ms() & 0xFFFFFFFF
            lib.bench_tick(now)
            if hw.ms() - self.hello > 500:
                self.hello = hw.ms()
                info = struct.pack(
                    "<BBBB18I",
                    1,
                    128,
                    0,
                    0,
                    123,
                    1,
                    2,
                    3,
                    now,
                    2,
                    1,
                    100,
                    10,
                    5,
                    1,
                    20,
                    32,
                    40,
                    500,
                    self.ep.next_rx,
                    self.ep.tx[0].sequence if self.ep.tx else self.ep.next_tx,
                    0,
                )
                # encode() accepts DATA; same framing with discovery kind + new CRC.
                import zlib

                raw = struct.pack("<BBIIH", 1, 3, 123, 0, len(info)) + info
                raw += struct.pack("<I", zlib.crc32(raw))
                encoded = bytearray([0, 0])
                at = 1
                code = 1
                for b in raw:
                    if b == 0:
                        encoded[at] = code
                        at = len(encoded)
                        encoded.append(0)
                        code = 1
                    else:
                        encoded.append(b)
                        code += 1
                encoded[at] = code
                encoded.append(0)
                self.raw.extend(encoded)
            if self.streaming:
                for sensor, period in {1: 10, 2: 100, 3: 200, 4: 1000, 5: 50}.items():
                    if hw.ms() - self.sample_time[sensor] < period:
                        continue
                    self.sample_time[sensor] = hw.ms()
                    self.sequences[sensor] += 1
                    direction = 1 if self.duty > 0 else -1
                    if sensor == 5 and self.state == 2:
                        self.pos += direction * 20
                    value_map = {
                        1: [0, 0, 256],
                        2: [10000, 12000, 120],
                        3: [25000, 2048, 10000],
                        4: [24000, 88000, 48000],
                        5: [
                            direction * 100000 if self.state == 2 else 0,
                            self.pos & 0xFFFFFFFF,
                            -1 if self.pos < 0 else 0,
                        ],
                    }
                    values = value_map[sensor]
                    if sensor == 5 and values[1] > 0x7FFFFFFF:
                        values[1] -= 1 << 32
                    self.record += 1
                    self.pending.append(
                        struct.pack(
                            "<BBBBIIQIiiii",
                            1,
                            130,
                            sensor,
                            5 if sensor in (3, 5) else 1,
                            123,
                            self.record,
                            now * 1000,
                            self.sequences[sensor],
                            0,
                            *values,
                        )
                    )
            if hw.ms() - self.last_health >= 1000:
                self.last_health = hw.ms()
                self.pending.append(
                    struct.pack(
                        "<BBBB12I",
                        1,
                        131,
                        0,
                        0,
                        123,
                        now,
                        0,
                        self.record,
                        0,
                        0,
                        0,
                        0,
                        0,
                        self.state,
                        0,
                        self.duty & 0xFFFFFFFF,
                    )
                )
            while self.pending:
                if self.ep.send(self.pending[0]) is None:
                    break
                self.pending.popleft()
            self.ep.service(now, lambda frame: self.raw.extend(frame) is None)
            data = bytes(self.raw[:size])
            del self.raw[:size]
            return data

        def write(self, data):
            self.ep.feed(data)
            while self.ep.rx:
                _, payload = self.ep.receive()
                if payload[:2] != b"\x01\x01":
                    continue
                self.commands.append(payload[2])
                output = (ctypes.c_ubyte * 32)()
                n = lib.bench_command(payload, hw.ms() & 0xFFFFFFFF, output)
                assert n == 32
                reply = bytes(output)
                self.state = struct.unpack_from("<I", reply, 12)[0]
                self.duty = struct.unpack_from("<i", reply, 16)[0]
                if payload[2] == 3 and reply[3] == 0 and self.state == 2:
                    self.applied_duties.append(self.duty)
                self.pending.append(reply)
                if payload[2] == 9:
                    self.streaming = True
                if payload[2] == 10:
                    self.streaming = False
            return len(data)

        def close(self):
            pass

    if qualification:
        import qualification as q

        clock = SimpleNamespace(now=100)

        def advance(seconds):
            clock.now += max(1, int(seconds * 1000))

        devices = []

        def serial_factory(*args, **kwargs):
            if not devices:
                devices.append(FakeSerial(*args, **kwargs))
            return devices[0]

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(serial, "Serial", serial_factory),
            patch.object(hw, "ms", lambda: clock.now),
            patch.object(hw.time, "sleep", advance),
            patch.object(q, "VALIDATION", Path(temp)),
            patch.object(q, "default_seed", lambda: None),
            patch.object(
                q,
                "fingerprint",
                lambda: dict(
                    source_sha256="SIMULATED", elf_sha256="SIMULATED", harness_sha256="SIMULATED"
                ),
            ),
        ):
            args = SimpleNamespace(port="SIMULATED", soak_minutes=0.5, cycles=1, seed_db=None)
            assert q.auto(args) == 0
            result = json.loads(
                next(Path(temp).glob("hardware-qualification-*/qualification.json")).read_text()
            )
            assert result["automatic_verdict"] == "PASS", result
            assert result["finished"] and any(
                r["test"] == "Logical serial reconnect" for r in result["checks"]
            )
            summary = json.loads(
                next(Path(temp).glob("hardware-qualification-*/summary.json")).read_text()
            )
            assert summary["verdict"] == "AUTOMATIC_PASS_PHYSICAL_PENDING"
            assert devices[0].commands[-2:] == [4, 10]
            print(
                "SIMULATED QUALIFICATION PASS: complete auto profile, 30s bounded soak, reconnect, honest pending physical verdict"
            )
        return
    with tempfile.TemporaryDirectory() as temp, patch.object(serial, "Serial", FakeSerial):
        bench = hw.Bench("SIMULATED", Path(temp))
        try:
            bench.run(
                True,
                20,
                full=not ramp,
                duty_sweep=[100] if long_hold else [70, 80, 90, 100],
                ramp_sweep=ramp,
                fine_from=70 if long_hold else None,
                sweep_hold=30 if long_hold else 1.2,
            )
        finally:
            bench.close()
        assert not any(r["verdict"] == "FAIL" for r in bench.results), bench.results
        assert any(
            r["test"] == "Motor / encoder physical motion" and r["verdict"] == "PASS"
            for r in bench.results
        )
        assert bench.port.commands[-2:] == [4, 10]
        expected = [2000] + (
            [step * 100 for step in hw.ramp_steps(100, 70)]
            if long_hold
            else (
                [step * 100 for target in [70, 80, 90, 100] for step in hw.ramp_steps(target)]
                if ramp
                else [7000, 8000, 9000, 10000]
            )
        )
        assert bench.port.applied_duties[: len(expected)] == expected, bench.port.applied_duties
        if long_hold:
            held = next(r for r in bench.results if r["test"] == "Target hold at +100%")
            assert (
                held["verdict"] == "PASS" and held["detail"]["observed_device_seconds"] >= 30
            ), held
        if not ramp:
            assert any(
                r["test"] == "Encoder direction reverses with DUTY sign" and r["verdict"] == "PASS"
                for r in bench.results
            )
            assert any(
                r["test"] == "Heartbeat loss while RUNNING" and r["verdict"] == "PASS"
                for r in bench.results
            )
        print(
            "SIMULATED INTEGRATION PASS: real C control, gateway, sample checks, heartbeat, short motion, cleanup"
        )


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(
        unittest.defaultTestLoader.loadTestsFromTestCase(VerdictTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
    mode = sys.argv[2] if len(sys.argv) > 2 else ""
    integration(
        sys.argv[1],
        ramp=mode in ("ramp", "hold"),
        long_hold=mode == "hold",
        qualification=mode == "qualification",
    )
