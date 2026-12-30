"""Boundary checks for calibration, management and verification; no capture, videos or GT required."""

import ast
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from algorithm import automatic
from algorithm.common import digest
from algorithm.pose import PROFILE
from algorithm.result import make_result, rgb_camera
from algorithm.runtime import calibrate, vision
from management.__main__ import describe
from tests.validation.__main__ import main as validate
from tests.validation.check import check_product, read, verify_files

ROOT = Path(__file__).resolve().parents[1]


def inputs(manual):
    model = calibrate.lookup("346", airport="ZHEC")
    T = vision.B.copy()
    T[:3, 3] = [-32.0, -1.0, 5.0]
    observed = [0.0, 4.0, 7.0]
    pose = {
        "stand": "346",
        "airport": "ZHEC",
        "layout_id": model["layout_id"],
        "algorithm_sha256": "a" * 64,
        "T_stand_from_lidar": T.tolist(),
        "T_lidar_from_stand": np.linalg.inv(T).tolist(),
        "T_camera_from_lidar": vision.T.tolist(),
        "T_stand_from_camera": (T @ np.linalg.inv(vision.T)).tolist(),
        "constraints": {"level_mount": True},
        "match": {
            "expected_count": 3,
            "observed_count": 3,
            "scope": "stop_count_only",
            "status": "matched",
            "stand_identity_verified": False,
        },
    }
    if manual:
        pose["match"]["visual"] = {"observations": [{"x_m": x} for x in observed]}
    else:
        pose["stop_lines"] = [{"measured_x_m": x} for x in observed]
    return pose, model


def product(manual):
    pose, model = inputs(manual)
    if manual:
        ground = {"normal": [0, 0, 1], "height_m": 5.0, "tilt_deg": 0.0}
        return make_result(pose, model, read(PROFILE), mode="manual", ground=ground)
    return make_result(pose, model, rgb_camera(), mode="auto")


class ModuleTests(unittest.TestCase):
    def test_shared_contract(self):
        a, b = product(False), product(True)
        self.assertEqual(set(a), set(b))
        self.assertEqual(set(a["camera"]), set(b["camera"]))
        for doc in (a, b):
            self.assertFalse(doc["approved"])
            self.assertEqual(check_product(doc)["stop_count"], 3)
            self.assertEqual(doc["stand_line"]["observed_x_m"], [0.0, 4.0, 7.0])
            self.assertNotEqual(doc["stand_line"]["template_stops"][1]["x_m"], 4.0)
        self.assertEqual(a["camera"]["K"][0][2], 639.5)
        self.assertEqual(a["camera"]["K"][1][2], 359.5)
        self.assertEqual(b["camera"]["K"], read(PROFILE)["K"])
        self.assertEqual(b["camera"]["distortion"], read(PROFILE)["distortion"])

    def test_invalid_product(self):
        base = product(True)
        for name in (
            "T_lidar_from_camera",
            "T_camera_from_stand",
            "T_stand_from_lidar",
            "T_lidar_from_stand",
        ):
            doc = copy.deepcopy(base)
            doc[name][0][3] += 1.0
            with self.assertRaises(ValueError):
                check_product(doc)
        for key, value in [("approved", True), ("translation_unit", "mm")]:
            with self.assertRaises(ValueError):
                check_product({**base, key: value})
        with self.assertRaises(ValueError):
            check_product(dict(base, match=dict(base["match"], observed_count=4)))
        with self.assertRaises(ValueError):
            check_product(dict(base, camera=dict(base["camera"], distortion=[0] * 4)))
        pose, model = inputs(False)
        pose["match"]["status"] = "match_failed"
        with self.assertRaises(ValueError):
            make_result(pose, model, rgb_camera(), mode="auto")

    def test_standalone_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "calibration.json"
            calibrate.write_json(src, product(True))
            stamp = digest(src)
            self.assertEqual(
                validate(
                    ["--calibration", str(src), "--output", str(root / "inspect")]
                ),
                0,
            )
            self.assertEqual(digest(src), stamp)
            summary = read(root / "inspect/validation.json")
            self.assertFalse(summary["approved"])
            self.assertEqual(summary["scope"], "product_only")
            with self.assertRaises(SystemExit):
                validate(["--run", str(root), "--output", str(root / "overlap")])
            self.assertFalse((root / "overlap").exists())

    def test_failure_and_modified_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def reject(*args, review_path, **kw):
                review_path.write_bytes(b"diagnostics")
                review_path.with_name("frame.png").write_bytes(b"source")
                raise vision.MatchFailure("wrong count", observed_count=2)

            with patch.object(calibrate, "estimate", side_effect=reject):
                code = automatic.solve(root / "dummy.mp4", "346", "ZHEC", root / "run")
            self.assertEqual(code, 3)
            for name in ("calibration.json", "extrinsics.json"):
                self.assertFalse((root / "run" / name).exists())
            run = read(root / "run/run.json")
            self.assertIsNone(verify_files(root / "run", run))
            (root / "run/frame.png").write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_files(root / "run", run)

    def test_local_management(self):
        self.assertEqual(describe("ZHEC", "346")["stop_count"], 3)
        self.assertEqual(describe("ZBAA", "105")["stand"], "G105")
        with self.assertRaises(ValueError):
            describe("ZHEC", "G105")

    def test_algorithm_dependency_boundary(self):
        for path in (ROOT / "algorithm").rglob("*.py"):
            imports = set()
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom) and node.module:
                    imports.add(node.module.split(".")[0])
                if isinstance(node, ast.Import):
                    imports.update(a.name.split(".")[0] for a in node.names)
            self.assertFalse(
                imports & {"tests", "validation", "management", "field"}, path
            )
