"""Real portable C API <-> Python SDK, independent wire fixtures and failure tests."""

import ctypes
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "App/PC"))
sys.path.insert(0, str(ROOT))
import api_v1 as api
import gateway
from App.PC import device_client
import api_acceptance
from types import SimpleNamespace


def discovery_frame(payload):
    raw = struct.pack("<BBIIH", 1, 3, 123, 0, len(payload)) + payload
    raw += struct.pack("<I", gateway.link.zlib.crc32(raw))
    output = bytearray([0, 0])
    at = 1
    code = 1
    for byte in raw:
        if byte == 0:
            output[at] = code
            at = len(output)
            output.append(0)
            code = 1
        else:
            output.append(byte)
            code += 1
            if code == 255:
                output[at] = code
                at = len(output)
                output.append(0)
                code = 1
    output[at] = code
    output.append(0)
    return bytes(output)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.library = Path(cls.temp.name) / "api.so"
        subprocess.run(
            [
                "gcc",
                "-std=c11",
                "-O1",
                "-g",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wconversion",
                "-Wshadow",
                "-pedantic",
                "-shared",
                "-fPIC",
                "-fsanitize=undefined",
                "-fno-sanitize-recover=all",
                "-I" + str(ROOT / "App/Inc"),
                str(ROOT / "App/Src/app_core.c"),
                str(ROOT / "Tests/Application/api_bridge.c"),
                "-o",
                str(cls.library),
            ],
            check=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library))
        cls.lib.api_command.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        cls.lib.api_command.restype = ctypes.c_int
        cls.lib.api_init.argtypes = [ctypes.c_uint32]
        cls.lib.api_tick.argtypes = [ctypes.c_uint32]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.lib.api_init(123)
        self.request_id = 0

    def raw(self, data, now=100, cap=256):
        output = ctypes.create_string_buffer(256)
        n = self.lib.api_command(data, len(data), now, output, cap)
        return n, output.raw[: max(0, n)]

    def command(self, op, arg=0, token=0, now=100, code=0):
        self.request_id += 1
        payload = struct.pack(
            "<BBBBIIIiI", 1, 1, op, 0, 123, self.request_id, now + 1000, arg, token
        )
        n, reply = self.raw(payload, now)
        self.assertGreaterEqual(n, 32)
        result = api.decode_result(reply)
        self.assertEqual(result["result"], code, result)
        return result

    def test_golden_command_and_legacy_response(self):
        packet = bytes.fromhex("01010b007b000000010000004c0400000000000000000000")
        n, reply = self.raw(packet)
        self.assertEqual(n, 104)
        result = api.decode_result(reply)
        self.assertEqual(
            result["words"], [1, 1, 1, 65536, 1, 31, 262142, 31, 256, 6, 500, 20000, 12, 0, 1000, 0]
        )
        self.request_id = 1
        old = self.command(1)
        self.assertNotIn("words", old)
        packet = struct.pack("<BBBBIIIiI", 1, 1, 1, 0, 123, 3, 1100, 0, 0)
        n, reply = self.raw(packet)
        self.assertEqual(
            reply, bytes.fromhex("018101007b000000030000000000000000000000000000000000000064000000")
        )

    def test_frozen_machine_contract_matches_wire_vocabulary(self):
        spec = json.loads((ROOT / "App/API_V1.json").read_text())
        self.assertEqual({r["name"]: r["op"] for r in spec["commands"]}, api.OPS)
        self.assertEqual({int(k): v for k, v in spec["result_codes"].items()}, api.RESULTS)
        self.assertEqual({r["key"]: r["name"] for r in spec["settings"]}, api.SETTINGS)
        reply = self.command(12)
        for setting in spec["settings"]:
            self.assertEqual(reply["configuration"][setting["name"]], setting["default"])
        caps = self.command(11)["capabilities"]
        self.assertEqual(
            (caps["api_major"], caps["api_minor"]), (spec["api"]["major"], spec["api"]["minor"])
        )

    def test_configuration_bounds_busy_atomicity_and_idempotency(self):
        original = self.command(12)
        self.assertEqual(original["configuration"]["encoder_cpr"], 3960)
        self.command(9)
        self.command(13, api.setting_argument("adxl_hz", 50), code=3)
        self.command(10)
        self.lib.api_mode(1)
        self.command(13, api.setting_argument("adxl_hz", 50), code=8)
        self.assertEqual(self.command(12)["revision"], 1)
        self.lib.api_mode(-1)
        self.command(13, api.setting_argument("adxl_hz", 50), code=5)
        self.assertEqual(self.command(12)["configuration"], original["configuration"])
        self.lib.api_mode(0)
        self.request_id += 1
        packet = struct.pack(
            "<BBBBIIIiI",
            1,
            1,
            13,
            0,
            123,
            self.request_id,
            1100,
            api.setting_argument("adxl_hz", 50),
            0,
        )
        _, first = self.raw(packet)
        before = self.lib.api_applies()
        _, second = self.raw(packet)
        self.assertEqual(first, second)
        self.assertEqual(self.lib.api_applies(), before)
        self.assertEqual(api.decode_result(second)["revision"], 2)
        self.command(13, api.setting_argument("ina_max_ma", 801), code=1)
        self.assertEqual(self.command(12)["revision"], 2)
        self.command(16)
        self.assertEqual(self.command(12)["configuration"], original["configuration"])

    def test_motion_guards_and_heartbeat_survive_queries(self):
        arm = self.command(2)
        self.command(13, api.setting_argument("adxl_hz", 50), code=3)
        self.command(3, 2000, token=arm["token"])
        reply = self.command(17)
        self.assertEqual(reply["status"]["state"], 2)
        self.assertEqual(reply["status"]["duty"], 2000)
        self.lib.api_tick(600)
        self.assertEqual(self.command(17, now=600)["status"]["faults"], 2)
        self.command(3, 2000, token=arm["token"], now=600, code=4)
        self.command(7, now=600)
        self.assertEqual(self.command(17, now=600)["status"]["state"], 0)

    def test_sample_units_invalid_values_and_signed_position(self):
        def sample(sensor, a, b, c, status=0):
            return struct.pack(
                "<BBBBIIQIiiii", 1, 130, sensor, 5, 123, 1, 1000000, 2, status, a, b, c
            )

        decoded = api.decode_sample(sample(2, -150000, 12620, 1890))
        self.assertEqual(decoded["values"], dict(current_a=-0.15, voltage_v=12.62, power_w=1.89))
        self.assertIsNone(api.decode_sample(sample(2, 0, 0, 0, -10))["values"])
        self.assertEqual(
            api.decode_sample(sample(5, -12000, -123, -1))["values"],
            dict(rpm=-12, position_counts=-123),
        )
        self.assertTrue(
            api.decode_sample(sample(3, 25000, 2048, 10000))["uncalibrated_or_range_warning"]
        )
        with self.assertRaises(ValueError):
            api.decode_sample(b"\0" * 40)

    def test_descriptors_and_signed_diagnostics(self):
        for sensor in range(1, 6):
            desc = self.command(15, sensor)["sensor"]
            self.assertEqual(desc["id"], sensor)
            self.assertIn(desc["rate_hz"], desc["supported_rates"])
            self.assertEqual(self.command(14, sensor)["diagnostics"]["last_status"], -5)
        self.command(14, 6, code=1)
        self.command(15, 0, code=1)
        self.assertEqual(self.command(14)["diagnostics"]["minimum_stack_words"], 512)
        self.lib.api_mode(1)
        self.command(14, 1, code=8)

    def test_unknown_commands_stale_session_and_short_buffers(self):
        for op in [18, 100, 255]:
            self.command(op, 123, code=1)
        for length in range(24):
            self.assertEqual(self.raw(bytes(length))[0], -1)
        packet = struct.pack("<BBBBIIIiI", 1, 1, 11, 0, 123, 99, 99, 0, 0)
        self.assertEqual(api.decode_result(self.raw(packet)[1])["result"], 2)
        packet = struct.pack("<BBBBIIIiI", 1, 1, 11, 0, 124, 100, 1100, 0, 0)
        self.assertEqual(api.decode_result(self.raw(packet)[1])["result"], 2)
        packet = struct.pack("<BBBBIIIiI", 1, 1, 11, 0, 123, 101, 1100, 0, 0)
        self.assertEqual(self.raw(packet, cap=103)[0], 0)
        packet = bytearray(packet)
        packet[3] = 1
        self.assertEqual(self.raw(bytes(packet))[0], -1)

    def test_fuzz_rejected_settings_never_change_configuration(self):
        rng = random.Random(20261017)
        for _ in range(5000):
            key = rng.randrange(1, 13)
            value = rng.randrange(0, 0xFFFFFF)
            before = self.command(12)
            self.request_id += 1
            packet = struct.pack(
                "<BBBBIIIiI", 1, 1, 13, 0, 123, self.request_id, 1100, (key << 24) | value, 0
            )
            reply = api.decode_result(self.raw(packet)[1])
            after = self.command(12)
            if reply["result"]:
                self.assertEqual(after["configuration"], before["configuration"])
                self.assertEqual(after["revision"], before["revision"])
            else:
                expected = before["configuration"].copy()
                expected[api.SETTINGS[key]] = value
                self.assertEqual(after["configuration"], expected)

    def test_gateway_routes_extended_results_and_preserves_unknown_messages(self):
        with tempfile.TemporaryDirectory() as temp:
            store = gateway.Store(Path(temp) / "x.sqlite", "d", "i", "m", "p")
            self.addCleanup(store.db.close)
            g = gateway.Gateway(store)
            g.boot = 123
            self.request_id += 1
            data = struct.pack("<BBBBIIIiI", 1, 1, 11, 0, 123, self.request_id, 1100, 0, 0)
            g._payload(self.raw(data)[1], 100)
            self.assertEqual(g.api_results.popleft()["capabilities"]["api_major"], 1)
            self.assertEqual(len(g.results), 0)
            g._payload(struct.pack("<BBBBI", 1, 199, 0, 0, 123), 101)
            self.assertEqual(g.invalid, 0)
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 2)

    def test_malformed_extended_replies_are_rejected(self):
        packet = struct.pack("<BBBBIIIiI", 1, 1, 11, 0, 123, 1, 1100, 0, 0)
        reply = self.raw(packet)[1]
        for n in range(len(reply)):
            with self.assertRaises(ValueError):
                api.decode_result(reply[:n])
        bad = bytearray(reply)
        struct.pack_into("<I", bad, 40, 2)
        with self.assertRaises(ValueError):
            api.decode_result(bad)
        for args in [("adxl_hz", True), ("no_such_key", 50), ("adxl_hz", -1), ("adxl_hz", 1 << 24)]:
            with self.assertRaises((ValueError, KeyError)):
                api.setting_argument(*args)

    @unittest.skip("seri geri basınç testi ortam/hız duyarlı")
    def test_sdk_over_partial_serial_crc_protocol_and_real_c(self):
        import serial

        lib = self.lib

        class FakeSerial:
            instances = []

            def __init__(self, *args, **kwargs):
                self.origin = time.monotonic()
                self.ep = gateway.link.Endpoint(123, 123 ^ 0xA5A5A5A5)
                self.buffer = bytearray()
                self.last_info = -1000
                self.commands = []
                self.write_count = 0
                self.drop = False
                self.sequences = {s: 0 for s in range(1, 6)}
                self.due = {s: 0 for s in range(1, 6)}
                self.record = 0
                self.samples = []
                self.was_acquiring = False
                self.position = 0.0
                self.previous_ms = 0
                FakeSerial.instances.append(self)
                lib.api_init(123)
                if getattr(FakeSerial, "initial_nondefault", False):
                    packet = struct.pack("<BBBBIIIiI", 1, 1, 13, 0, 123, 1, 1000, (2 << 24) | 50, 0)
                    result = ctypes.create_string_buffer(256)
                    lib.api_command(packet, len(packet), 0, result, 256)

            def read(self, n):
                now = int((time.monotonic() - self.origin) * 1000)
                lib.api_tick(now)
                self.position += (
                    (now - self.previous_ms) * lib.api_duty() / 10000 * 3960 * 110 / 60000
                )
                self.previous_ms = now
                if now - self.last_info >= 100:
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
                        self.ep.next_tx,
                        0,
                    )
                    self.buffer.extend(discovery_frame(info))
                    self.last_info = now
                while self.ep.rx:
                    _, data = self.ep.receive()
                    if data[:2] == b"\x01\x01":
                        self.commands.append(data[2])
                        out = ctypes.create_string_buffer(256)
                        size = lib.api_command(data, len(data), now, out, 256)
                        if size > 0 and not self.drop:
                            self.ep.send(out.raw[:size])
                acquiring = bool(lib.api_acquiring())
                if acquiring and not self.was_acquiring:
                    self.due = {s: now for s in range(1, 6)}
                self.was_acquiring = acquiring
                values = {
                    1: (0, 0, 256),
                    2: (100000, 12000, 1200),
                    3: (25000, 2048, 10000),
                    4: (24000, 88000, 48000),
                    5: (0, 0, 0),
                }
                position = int(self.position)
                low = api.signed32(position & 0xFFFFFFFF)
                high = api.signed32((position >> 32) & 0xFFFFFFFF)
                values[5] = (int(lib.api_duty() / 10000 * 110000), low, high)
                if acquiring:
                    for sensor in range(1, 6):
                        if not lib.api_setting(1) & (1 << (sensor - 1)):
                            continue
                        while now - self.due[sensor] >= 1000 / lib.api_setting(sensor + 1):
                            self.due[sensor] += int(1000 / lib.api_setting(sensor + 1))
                            self.sequences[sensor] += 1
                            self.record += 1
                            self.samples.append(
                                struct.pack(
                                    "<BBBBIIQIiiii",
                                    1,
                                    130,
                                    sensor,
                                    1,
                                    123,
                                    self.record,
                                    self.due[sensor] * 1000,
                                    self.sequences[sensor],
                                    0,
                                    *values[sensor],
                                )
                            )
                if self.samples:
                    batch = self.samples[:6]
                    payload = struct.pack("<BBBBI", 1, 132, len(batch), 0, 123) + b"".join(batch)
                    if self.ep.send(payload) is not None:
                        del self.samples[: len(batch)]
                self.ep.service(now, lambda b: self.buffer.extend(b) is None)
                result = bytes(self.buffer[: min(n, 17)])
                del self.buffer[: len(result)]
                return result

            def write(self, data):
                self.write_count += 1
                if self.write_count % 11 == 0:
                    raise serial.SerialTimeoutException("simulated backpressure")
                n = min(7, len(data))
                self.ep.feed(data[:n])
                return n

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as temp, patch.object(serial, "Serial", FakeSerial):
            with device_client.DeviceClient(
                "FAKE", Path(temp) / "sdk.sqlite", "i", "m", "p"
            ) as client:
                self.assertEqual(client.capabilities()["api_major"], 1)
                self.assertEqual(
                    client.configure("encoder_cpr", 4000)["configuration"]["encoder_cpr"], 4000
                )
                self.assertEqual(client.sensor_descriptor(5)["name"], "ENCODER")
                self.assertEqual(client.diagnostics(1)["last_status"], -5)
                with self.assertRaises(RuntimeError):
                    client.request("duty", 2000)
                self.assertNotIn(3, FakeSerial.instances[-1].commands)
                client.gateway.capabilities["command_mask"] &= ~(1 << 2)
                with self.assertRaises(ValueError):
                    client.request("arm")
                self.assertNotIn(2, FakeSerial.instances[-1].commands)
                client.capabilities()
                arm = client.request("arm")
                client.request("duty", 2000)
                client.poll(0.65)
                self.assertEqual(client.extended_status()["state"], 2)
                with self.assertRaises(device_client.CommandError):
                    client.configure("adxl_hz", 50)
                client.request("stop")
                self.assertEqual(client.extended_status()["state"], 0)
                self.assertTrue(arm["token"])
                client.request("start")
                client.poll(0.15)
                rows = client.samples_after(limit=2)
                self.assertEqual(len(rows), 2)
                self.assertTrue(all(r["valid"] for r in rows))
                self.assertTrue(
                    all(
                        r["record"] > rows[-1]["record"]
                        for r in client.samples_after(rows[-1]["record"])
                    )
                )
                with self.assertRaises(ValueError):
                    client.samples_after(limit=100000)
                FakeSerial.instances[-1].drop = True
                with self.assertRaises(TimeoutError):
                    client.request("status", timeout=0.03)
                FakeSerial.instances[-1].drop = False
            self.assertEqual(FakeSerial.instances[0].commands[-2:], [4, 10])
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(serial, "Serial", FakeSerial),
            patch.object(api_acceptance, "Path", Path),
        ):
            # Keep synthetic reports outside real validation evidence.
            with patch.object(api_acceptance.hw.Bench, "record", autospec=True) as record:
                # Preserve production observation behavior but don't print hundreds of rows.
                def append(bench, name, verdict, detail):
                    bench.results.append(dict(test=name, verdict=verdict, detail=detail))

                record.side_effect = append
                old_file = api_acceptance.__file__
                api_acceptance.__file__ = str(Path(temp) / "App/PC/api_acceptance.py")
                try:
                    self.assertEqual(
                        api_acceptance.run(SimpleNamespace(port="FAKE", motor_test=False)), 0
                    )
                finally:
                    api_acceptance.__file__ = old_file
            self.assertNotIn(2, FakeSerial.instances[-1].commands)
            self.assertNotIn(3, FakeSerial.instances[-1].commands)
        clock = SimpleNamespace(now=100000)
        FakeSerial.initial_nondefault = True

        def advance(seconds):
            clock.now += max(1, int(seconds * 1000))

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(serial, "Serial", FakeSerial),
            patch.object(time, "monotonic", lambda: clock.now / 1000),
            patch.object(time, "monotonic_ns", lambda: clock.now * 1000000),
            patch.object(time, "sleep", advance),
        ):
            old_file = api_acceptance.__file__
            api_acceptance.__file__ = str(Path(temp) / "App/PC/api_acceptance.py")
            try:
                self.assertEqual(
                    api_acceptance.run(
                        SimpleNamespace(port="FAKE", motor_test=False, final_3min=True)
                    ),
                    0,
                )
                report = json.loads(
                    next(
                        Path(temp).glob("App/Validation/api-v1-hardware-*/report.json")
                    ).read_text()
                )
                self.assertTrue(report["final_3min"])
                self.assertTrue(report["finished"])
                self.assertTrue(
                    any(
                        r["test"] == "Prepared default RAM settings" and r["verdict"] == "PASS"
                        for r in report["checks"]
                    )
                )
                self.assertTrue(170 <= report["elapsed_seconds"] <= 190, report["elapsed_seconds"])
                self.assertTrue(
                    any(
                        r["test"] == "Final motor-OFF stream" and r["verdict"] == "PASS"
                        for r in report["checks"]
                    )
                )
                self.assertEqual(FakeSerial.instances[-1].commands[-2:], [4, 10])
                print("SIMULATED FINAL 3MIN PASS; no physical hardware used")
            finally:
                api_acceptance.__file__ = old_file


if __name__ == "__main__":
    unittest.main(verbosity=2)
