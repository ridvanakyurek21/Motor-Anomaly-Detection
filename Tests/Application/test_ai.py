"""AI boundaries: leakage, invalid measurements, filter and event accounting."""

from dataclasses import replace
import math
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest

from App.AI.model import (FEATURE_SCHEMA, applicability, audit, evaluate_run, fir_coefficients,
                          fit_reference, lowrate)
from App.AI.profiles import ProfileValue, readiness
from App.AI.readers import SQLiteReader, openbldc_record
from App.AI.schema import Point, validate_split


def record(name="analize_healthy10_500rpm_19mA_mait.csv", digest="a"):
    return openbldc_record(name, "revision", digest)


class AIBoundaries(unittest.TestCase):
    def test_split_before_windows_and_content_deduplication(self):
        a = record()
        b = record("analize_healthy20_500rpm_19mA_mait.csv")
        roles = {a.asset_group: "train", b.asset_group: "test"}
        with self.assertRaisesRegex(ValueError, "Duplicate content"):
            validate_split([a, b], roles)
        b = replace(b, file_sha256="b")
        self.assertEqual(validate_split([a, b], roles)[b.run_id], "test")
        with self.assertRaisesRegex(ValueError, "Only source-labelled healthy"):
            validate_split([replace(a, label="unknown")], roles)

    def test_source_labels_and_brake_current_are_not_motor_current(self):
        r = record("analize_misalignment10_SF_500rpm_19mA_bat.csv")
        self.assertEqual(r.label, "sensor_fault")
        self.assertEqual(r.conditions["brake_setting_ma"], 19)
        self.assertNotIn("motor_current_ma", r.conditions)
        self.assertIn("provisional", r.identity_evidence)
        env = record("analize_healthy10_ENV_500rpm_19mA_bat.csv")
        self.assertEqual(env.label, "unknown")

    def test_time_estimated_is_not_automatic_rejection(self):
        points = [Point(i*10000, i, (1., 2., 3.), flags=1) for i in range(100)]
        q = audit(points)
        self.assertEqual(q["time_estimated"], 100)
        self.assertEqual(q["status_errors"], 0)
        self.assertEqual(q["median_rate_hz"], 100)

    def test_sequence_wrap_is_source_specific(self):
        points = [Point(0, 65535, (1.,), sequence_bits=16),
                  Point(1000, 0, (1.,), sequence_bits=16)]
        self.assertEqual(audit(points)["sequence_discontinuities"], 0)
        self.assertEqual(audit([replace(p, sequence_bits=32) for p in points])[
            "sequence_discontinuities"], 1)

    def test_fir_passband_and_alias_attenuation(self):
        h = fir_coefficients(1000)
        def response(hz):
            return abs(sum(v*complex(math.cos(2*math.pi*hz*i/1000),
                                     -math.sin(2*math.pi*hz*i/1000)) for i, v in enumerate(h)))
        self.assertAlmostEqual(sum(h), 1)
        self.assertGreater(response(10), 0.95)
        self.assertLess(response(100), 0.01)

    def test_filter_is_causal_and_resets_after_gaps(self):
        points = [Point(i*1000, i, (math.sin(i/10), 0., 0.)) for i in range(2000)]
        first = list(lowrate(iter(points[:1000]), 1000))
        all_points = list(lowrate(iter(points), 1000))
        self.assertEqual(first, [p for p in all_points if p[0] <= 999000])
        broken = points[:1000] + [replace(p, timestamp_us=p.timestamp_us+100000) for p in points[1000:]]
        after = [t for t, _ in lowrate(iter(broken), 1000) if t > 999000]
        self.assertGreaterEqual(after[0], 1100000+254000)

    def test_unknown_profile_and_history_cannot_create_evidence(self):
        common = dict(module_compatible=True, required_channels_available=True, quality_ok=True)
        self.assertEqual(readiness(**common), "insufficient_evidence")
        self.assertEqual(readiness(**common, profile_available=True), "insufficient_evidence_profile_only")
        self.assertEqual(readiness(**common, healthy_reference_verified=True), "insufficient_evidence")
        self.assertEqual(readiness(**common, healthy_reference_verified=True,
                                   reference_conditions_covered=True), "ready_with_installation_reference")
        self.assertEqual(readiness(**{**common, "module_compatible": False},
                                   healthy_reference_verified=True), "unsupported_condition")
        with self.assertRaises(ValueError):
            ProfileValue(5, "A", "guessed", "LLM", "2026-10-18")

    def test_training_and_threshold_never_need_test_data(self):
        train = [dict(features=[v, v, v], feature_schema=FEATURE_SCHEMA) for v in (1., 1.1, .9)]
        model = fit_reference(train, train)
        self.assertEqual(model["center"], [1., 1., 1.])
        ws = [dict(features=[100.]*3, feature_schema=FEATURE_SCHEMA,
                   start_us=i*4000000, end_us=i*4000000+3990000, exposure_s=4)
              for i in range(3)]
        r = evaluate_run(model, replace(record(), label="anomalous"), ws, 12)
        self.assertEqual(r["alarm_events"], 1)
        self.assertIsNone(r["fault_onset_delay_s"])
        self.assertAlmostEqual(r["first_alert_since_record_start_s"], 7.99)
        # Missing a whole window must break two-window persistence.
        r = evaluate_run(model, record(), [ws[0], ws[2]], 12)
        self.assertEqual(r["alarm_events"], 0)
        self.assertAlmostEqual(r["coverage"], 2/3)

    def test_model_cannot_silently_transfer_to_another_measurement_chain(self):
        r = record()
        conditions = r.conditions.copy()
        conditions.pop("source_state")
        model = dict(motor_family=r.motor_family, channels=[vars(c) for c in r.channels],
                     supported_conditions=conditions, deployment_approved=False)
        self.assertEqual(applicability(model, r), "research_only")
        model["channels"] = tuple(model["channels"])
        self.assertEqual(applicability(model, r), "research_only")
        self.assertEqual(applicability(json.loads(json.dumps(model)), r), "research_only")
        self.assertEqual(applicability(model, replace(r, motor_family="brushed_DC")),
                         "unsupported_condition")
        channels = (replace(r.channels[0], unit="count"), *r.channels[1:])
        self.assertEqual(applicability(model, replace(r, channels=channels)),
                         "unsupported_condition")

    def test_sqlite_reader_uses_existing_decoder_and_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.sqlite"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE samples(device,boot,sensor,record,raw)")
            raw = struct.pack("<BBBBIIQIiiii", 1, 130, 2, 1, 7, 1, 1000, 1, -5, 0, 0, 0)
            db.execute("INSERT INTO samples VALUES(?,?,?,?,?)", ("uid", 7, 2, 1, raw))
            db.commit()
            db.close()
            reader = SQLiteReader(path)
            try:
                r = next(reader.records("snapshot-hash"))
                self.assertEqual(r.label, "unknown")
                p = next(reader.points(r))
                self.assertIsNone(p.values)
                self.assertEqual(p.status, -5)
                with self.assertRaises(sqlite3.OperationalError):
                    reader.db.execute("DELETE FROM samples")
            finally:
                reader.close()


if __name__ == "__main__":
    unittest.main()
