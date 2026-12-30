"""Known-pose synthetic geometry, corruption guards and native field invariants."""

import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

from algorithm.cameras.undistort import Rectifier
from algorithm.runtime import calibrate, vision
from tests.field.calibrate import transform
from tests.field.ground import consensus, plane_check, scan_fit
from tests.field.lidar import HEADER, OT128, RECORD, Sweep, sweeps
from tests.field.pose import (
    PROFILE,
    annotation_inputs,
    check_template,
    checked_layout,
    homography,
    solve,
)
from tests.field.review import projection_document


def capture_bytes(begin=0, count=3600):
    # Nominal single 100 ms dual-return rotation. Include sequence rollover.
    buf = np.zeros((count, RECORD), dtype="u1")
    ix = np.arange(begin, begin + count)

    def put(offset, items, width=2):
        buf[:, offset : offset + width].view(f"<u{width}")[:, 0] = items

    put(0, 1700000000, 4)
    put(4, ix * 100000 // 3600, 4)
    put(8, 903, 4)
    put(12, 903, 4)
    buf[:, 28:31] = [8, 0, 69]
    buf[:, 39] = 17
    buf[:, 54:56] = [3, 101]
    buf[:, 58:70] = HEADER
    put(70, ix * 10)
    put(456, ix * 10)
    buf[:, 58 + 815] = (ix % 4) * 80
    buf[:, 58 + 817] = 57
    put(58 + 818, 600)
    put(58 + 831, (ix + 2**32 - 120) % 2**32, 4)
    return buf


def save_pcap(path, buf):
    header = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 262144, 1)
    path.write_bytes(header + buf.tobytes())


class RealPackets(unittest.TestCase):
    def test_dual_ranges_per_channel(self):
        q = capture_bytes(count=1)[:, 58:]
        # State 0, channels 3 and 4 have a defined firing time. Two echoes
        # coincide for channel 3. Channel 4 has two different ranges.
        for base in (14, 400):
            q[0, base + 6 : base + 9] = [250, 0, 10]
            q[0, base + 9 : base + 12] = [125 if base == 14 else 250, 0, 22]
        pts = OT128().decode(Sweep(0, np.array([0]), q))
        self.assertEqual(pts.shape, (3, 4))
        np.testing.assert_allclose(
            np.linalg.norm(pts[:, :3], axis=1), [1, 0.5, 1], atol=1e-6
        )
        np.testing.assert_array_equal(pts[:, 3], [10, 22, 22])
        self.assertAlmostEqual(float(pts[0, 2]), np.sin(np.deg2rad(11.758)), places=6)
        self.assertGreater(float(pts[0, 1]), 0.9)

    def test_segment_join_and_half_open_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            data = capture_bytes()
            files = []
            for idx, rows in enumerate([data[:1600], data[1600:]]):
                p = d / f"s{idx}.pcap"
                save_pcap(p, rows)
                files.append([p.name, p.stat().st_size])
            (d / "acquisition.json").write_text(
                json.dumps({"start_utc": "2023-11-14T22:13:20+00:00", "files": files})
            )
            report = {}
            result = list(sweeps(d, 0, 100000, report))
            self.assertEqual(report["packets"], 3600)
            self.assertEqual(len(result), 1)
            np.testing.assert_array_equal(result[0].payload, data[:, 58:])
            with self.assertRaises(ValueError):
                list(sweeps(d, 0, 200000, {}))

    def test_gap_size_and_mode_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "input.pcap"
            for col in (831, 817, 12, 816):
                data = capture_bytes()
                data[10, 58 + col] ^= 1
                save_pcap(p, data)
                with self.assertRaises(ValueError):
                    list(sweeps(p, 0, 100000, {}))
            p.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                list(sweeps(p, 0, 100000, {}))


class FieldGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lens = Rectifier(PROFILE, stream="short", size=(4096, 3000))
        cls.T = np.eye(4)
        cls.T[:3, :3] = (
            cv.Rodrigues(np.array([0.01, -0.025, 0.08]))[0] @ vision.B[:3, :3]
        )
        cls.T[:3, 3] = [-31.5, -1.7, 4.3]
        cls.model = calibrate.lookup("346", airport="ZHEC")
        cls.g = {"normal": cls.T[2, :3].tolist(), "height_m": cls.T[2, 3]}
        cls.scene = np.array(
            [[0.0, 0.0, 0.0], [23.0, 0.0, 0.0], [0.0, 0.654, 0.0], [0.0, -0.662, 0.0]]
        )
        cam = vision.T @ np.linalg.inv(cls.T)
        xyz = cls.scene @ cam[:3, :3].T + cam[:3, 3]
        pixels = cv.projectPoints(
            xyz, np.zeros(3), np.zeros(3), cls.lens.K, cls.lens.D
        )[0]
        cls.pts = dict(zip("OXAB", pixels.reshape(-1, 2).tolist(), strict=True))

    def test_six_dof_recovery_from_raw_clicks(self):
        pose = solve(self.pts, self.lens, self.g, vision.T)
        np.testing.assert_allclose(pose["T_stand_from_lidar"], self.T, atol=1e-6)
        np.testing.assert_allclose(
            np.array(pose["T_stand_from_camera"]) @ vision.T, self.T, atol=1e-6
        )
        points = np.c_[self.scene, np.ones(4)].astype("f")
        np.testing.assert_allclose(
            transform(transform(points, self.T), np.linalg.inv(self.T)),
            points,
            atol=2e-6,
        )
        pose.update(
            algorithm_sha256="test",
            match={
                "reasons": [],
                "observed_count": 0,
                "expected_count": 3,
                "scope": "stop_count_only",
            },
        )
        out = projection_document({"points_px": self.pts}, self.lens, self.model, pose)
        np.testing.assert_allclose(
            out["projection"]["axis"], [self.pts["O"], self.pts["X"]], atol=1e-4
        )

    def test_ground_robustness_and_spread(self):
        rng = np.random.default_rng(42)
        x, y = rng.uniform([-15, -38], [15, -11], size=(4000, 2)).T
        z = 0.03 * x + 0.01 * y - 7.25
        z[:800] += rng.uniform(0.4, 4, 800)
        p = np.c_[x, y, z]
        scan = scan_fit(p)
        self.assertAlmostEqual(scan["height_m"], 7.25 / np.sqrt(1.001), places=6)
        self.assertAlmostEqual(
            plane_check([p])["fitted_mount_height_m"], scan["height_m"], places=6
        )
        self.assertAlmostEqual(consensus([scan] * 3)["height_m"], scan["height_m"])
        with self.assertRaises(ValueError):
            consensus([scan, scan, {**scan, "height_m": 7.6}])
        with self.assertRaises(ValueError):
            scan_fit(p[:5])

    def test_bad_clicks_and_occlusion(self):
        for key, point in [
            ("X", self.pts["O"]),
            ("X", [100.0, 100.0]),
            ("B", self.pts["A"]),
        ]:
            with self.assertRaises(ValueError):
                solve({**self.pts, key: point}, self.lens, self.g, vision.T)
        pose = solve({**self.pts, "A": None}, self.lens, self.g, vision.T)
        self.assertNotIn("A", pose["points_stand_m"])
        bad = check_template(
            pose, self.lens, self.model, np.zeros((3000, 4096, 3), np.uint8)
        )
        self.assertEqual(bad["status"], "match_failed")
        self.assertEqual(bad["observed_count"], 0)
        self.assertIn("检出 0 条", bad["reasons"][0])

    def test_count_only_preserves_pose(self):
        pose = solve(self.pts, self.lens, self.g, vision.T)
        H = homography(pose, self.lens.K)
        rect = np.full((3000, 4096, 3), 40, np.uint8)

        def paint(a, b, c, d):
            xy = np.array([[[a, c], [b, c], [b, d], [a, d]]], float)
            pts = np.rint(cv.perspectiveTransform(xy, H)[0]).astype("i")
            cv.fillConvexPoly(rect, pts, (20, 205, 240))

        paint(0, 30, -0.075, 0.075)
        for row in self.model["stop_lines"]:
            x = row["x_m"]
            paint(x - 0.08, x + 0.08, *row["y_range_m"])
        before = copy.deepcopy(pose)
        accepted = check_template(pose, self.lens, self.model, rect)
        self.assertEqual(accepted["status"], "matched", accepted)
        self.assertEqual(pose, before)
        saved = rect.copy()
        paint(5.0, 5.2, -1.2, 1.2)
        extra = check_template(pose, self.lens, self.model, rect)
        self.assertEqual(extra["status"], "match_failed")
        self.assertTrue(extra["visual"]["extra_stops"])
        rect = saved
        pose["points_stand_m"]["A"][1] += 1.0
        changed = check_template(pose, self.lens, self.model, rect)
        self.assertEqual(changed, accepted)
        pose = solve({**self.pts, "A": None, "B": None}, self.lens, self.g, vision.T)
        self.assertEqual(check_template(pose, self.lens, self.model, rect), accepted)

    def test_independent_dark_and_bright_bars(self):
        pose = solve(self.pts, self.lens, self.g, vision.T)
        H = homography(pose, self.lens.K)
        for spans, color in [
            ([0.5, 1.5, 0.7], (10, 225, 240)),
            ([1.3, 0.55, 1.1], (25, 70, 90)),
        ]:
            with self.subTest(color=color):
                rect = np.full((3000, 4096, 3), 120, np.uint8)
                locations = [0.0, 4.2, 9.0]
                for x, length in zip(locations, spans, strict=True):
                    xy = np.array(
                        [
                            [
                                [x - 0.1, -length],
                                [x + 0.1, -length],
                                [x + 0.1, length],
                                [x - 0.1, length],
                            ]
                        ]
                    )
                    poly = np.rint(cv.perspectiveTransform(xy, H)[0]).astype("i")
                    cv.fillConvexPoly(rect, poly, color)
                result = check_template(pose, self.lens, self.model, rect)
                self.assertEqual(result["status"], "matched", result)
                self.assertEqual(result["observed_count"], 3)
                np.testing.assert_allclose(
                    [v["x_m"] for v in result["visual"]["observations"]],
                    locations,
                    atol=0.12,
                )
                doc = projection_document(
                    {"points_px": self.pts},
                    self.lens,
                    self.model,
                    dict(pose, algorithm_sha256="test", match=result),
                )
                self.assertEqual(len(doc["projection"]["centers_px"]), 3)
                self.assertEqual(doc["projection"]["endpoint_residual_px"], {})
                changed = dict(self.model, stop_lines=self.model["stop_lines"][:2])
                bad = check_template(pose, self.lens, changed, rect)
                self.assertEqual(bad["status"], "match_failed")
                self.assertEqual(bad["observed_count"], 3)
                self.assertEqual(bad["expected_count"], 2)
                self.assertEqual(
                    bad["visual"]["observations"], result["visual"]["observations"]
                )

    def test_template_and_media_integrity(self):
        key = self.model["layout_id"]
        ann = {
            "airport": "ZHEC",
            "stand": "346",
            "schema": "vdgs.manual-annotation.v1",
            "status": "manual_review",
            "layout_id": key,
            "template": {
                "source": {"airport": "ZHEC"},
                "unit": "m",
                "layouts": {
                    key: {"stop_lines": copy.deepcopy(self.model["stop_lines"])}
                },
            },
            "source": {"size_bytes": 1, "sha256": "wrong"},
        }
        self.assertEqual(checked_layout(ann)["layout_id"], key)
        ann["template"]["layouts"][key]["stop_lines"][0]["x_m"] = 2.0
        with self.assertRaises(ValueError):
            checked_layout(ann)
        with tempfile.TemporaryDirectory() as td:
            anno = Path(td) / "anno.json"
            media = Path(td) / "raw.png"
            media.write_bytes(b"x")
            anno.write_text(json.dumps(ann))
            with self.assertRaisesRegex(ValueError, "hash"):
                annotation_inputs(anno, media, "ZHEC", "346", PROFILE, "short")
