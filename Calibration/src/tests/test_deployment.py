"""Check the portable five-file estimator outside the repository."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from algorithm.runtime.calibrate import (
    ROOT,
    RUNTIME_FILES,
    deployment_files,
    fingerprint,
    input_airport,
)
from management.manual_presets import AIRPORTS, directory
from tests import package
from tests.paths import OUTPUT_DIR, PROJECT_DIR, RUNTIME_DIR, STAND_LIBRARY, VIDEO_FLEET


class DeploymentTests(unittest.TestCase):
    def deploy(self, base, airport="ZBAA"):
        for src in deployment_files(airport):
            dest = base / src.relative_to(PROJECT_DIR)
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(src, dest)

    def test_release_paths(self):
        for name in package.code:
            with self.subTest(file=name):
                self.assertTrue((PROJECT_DIR / name).is_file())
        self.assertEqual(
            {name for name in package.code if name.startswith("algorithm/runtime/")},
            {f"algorithm/runtime/{name}" for name in RUNTIME_FILES},
        )

    def test_layout_and_airport_sources(self):
        self.assertEqual(OUTPUT_DIR, PROJECT_DIR / "output")
        self.assertEqual(ROOT, RUNTIME_DIR)
        self.assertEqual(ROOT, PROJECT_DIR / "algorithm/runtime")
        for airport in AIRPORTS:
            library = directory(airport) / "stand_library.json"
            self.assertEqual(library, deployment_files(airport)[-1])
            self.assertTrue(library.is_relative_to(PROJECT_DIR / "management/airports"))
            if airport == "ZBAA":
                self.assertEqual(library, STAND_LIBRARY)

    def test_field_bundle_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            with patch.object(package, "OUTPUT_DIR", output):
                package.field_package()
            with ZipFile(output / "dist/VDGS-field-calibration.zip") as archive:
                names = [Path(n).relative_to("Calibration") for n in archive.namelist()]
                self.assertEqual(
                    {p.parts[0] for p in names if len(p.parts) > 1},
                    {"algorithm", "management", "tests", "output"},
                )
                self.assertEqual(
                    [str(p) for p in names if p.parts[0] == "output"],
                    ["output/README.md"],
                )
                for airport in AIRPORTS:
                    for path in deployment_files(airport):
                        self.assertIn(path.relative_to(PROJECT_DIR), names)

    def test_airport_inference_and_mismatch(self):
        self.assertEqual(input_airport("samples/input.mp4"), "ZBAA")
        self.assertEqual(input_airport("ZHEC/Cal/batch/01/rgb.mp4"), "ZHEC")
        with self.assertRaisesRegex(ValueError, "belongs to ZHEC"):
            input_airport("ZHEC/Cal/batch", "ZBAA")

    def test_standalone_huahu_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.deploy(base, "ZHEC")
            (base / "ZHEC/Cal/batch/01").mkdir(parents=True)
            command = [
                sys.executable,
                "-E",
                "-B",
                "algorithm/runtime/calibrate.py",
                "--fleet",
                "ZHEC/Cal/batch",
                "--stand",
                "105",
                "--output",
                "out",
            ]
            proc = subprocess.run(
                command, cwd=base, capture_output=True, text=True, check=False
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            run = json.loads((base / "out/run.json").read_text())
            self.assertEqual(run["airport"], "ZHEC")
            self.assertEqual(run["algorithm_sha256"], fingerprint("ZHEC"))
            self.assertIn("Cannot open", run["errors"]["01"])
            proc = subprocess.run(
                command + ["--airport", "ZBAA"],
                cwd=base,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertIn("belongs to ZHEC", proc.stderr)

    def test_standalone_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            app = work / "standalone"
            app.mkdir()
            self.deploy(app)

            # Exercise both the portable CLI and its error report without any test assets.
            (work / "videos" / "missing").mkdir(parents=True)
            command = [
                sys.executable,
                "-E",
                "-B",
                str(app / "algorithm/runtime/calibrate.py"),
                "--fleet",
                "videos",
                "--stand",
                "G336",
                "--output",
                "out",
            ]
            proc = subprocess.run(
                command, cwd=work, capture_output=True, text=True, check=False
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads((work / "out/run.json").read_text())
            self.assertEqual(report["algorithm_sha256"], fingerprint())
            self.assertEqual(report["total"], 1)
            self.assertEqual(list(report["errors"]), ["missing"])
            self.assertIn("Cannot open", report["errors"]["missing"])
            self.assertFalse((work / "out/missing/extrinsics.json").exists())

    def test_standalone_video(self):
        sample = VIDEO_FLEET / "01/rgb.mp4"
        if not sample.is_file():
            self.skipTest("Local RGB sample not present")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.deploy(work)
            subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-B",
                    str(work / "algorithm/runtime/calibrate.py"),
                    "--video",
                    str(sample),
                    "--stand",
                    "G336",
                    "--output",
                    "pose.json",
                ],
                cwd=work,
                capture_output=True,
                text=True,
                check=True,
            )
            pose = json.loads((work / "pose.json").read_text())
            self.assertEqual(pose["algorithm_sha256"], fingerprint())
            self.assertEqual(pose["stand"], "G336")
            self.assertEqual(pose["detected_count"], 6)
            self.assertEqual(pose["review"]["file"], "pose.review.png")
            self.assertTrue((work / "pose.review.png").is_file())
            self.assertEqual(pose["review"]["original_file"], "pose.frame.png")
            self.assertTrue((work / "pose.frame.png").is_file())
            self.assertEqual(len(pose["review"]["pixels"]["fit"]), 7)

    def test_mismatched_gate_has_diagnostics_only(self):
        sample = VIDEO_FLEET / "01/rgb.mp4"
        if not sample.is_file():
            self.skipTest("Fleet30 RGB sample not present")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            folder = work / "videos" / "01"
            folder.mkdir(parents=True)
            (folder / "rgb.mp4").symlink_to(sample.resolve())
            mapping = work / "mapping.json"
            mapping.write_text(json.dumps({"01": "G360"}))
            base = [sys.executable, "-B", str(ROOT / "calibrate.py")]
            commands = [
                (
                    [
                        "--video",
                        str(sample.resolve()),
                        "--stand",
                        "G360",
                        "--output",
                        "pose.json",
                    ],
                    "pose.json",
                    "pose.match_failed.json",
                ),
                (
                    [
                        "--fleet",
                        "videos",
                        "--stand-map",
                        "mapping.json",
                        "--output",
                        "out",
                    ],
                    "out/01/extrinsics.json",
                    "out/01/match_failed.json",
                ),
            ]
            for args, pose, report in commands:
                with self.subTest(pose=pose):
                    proc = subprocess.run(
                        base + args,
                        cwd=work,
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    self.assertNotEqual(0, proc.returncode)
                    self.assertIn("匹配失败", proc.stderr)
                    self.assertFalse((work / pose).exists())
                    failure = json.loads((work / report).read_text())
                    self.assertEqual(failure["status"], "match_failed")
                    self.assertEqual(failure["stand"], "G360")
                    self.assertGreater(len(failure["match"]["extra_stops"]), 0)
                    self.assertNotIn("T_stand_from_lidar", json.dumps(failure))
                    image = work / (
                        "pose.review.png"
                        if pose == "pose.json"
                        else "out/01/review.png"
                    )
                    self.assertTrue(image.is_file())
                    expected = "pose.frame.png" if pose == "pose.json" else "frame.png"
                    self.assertEqual(failure["review"]["original_file"], expected)
                    self.assertTrue(image.with_name(expected).is_file())
                    self.assertEqual(image.name, failure["review"]["file"])
                    self.assertTrue(failure["review"]["pixels"]["extra_uv"])
                    self.assertNotIn("fit", failure["review"]["pixels"])
