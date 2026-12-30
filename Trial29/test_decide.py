"""Boundary and evidence checks. No connections to a running instance."""

import unittest
from decimal import Decimal

from decide import AXES, decisions, domain, encode, outputs, publish, record
from guidance import Display, Guidance, display_distance, sample_error, target

CTX = {
    "origin_ns": 0,
    "stand_id": "346",
    "airport_code": "ZHEC",
    "replay_id": "t29-0001",
    "scene_version": 1,
    "rev": 1,
    "stream": "test",
    "instance_id": "a",
    "writer_id": "b",
    "run_id": "c",
    "activation_id": "d",
    "config_version": "e",
    "calib_version": 1,
    "config_hash": "f",
    "calib_digest": "g",
}
LINE = target(
    {"planned_type": "TEST", "target_stop_id": 2},
    {
        "stand_line": {
            "stops": [{"stop_line_id": "S2", "template_y_m": 4, "observed_y_m": 4.5}]
        }
    },
)


def row(seq=1, d=11.76, x=-0.22, v=1.47, age=1):
    now = (seq + 1) * 50
    at = now - age
    i = (seq + 1) // 2
    r = {
        **CTX,
        "seq": seq,
        "airport_id": "ZHEC",
        "schema_version": "3.0",
        "mode": "REPLAY",
        "time_base": "REPLAY_UNIX_MS",
        "preview_only": True,
        "approved": False,
        "frame_id": "S",
        "position_valid": False,
        "position_at_ms": None,
        "expires_ms": None,
        "reference_point_s_m": None,
        "versions": {"config_hash": "f", "calibration": "g"},
        "frame_ref": {
            "axes": AXES,
            "handedness": "right",
            "frame_id": "S",
            "origin_stop_id": "S1",
            "line_id": "CL346",
            "line_version": "v2",
        },
        "at": now,
        "t_ms": now,
        "expires": now + 165,
        "target_check": {"valid": False, "status": "PENDING"},
        "track_id": None,
        "aircraft": None,
        "nose_gear": None,
        "status": "INPUT_INVALID",
        "reasons": ["NO_NEW_SCAN"] if seq % 2 == 0 else [],
        "source": {
            "lidar_scan_id": None,
            "video_frame_id": None,
            "sync_frame_id": None,
        },
    }
    if seq % 2:
        r.update(
            source={
                "lidar_scan_id": i,
                "video_frame_id": i + 1 if i < 900 else None,
                "sync_frame_id": i,
                "scan_end_ns": str(at * 1000000),
                "exposure_ns": str(at * 1000000) if i < 900 else None,
            },
            track_id="AC",
            status="PARTIAL",
            aircraft={"heading_deg": -90},
            nose_gear={
                "contact": {
                    "state": "MEASURED",
                    "point_s_m": [x, float(Decimal(str(d)) + 4), 0],
                }
            },
            preview={
                "position_at_ms": at,
                "position_expires_ms": at + 100,
                "motion": {"velocity_s_mps": [0, -v], "approach_speed_mps": v},
            },
        )
    return r


class Policy(unittest.TestCase):
    def setUp(self):
        self.g = Guidance(LINE)

    def test_reference(self):
        s = self.g.step(row())
        self.assertEqual(
            (
                s["distance_raw_m"],
                s["lateral_pilot"],
                s["rel_heading_deg"],
                s["approach_speed_mps"],
            ),
            (11.76, 0.22, 0, 1.47),
        )
        self.assertEqual(s["screen"]["distance_text"], "12 m")
        self.assertEqual(s["screen"]["lateral_text"], "R 0.22 m")
        self.assertEqual(s["screen"]["template"], "GUIDE")
        self.assertEqual(s["y_stop_m"], 4)

    def test_rounding(self):
        for d, label in ((3.001, "4 m"), (3, "3.0 m"), (0.004, "0.1 m"), (0, None)):
            self.assertEqual(display_distance(d)[1], label)
        self.assertEqual(self.g.step(row(d=-0.39))["over_m"], 0.39)

    def test_stages(self):
        for i, (d, s) in enumerate(
            (
                (81, "WAIT"),
                (80, "CAPTURE"),
                (40, "AZIMUTH"),
                (25, "GUIDE"),
                (0, "STOP"),
                (-0.5, "STOP"),
            )
        ):
            self.assertEqual(self.g.step(row(i * 2 + 1, d))["screen_intent"], s)

    def test_arrow(self):
        a = Display()
        for t, e, want in [
            (0, 0.45, "LEFT"),
            (1, -0.45, "RIGHT"),
            (2, 0, "RIGHT"),
            (1001, 0, "RIGHT"),
            (1002, 0, "NONE"),
        ]:
            self.assertEqual(a.direction(e, 10, t), want)

    def test_slow(self):
        for d, cap in [(10, 2), (20, 3), (25, 4)]:
            a = Display()
            for t, v, want in [
                (0, cap, True),
                (100, cap - 0.1, True),
                (1200, cap - 0.2, True),
                (2199, cap - 0.2, True),
                (2200, cap - 0.2, False),
            ]:
                self.assertEqual(a.speed(v, d, t), want)
        a = Display()
        self.assertTrue(a.speed(4, 25, 0))
        self.assertTrue(a.speed(2, 25, 500))
        self.assertTrue(a.speed(2, 20, 1500))

    def test_age_and_sync(self):
        for age, want in ((-1, "G215"), (99, None), (100, None), (101, "G215")):
            self.assertEqual(sample_error(row(age=age)), want)
        r = row()
        for delta, expected in [(35000000, None), (35000001, "PAIR_INVALID")]:
            r["source"]["exposure_ns"] = str(int(r["source"]["scan_end_ns"]) + delta)
            self.assertEqual(sample_error(r), expected)

    def test_latch(self):
        self.g.step(row(1, 25.01))
        self.assertFalse(self.g.latches)
        self.g.step(row(3, 25))
        r = row(5, 24.9)
        r["track_id"] = "other"
        r["target_check"].update(
            valid=True,
            evidence_id="T",
            evidence_at_ms=250,
            valid_until_ms=351,
            status="MATCH",
            match_level="SUBTYPE",
        )
        self.g.step(r)
        self.assertEqual(self.g.latches["G203"]["seq"], 3)
        r["target_check"]["status"] = "MISMATCH_BY_CONTOUR"
        self.assertEqual(self.g.step(r)["screen_intent"], "STOP")
        self.assertIn("G202", self.g.latches)

    def test_loss(self):
        for i, x in enumerate((0.49, 0.50, 0.51)):
            s = self.g.step(row(1 + i * 2, 2, x))
            self.assertEqual("G214" in s["reason_codes"], x > 0.50)
        r = row(7)
        r["nose_gear"] = None
        s = self.g.step(r)
        self.assertIn("G213", s["reason_codes"])
        self.assertIsNone(s["distance_raw_m"])

    def test_stop(self):
        self.g.step(row())
        r = row(2)
        r["stop_required"] = True
        for x in (r, row(3)):
            out = record(self.g, CTX, x, "a")
            self.assertTrue(out["stop_required"])
            self.assertEqual(out["simulation"]["screen_intent"], "STOP")

    def test_expiry(self):
        a = record(self.g, CTX, row(), "a")
        b = record(self.g, CTX, row(2), "b")
        self.assertTrue(b["simulation"]["held"])
        self.assertEqual(b["simulation"]["source_seq"], 1)
        self.assertEqual(a["decision_expires"], b["decision_expires"])
        c = record(self.g, CTX, row(), "a", True)
        self.assertEqual(c["consume_ms"], 200)
        self.assertIsNone(c["simulation"]["contact_s_m"])
        self.assertFalse(c["usable"])
        self.assertNotEqual(c["decision_id"], a["decision_id"])
        self.assertEqual(c["result_entry_id"], a["result_entry_id"])

    def test_conflicts(self):
        for field, value in [
            ("instance_id", "stale"),
            ("mode", "ONLINE"),
            ("approved", True),
            ("seq", 1),
        ]:
            data = encode({**row(0), field: value})
            with self.assertRaises(ValueError):
                list(decisions(CTX, LINE, [(b"1-0", {b"payload": data})], data))
        with self.assertRaises(ValueError):
            list(decisions(CTX, LINE, [(b"1-0", {b"payload": b"bad"})], encode(row(0))))
        for p in (
            "0001",
            "/tmp/0001",
            "/dev/shm/trial29/0011",
            "/dev/shm/trial29/../0001",
        ):
            with self.assertRaises(ValueError):
                domain(p)

    def test_replay(self):
        data = [encode(row(i, age=2)) for i in range(1800)]
        lines = b"\n".join(data) + b"\n"
        rows = [(str(i).encode(), {b"payload": b}) for i, b in enumerate(data)]
        items = list(decisions(CTX, LINE, rows, lines))
        blobs, stream = outputs(CTX, items, lines)
        self.assertEqual(len(stream), 2699)
        self.assertEqual(len(blobs["decisions.jsonl"].splitlines()), 1800)
        self.assertEqual(len({i["decision_id"] for i in items}), 2699)
        self.assertFalse(
            any(
                i["usable"] or i["allowed"] or i["distance_raw_m"] is not None
                for i in items
            )
        )
        self.assertTrue(all(i["consume_ms"] < i["decision_expires"] for i in items))

        class Existing:
            def exists(self, *args):
                return True

            def xrange(self, *args):
                return [(None, {b"json": b}) for b in stream]

            def get(self, *args):
                return stream[-1]

            def multi(self):
                pass

            def ping(self):
                pass

            def execute(self):
                pass

        publish(Existing(), "s", "c", stream)
        with self.assertRaises(ValueError):
            publish(Existing(), "s", "c", [b"conflict"])


if __name__ == "__main__":
    unittest.main()
