"""Acceptance logic must reject missing/stale/faulted/unsupported evidence."""

import copy
import json
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "App/PC"))
import qualification as q
import hardware_test as hw


def samples(start=1000, end=31000):
    rows = []
    values = {
        1: [0, 0, 256],
        2: [100000, 12000, 1200],
        3: [25000, 2048, 10000],
        4: [24000, 88000, 48000],
        5: [0, 0, 0],
    }
    for sensor, hz in q.RATES.items():
        for index, tick in enumerate(range(start, end, int(1000 / hz)), 1):
            rows.append(
                dict(
                    sensor=sensor,
                    status=0,
                    flags=1,
                    sequence=index,
                    timestamp_us=tick * 1000,
                    values=values[sensor],
                    record=len(rows) + 1,
                )
            )
    return rows


class QualificationTests(unittest.TestCase):
    def test_api_run_history_restores_ack_across_repeated_acceptance_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def store(name):
                folder = root / name
                folder.mkdir()
                s = hw.ObservedStore(folder / "samples.sqlite", "device")
                self.addCleanup(s.db.close)
                return folder, s

            first, a = store("api-v1-hardware-first")
            second, b = store("api-v1-hardware-second")
            legacy, c = store("hardware-old")
            current, d = store("api-v1-hardware-current")

            def payload(record):
                return struct.pack(
                    "<BBBBIIQIiiii", 1, 130, 1, 1, 123, record, record * 10000, record, 0, 0, 0, 256
                )

            for record in range(1, 33):
                a.commit_sample(payload(record))
            for record in range(33, 65):
                b.commit_sample(payload(record))
            c.commit_sample(payload(1))
            candidates = hw.history_candidates(current)
            self.assertEqual(
                set(candidates), {(p / "samples.sqlite").resolve() for p in [first, second, legacy]}
            )
            hw.restore_history(d, candidates)
            self.assertEqual(
                d.db.execute("SELECT committed FROM streams WHERE boot=123").fetchone()[0], 64
            )
            ack = d.commit_sample(payload(65))
            self.assertEqual(struct.unpack_from("<I", ack, 8)[0], 65)

    def test_late_boundary_delivery_replayed_without_hiding_real_loss(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute(
            "CREATE TABLE samples(device TEXT,boot INTEGER,record INTEGER,sensor INTEGER,flags INTEGER,timestamp_us INTEGER,sensor_sequence INTEGER,status INTEGER,v0 INTEGER,v1 INTEGER,v2 INTEGER)"
        )
        rows = samples(1000, 61000)
        late = next(r for r in rows if r["sensor"] == 1 and r["timestamp_us"] == 30990000)

        def insert(r, device="board", boot=7):
            db.execute(
                "INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    device,
                    boot,
                    r["record"],
                    r["sensor"],
                    r["flags"],
                    r["timestamp_us"],
                    r["sequence"],
                    r["status"],
                    *r["values"],
                ),
            )

        for r in rows:
            if r is not late:
                insert(r)
        # A STATUS response can arrive before the last sample from its interval.
        previous = {}
        q.analyze_window(q.recorded_window(db, "board", 7, 1000, 31000), 1000, 31000, previous)
        self.assertEqual(
            q.analyze_window(
                q.recorded_window(db, "board", 7, 31000, 61000), 31000, 61000, previous
            )[0],
            "FAIL",
        )
        insert(late)
        insert(dict(late, status=-5), "other-board", 7)
        insert(dict(late, status=-5), "board", 8)
        previous = {}
        for a, b in [(1000, 31000), (31000, 61000)]:
            self.assertEqual(
                q.analyze_window(q.recorded_window(db, "board", 7, a, b), a, b, previous)[0], "PASS"
            )
        db.execute(
            "DELETE FROM samples WHERE device=? AND boot=? AND sensor=1 AND timestamp_us=40000000",
            ("board", 7),
        )
        self.assertEqual(
            q.analyze_window(q.recorded_window(db, "board", 7, 31000, 61000), 31000, 61000)[0],
            "FAIL",
        )

    def test_rate_errors_gaps_and_missing_data_are_rejected(self):
        rows = samples()
        self.assertEqual(q.analyze_window(rows, 1000, 31000)[0], "PASS")
        self.assertEqual(
            q.analyze_window([r for r in rows if r["sensor"] != 4], 1000, 31000)[0], "FAIL"
        )
        for key, value in [("status", -5), ("flags", 3), ("sequence", 10000)]:
            changed = copy.deepcopy(rows)
            changed[10][key] = value
            self.assertEqual(q.analyze_window(changed, 1000, 31000)[0], "FAIL")
        self.assertEqual(q.analyze_window(rows[:10], 1000, 31000)[0], "FAIL")

    def test_window_sequence_continuity_is_checked(self):
        previous = {1: 9999}
        # Sequence moving backwards must not be silently accepted.
        self.assertEqual(q.analyze_window(samples(), 1000, 31000, previous)[0], "FAIL")

    def test_six_faces_detects_dead_swapped_axis_and_noise(self):
        faces = {}
        for index, axis in enumerate("XYZ"):
            for sign in "+-":
                value = [0, 0, 0]
                value[index] = 256 if sign == "+" else -256
                faces[sign + axis] = dict(mean_raw=value, noise_std_raw=[1, 1, 1], samples=300)
        self.assertEqual(q.evaluate_faces(faces)["verdict"], "PASS")
        bad = copy.deepcopy(faces)
        bad["-X"]["mean_raw"][0] = 256
        self.assertEqual(q.evaluate_faces(bad)["verdict"], "FAIL")
        bad = copy.deepcopy(faces)
        bad["+Y"]["noise_std_raw"][0] = 20
        self.assertEqual(q.evaluate_faces(bad)["verdict"], "FAIL")

    def test_external_evidence_cannot_be_just_pass_label(self):
        for check in q.EXTERNAL_CHECKS:
            self.assertFalse(q.evaluate_external(check, dict(verdict="PASS")))
        data = dict(
            reference_instrument="meter",
            observations=[dict(reference_mA=50, ina_mA=51), dict(reference_mA=150, ina_mA=155)],
        )
        self.assertTrue(q.evaluate_external("ina-current-reference", data))
        data["observations"][1]["ina_mA"] = 250
        self.assertFalse(q.evaluate_external("ina-current-reference", data))
        cycle = dict(
            observations=[
                dict(new_boot=b, state=0, duty=0, token=0, faults=0, motor_moved=False)
                for b in [1, 2, 3]
            ]
        )
        self.assertTrue(q.evaluate_external("power-cycle", cycle))
        cycle["observations"][2]["new_boot"] = 2
        self.assertFalse(q.evaluate_external("power-cycle", cycle))

    def test_review_never_calls_automatic_only_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            fp = dict(source_sha256="x", elf_sha256="y")
            report = dict(
                device="uid",
                fingerprint=fp,
                finished=True,
                automatic_verdict="PASS",
                checks=[],
                physical={},
            )
            q.save(out / "qualification.json", report)
            with patch.object(q, "VALIDATION", out):
                result = q.review(out)
                self.assertEqual(result["verdict"], "AUTOMATIC_PASS_PHYSICAL_PENDING")
                self.assertTrue(result["open_items"])
                report["checks"] = [dict(test="INA error", verdict="FAIL")]
                q.save(out / "qualification.json", report)
                self.assertEqual(q.review(out)["verdict"], "OBSERVED_FAILURE")

    def test_trim_bounds_memory_without_forgetting_database_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            store = hw.ObservedStore(Path(temp) / "test.sqlite", "uid")
            payloads = []
            for record in range(1, 121):
                payload = struct.pack(
                    "<BBBBIIQIiiii",
                    1,
                    130,
                    3,
                    5,
                    123,
                    record,
                    record * 1000000,
                    record,
                    0,
                    25000,
                    2048,
                    10000,
                )
                store.commit_sample(payload)
                payloads.append(payload)
            bench = SimpleNamespace(
                g=SimpleNamespace(store=store), checked_samples=120, replies={1: "old"}
            )
            q.trim(bench)
            self.assertLessEqual(len(store.samples), 6)
            before = len(store.samples)
            store.commit_sample(payloads[0])
            self.assertEqual(len(store.samples), before)
            self.assertEqual(store.db.execute("SELECT count(*) FROM samples").fetchone()[0], 120)
            store.db.close()

    def test_component_report_does_not_promote_missing_stream_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            report = dict(
                device="uid",
                fingerprint=dict(source_sha256="x"),
                finished=True,
                automatic_verdict="FAIL",
                physical={},
                checks=[
                    dict(test="ADXL345 data", verdict="PASS"),
                    dict(
                        test="soak-window",
                        verdict="FAIL",
                        detail=dict(sensors={"ADXL345": dict(verdict="FAIL")}),
                    ),
                ],
            )
            q.save(out / "qualification.json", report)
            with patch.object(q, "VALIDATION", out):
                result = q.review(out)
            self.assertEqual(result["components"]["ADXL345"]["stream"], "FAIL")
            self.assertEqual(result["components"]["BME280"]["stream"], "NOT_RUN")
            self.assertEqual(result["components"]["ADXL345"]["live"], "PASS")

    def test_streaming_history_rejects_conflicting_record_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = []
            for name, temp_c in [("a", 25000), ("b", 30000)]:
                path = Path(temp) / (name + ".sqlite")
                paths.append(path)
                store = hw.ObservedStore(path, "uid")
                store.commit_sample(
                    struct.pack(
                        "<BBBBIIQIiiii", 1, 130, 3, 5, 123, 1, 1000, 1, 0, temp_c, 2048, 10000
                    )
                )
                store.db.close()
            target = hw.ObservedStore(Path(temp) / "merged.sqlite", "uid")
            with self.assertRaises(sqlite3.IntegrityError):
                hw.restore_history(target, paths)
            target.db.close()


if __name__ == "__main__":
    unittest.main()
