"""RGB-only review images, including early rejects and partial observations."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np
from PIL import Image

from algorithm.runtime import calibrate, vision
from tests.test_calibration import MODEL, fixture


class ReviewTests(unittest.TestCase):
    def test_fit_and_raw_pixels_are_independent(self):
        image, _, _ = fixture(-47, 1.8, 92.4)
        trace = {}
        pose = vision.solve(MODEL, image, trace=trace)
        fit = calibrate.project_fit(MODEL, pose)
        self.assertEqual(len(trace["peaks"]), 6)
        np.testing.assert_allclose(fit[0]["uv"], pose["centerline_uv"], atol=5e-5)
        K = np.array(MODEL["K"])
        camera = np.linalg.inv(pose["T_stand_from_camera"])
        for peak, line, projected in zip(
            trace["peaks"], pose["stop_lines"], fit[1:], strict=True
        ):
            self.assertEqual(peak["id"], line["id"])
            for x, uv in [
                (line["measured_x_m"], peak["uv"]),
                (line["x_m"], projected["uv"]),
            ]:
                xyz = [[x, y, 0, 1] for y in line["y_range_m"]]
                p = np.asarray(xyz) @ camera[:3].T @ K.T
                np.testing.assert_allclose(
                    uv, p[:, :2] / p[:, 2:] - 0.5, atol=1e-5, rtol=0
                )

    def test_missing_bar_not_drawn(self):
        image, _, _ = fixture(-49, 0, 90, omit=4)
        trace = {}
        with self.assertRaises(vision.MatchFailure):
            vision.solve(MODEL, image, trace=trace)
        self.assertNotIn(4, [p["id"] for p in trace["peaks"]])
        self.assertNotIn("fit", trace)
        self.assertTrue(trace["axis_uv"])

    def test_review_is_a_real_frame_and_does_not_change_solve(self):
        # The median is distinct from the selected frame in the upper corner.
        roi, _, _ = fixture(-49, 0, 90)
        frames = np.zeros((3, 720, 1280, 3), dtype=np.uint8)
        frames[:, 312:570, 360:900] = roi
        frames[0, 312:570, 360:900] = 0
        frames[:, 0, 0, 0] = [10, 20, 30]
        hashes = [hashlib.sha256(f).hexdigest() for f in frames]

        def read(path, model, keys, *, full=False):
            return (frames if full else frames[:, 312:570, 360:900]), hashes

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(calibrate, "read_video", read),
        ):
            file = Path(tmp) / "sample.review.png"
            src = Path("video.mp4")
            a = calibrate.estimate(src, [1, 3, 5], stand="G336")
            b = calibrate.estimate(src, [1, 3, 5], stand="G336", review_path=file)
            review = b.pop("review")
            self.assertEqual(a, b)
            self.assertEqual(review["frame_index"], 3)
            self.assertEqual(review["frame_sha256"], hashes[1])
            self.assertEqual(
                review["png_sha256"], hashlib.sha256(file.read_bytes()).hexdigest()
            )
            self.assertEqual(review["original_file"], "sample.frame.png")
            original = file.parent / review["original_file"]
            self.assertEqual(
                review["original_png_sha256"],
                hashlib.sha256(original.read_bytes()).hexdigest(),
            )
            np.testing.assert_array_equal(
                cv.imread(str(original), cv.IMREAD_UNCHANGED), frames[1]
            )
            with Image.open(file) as im:
                self.assertEqual(im.size, (1920, 1320))
                self.assertEqual(im.getpixel((0, 80)), (0, 0, 20))
            file.unlink()
            with self.assertRaises(ValueError):
                calibrate.estimate(src, [1, 3, 5], stand="G336", review_path=file)

    def test_pair_creation_failure_keeps_existing_files(self):
        frames = np.full((3, 720, 1280, 3), 100, dtype=np.uint8)
        hashes = [hashlib.sha256(f).hexdigest() for f in frames]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(calibrate, "read_video", return_value=(frames, hashes)),
            patch("PIL.Image.Image.save", side_effect=OSError("full")),
        ):
            path = Path(tmp) / "review.png"
            with self.assertRaisesRegex(OSError, "full"):
                calibrate.estimate(
                    Path("blank.mp4"), [0, 1, 2], stand="G336", review_path=path
                )
            self.assertEqual(list(path.parent.iterdir()), [])
            other = path.with_name("frame.png")
            other.write_bytes(b"previous")
            with self.assertRaises(ValueError):
                calibrate.estimate(
                    Path("blank.mp4"), [0, 1, 2], stand="G336", review_path=path
                )
            self.assertEqual(other.read_bytes(), b"previous")
            self.assertFalse(path.exists())

    def test_blank_reject_has_no_inferred_geometry(self):
        frames = np.full((3, 720, 1280, 3), 100, dtype=np.uint8)
        hashes = [hashlib.sha256(f).hexdigest() for f in frames]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(calibrate, "read_video", return_value=(frames, hashes)),
        ):
            file = Path(tmp) / "review.png"
            with self.assertRaises(vision.MatchFailure) as ctx:
                calibrate.estimate(
                    Path("blank.mp4"), [0, 1, 2], stand="G336", review_path=file
                )
            failed = Path(tmp) / "failure.json"
            calibrate.write_failure(failed, "G336", ctx.exception)
            obj = json.loads(failed.read_text())
            self.assertEqual(obj["review"]["pixels"], {})
            self.assertEqual(obj["review"]["original_file"], "frame.png")
            np.testing.assert_array_equal(
                cv.imread(str(file.with_name("frame.png"))), frames[0]
            )
            self.assertNotIn("T_stand", failed.read_text())
            self.assertTrue(np.all(cv.imread(str(file))[80:800, :1280] == 100))
