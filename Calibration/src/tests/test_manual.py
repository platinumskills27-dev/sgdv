"""Cross-check the offline manual view against the deployed camera geometry."""

import json
import shutil
import subprocess
import unittest

import numpy as np

from algorithm.runtime import vision
from management.manual_presets import (
    AIRPORTS,
    MANUAL,
    ROOT,
    directory,
    outputs,
    snapshot,
)


class ManualToolsTests(unittest.TestCase):
    def test_airport_files_are_local(self):
        # A standalone estimator may omit the photographs. The full gallery
        # must keep its own images instead of relying on an external file tree.
        index = (ROOT / "management/airports/index.html").read_text()
        for airport in AIRPORTS:
            with self.subTest(airport=airport):
                folder = directory(airport)
                views = folder / "StandViews"
                self.assertIn(f'href="{airport}/Reg/StandLibrary/StandViews/"', index)
                for part in (
                    ROOT / "management/airports",
                    folder.parent.parent,
                    folder.parent,
                    folder,
                    views,
                ):
                    self.assertFalse(part.is_symlink(), part)
                for entry in folder.iterdir():
                    self.assertFalse(entry.is_symlink(), entry)
                if views.exists():
                    gates = json.loads((folder / "stand_library.json").read_text())[
                        "stands"
                    ]
                    expected = {gate + ".png" for gate in gates}
                    self.assertEqual({p.name for p in views.glob("*.png")}, expected)
                    for name in expected:
                        self.assertFalse((views / name).is_symlink(), name)
                        self.assertTrue((views / name).is_file(), name)

    def test_offline_snapshot(self):
        for airport in AIRPORTS:
            for name, content in outputs(airport):
                with self.subTest(airport=airport, name=name):
                    self.assertEqual((directory(airport) / name).read_text(), content)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_manual_projection(self):
        model = json.loads((ROOT / "algorithm/runtime/fleet30.json").read_text())
        h = vision.plane(model)

        def pixels(v):
            projected = np.c_[v, np.ones(len(v))] @ h.T
            return projected[:, :2] / projected[:, 2:] + model["origin_px"]

        ground = np.array([[f, y] for f in [20, 40, 50, 60, 100] for y in [-3, 0, 3]])
        rays = pixels(ground)
        cs, sn = np.cos(0.086), np.sin(0.086)
        origin = np.array([52, 1.5])
        axis, left = np.array([cs, sn]), np.array([-sn, cs])
        ends = pixels([origin - left * 1.52, origin + left * 1.52])
        inputs = {
            "xy": ground.tolist(),
            "pixels": rays.tolist(),
            "stops": [
                {"id": 1, "x_m": 0, "y_range_m": [-1.52, 1.52]},
                {"id": 2, "x_m": 5.5, "y_range_m": [0, 1.52]},
            ],
            "marks": {
                "O": pixels([origin])[0].tolist(),
                "X": pixels([origin + 30 * axis])[0].tolist(),
                "A": ends[1].tolist(),
                "B": ends[0].tolist(),
            },
        }
        js = """
const fs = require('node:fs');
function requireValue(ok, reason) { if(!ok) throw Error(reason); }
const d = JSON.parse(fs.readFileSync(0,'utf8'));
const result=projectLayout(d.marks,d.stops,1280,720);
const hidden=projectLayout({...d.marks, B:null},d.stops,1280,720);
const wrong=projectLayout(d.marks,d.stops,640,360);
console.log(JSON.stringify({xy:d.pixels.map(plane.ground), px:d.xy.map(plane.camera),
    result, hidden, wrong}));
"""
        script = snapshot() + (MANUAL / "project.js").read_text() + js
        result = json.loads(
            subprocess.check_output(
                ["node", "-e", script], input=json.dumps(inputs).encode()
            )
        )
        np.testing.assert_allclose(result["px"], rays, rtol=0, atol=1e-9)
        np.testing.assert_allclose(result["xy"], ground, rtol=0, atol=1e-9)
        self.assertEqual(set(result["hidden"]["endpoint_residual_px"]), {"A"})
        self.assertIn("issue", result["wrong"])
        self.assertNotIn("stops", result["wrong"])
        second = origin + axis * 5.5
        np.testing.assert_allclose(
            result["result"]["stops"][1]["ends"],
            pixels([second, second + left * 1.52]),
            atol=1e-9,
            rtol=0,
        )
        self.assertAlmostEqual(result["result"]["span_m"], 30)
        self.assertLess(max(result["result"]["endpoint_residual_px"].values()), 1e-9)
