"""Virtual-clock checks; no UART, firmware upload, or physical motor motion."""
import contextlib
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "App/PC"))
import hardware_test as hw


class VirtualBench(hw.Bench):
    def __init__(self, voltage=12000, moving=True, stale=False, delay=False, faults=0, clear_fails=False):
        self.faults = faults
        self.clear_fails = clear_fails
        self.allow_zero_bus_voltage = False
        self.clock = 1000
        self.g = SimpleNamespace(store=SimpleNamespace(samples=[]))
        self.results = []
        self.calls = []
        self.duty = 0
        self.voltage = voltage
        self.moving = moving
        self.stale = stale
        self.delay = delay
        self.motor_deadline = None
        self.hb = False
        self.stationary_checked = False

    def pump(self, seconds):
        if seconds > 0.05:
            remaining = round(seconds * 1000)
            while remaining:
                step = min(50, remaining)
                self.pump(step / 1000)
                remaining -= step
            return
        self.clock += max(1, round(seconds * 1000))
        if self.delay and self.duty == 200:
            self.clock += 400
        if self.stale and self.duty:
            return
        for sensor in hw.NAMES:
            values = {1: [0, 0, 256], 2: [100000, self.voltage, 1200],
                      3: [25000, 2048, 10000], 4: [25000, 90000, 40000],
                      5: [10000, self.clock if self.moving else 0, 0]}[sensor]
            self.g.store.samples.append(dict(sensor=sensor, status=0, flags=1,
                values=values, sequence=self.clock, timestamp_us=self.clock*1000,
                host_ms=self.clock))

    def command(self, op, arg=0, **kwargs):
        self.calls.append((self.clock, op, arg))
        if op == 3:
            self.duty = arg
        if op == 4:
            self.duty = 0
        if op == 7 and not self.clear_fails:
            self.faults = 0
        reply = dict(device_ms=self.clock, duty=self.duty,
                     state=3 if self.faults else 0, faults=self.faults, token=0)
        # The fake does not model ARM/RUN states; check startup fault expectations.
        if kwargs.get("expected_faults") is not None and reply["faults"] != kwargs["expected_faults"]:
            raise RuntimeError(f"Unexpected command response: {reply}")
        return reply

    def wait_stationary(self):
        self.stationary_checked = True


class RampTests(unittest.TestCase):
    def run_profile(self, bench, short=False):
        with patch.object(hw, "ms", lambda: bench.clock), contextlib.redirect_stdout(io.StringIO()):
            bench.timed_ramp(30, 10) if short else bench.ramp_80s()

    def test_schedule_and_final_stop(self):
        bench = VirtualBench()
        self.run_profile(bench)
        pwm = [(t, arg) for t, op, arg in bench.calls if op == 3]
        self.assertEqual([arg for _, arg in pwm], list(range(0, 10001, 200)))
        self.assertEqual([t-pwm[0][0] for t, _ in pwm], list(range(0, 50001, 1000)))
        stop = [t for t, op, _ in bench.calls if op == 4][-1]
        self.assertEqual(stop-pwm[-1][0], 30000)
        self.assertEqual(stop-pwm[0][0], 80000)
        self.assertEqual(bench.duty, 0)
        self.assertTrue(bench.stationary_checked)

    def test_30_second_ramp_and_10_second_hold(self):
        bench = VirtualBench()
        self.run_profile(bench, short=True)
        pwm = [(t, arg) for t, op, arg in bench.calls if op == 3]
        self.assertEqual([arg for _, arg in pwm], list(range(0, 10001, 200)))
        self.assertEqual([t-pwm[0][0] for t, _ in pwm], list(range(0, 30001, 600)))
        stop = [t for t, op, _ in bench.calls if op == 4][-1]
        self.assertEqual(stop-pwm[-1][0], 10000)
        self.assertEqual(stop-pwm[0][0], 40000)
        self.assertEqual(bench.duty, 0)
        self.assertTrue(bench.stationary_checked)

    def test_short_profile_guards(self):
        for kwargs, message in ((dict(voltage=0), "Unsafe"),
                                (dict(stale=True), "Stale"),
                                (dict(moving=False), "No encoder motion"),
                                (dict(delay=True), "schedule delayed")):
            with self.subTest(kwargs=kwargs):
                bench = VirtualBench(**kwargs)
                with self.assertRaisesRegex((RuntimeError, TimeoutError), message):
                    self.run_profile(bench, short=True)
                if kwargs.get("voltage") == 0:
                    self.assertFalse(any(op == 2 for _, op, _ in bench.calls))

    def test_previous_link_fault_cleared_before_acquisition_and_arm(self):
        bench = VirtualBench(faults=2)
        self.run_profile(bench, short=True)
        ops = [op for _, op, _ in bench.calls]
        self.assertLess(ops.index(4), ops.index(7))
        self.assertLess(ops.index(7), ops.index(9))
        self.assertLess(ops.index(9), ops.index(2))
        self.assertEqual(bench.duty, 0)

    def test_other_faults_never_cleared_or_armed(self):
        for faults in (1, 3, 4, 6, 8, 10):
            with self.subTest(faults=faults):
                bench = VirtualBench(faults=faults)
                with self.assertRaisesRegex(RuntimeError, "Unexpected"):
                    self.run_profile(bench, short=True)
                self.assertFalse(any(op in (2, 7, 9) for _, op, _ in bench.calls))

    def test_failed_clear_prevents_acquisition_and_arm(self):
        bench = VirtualBench(faults=2, clear_fails=True)
        with self.assertRaisesRegex(RuntimeError, "Unexpected"):
            self.run_profile(bench, short=True)
        self.assertFalse(any(op in (2, 9) for _, op, _ in bench.calls))

    def test_explicit_zero_voltage_override_completes_ramp(self):
        bench = VirtualBench(voltage=0)
        bench.allow_zero_bus_voltage = True
        self.run_profile(bench, short=True)
        self.assertTrue(bench.stationary_checked)
        self.assertEqual(bench.duty, 0)
        self.assertTrue(any(op == 3 and arg == 10000 for _, op, arg in bench.calls))

    def test_override_preserves_nonzero_undervoltage_and_other_faults(self):
        base = dict(sensor=2, status=0, flags=1, values=[1000, 0, 0])
        self.assertTrue(hw.motion_sample_unsafe(base))
        self.assertFalse(hw.motion_sample_unsafe(base, True))
        for changes in (dict(status=-1), dict(flags=5),
                        dict(values=[750000, 0, 0]), dict(values=[-750000, 0, 0]),
                        dict(values=[1000, 500, 0]), dict(values=[1000, -1, 0]),
                        dict(sensor=1, status=-1)):
            with self.subTest(changes=changes):
                self.assertTrue(hw.motion_sample_unsafe(dict(base, **changes), True))

    def test_override_preserves_encoder_and_freshness_guards(self):
        for kwargs, message in ((dict(stale=True), "Stale"),
                                (dict(moving=False), "No encoder motion")):
            bench = VirtualBench(voltage=0, **kwargs)
            bench.allow_zero_bus_voltage = True
            with self.assertRaisesRegex(RuntimeError, message):
                self.run_profile(bench, short=True)

    def test_zero_voltage_prevents_arm(self):
        bench = VirtualBench(voltage=0)
        with self.assertRaisesRegex(RuntimeError, "Unsafe"):
            self.run_profile(bench)
        self.assertFalse(any(op == 2 for _, op, _ in bench.calls))

    def test_stale_data_aborts(self):
        with self.assertRaisesRegex(RuntimeError, "Stale"):
            self.run_profile(VirtualBench(stale=True))

    def test_missing_encoder_motion_aborts_at_30_percent(self):
        bench = VirtualBench(moving=False)
        with self.assertRaisesRegex(RuntimeError, "No encoder motion"):
            self.run_profile(bench)
        self.assertEqual(bench.duty, 3000)

    def test_late_schedule_aborts_without_skipping_to_next_step(self):
        bench = VirtualBench(delay=True)
        with self.assertRaisesRegex(TimeoutError, "schedule delayed"):
            self.run_profile(bench)
        self.assertEqual(bench.duty, 200)


if __name__ == "__main__":
    unittest.main()
