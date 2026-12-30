"""Geometric consistency tests, not a measurement of physical lens accuracy."""

import json
import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

from algorithm.cameras.undistort import Rectifier

PROFILE = (
    Path(__file__).resolve().parents[1] / "algorithm/cameras" / "short_4096x3000.json"
)


class CameraProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = Rectifier(PROFILE, stream="short", size=(4096, 3000))

    def test_match_stream_and_dimensions(self):
        for stream, size in (("long", (4096, 3000)), ("short", (1280, 720))):
            with self.subTest(stream=stream, size=size), self.assertRaises(ValueError):
                Rectifier(PROFILE, stream=stream, size=size)
        with self.assertRaises(ValueError):
            self.model.frame(np.zeros((720, 1280), np.uint8))

    def test_reject_bad_coefficients(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            for field, value in (
                ("distortion", [0.0] * 4),
                ("distortion_order", ["k1"]),
                ("K", np.eye(2).tolist()),
            ):
                data = json.loads(PROFILE.read_text())
                data[field] = value
                path.write_text(json.dumps(data))
                with self.subTest(field=field), self.assertRaises(ValueError):
                    Rectifier(path, stream="short", size=(4096, 3000))

    def test_pixel_coordinates(self):
        m = self.model
        norm_xy = np.array(
            [[0.0, 0.0], [-0.53, -0.39], [0.53, 0.39], [0.4, -0.3], [-0.3, 0.2]]
        )
        xyz = np.column_stack((norm_xy, np.ones(len(norm_xy))))
        raw, _ = cv.projectPoints(xyz, np.zeros(3), np.zeros(3), m.K, m.D)
        ideal = (xyz @ m.K.T)[:, :2]
        np.testing.assert_allclose(
            m.points(raw.reshape(-1, 2)), ideal, rtol=0, atol=0.0001
        )

    def test_image_points_agree(self):
        m = self.model
        raw = np.zeros((3000, 4096), np.uint8)
        points = np.array([[250, 210], [3800, 2750], [3400, 300], [1659, 2263]])
        for p in points:
            cv.circle(raw, tuple(p), 5, 255, -1)
        frame = m.frame(raw)
        self.assertEqual(frame.shape, raw.shape)
        for x, y in m.points(points):
            a, b = int(x) - 10, int(y) - 10
            moments = cv.moments(frame[b : b + 21, a : a + 21])
            self.assertGreater(moments["m00"], 0)
            center = [
                a + moments["m10"] / moments["m00"],
                b + moments["m01"] / moments["m00"],
            ]
            np.testing.assert_allclose(center, [x, y], atol=0.12, rtol=0)
