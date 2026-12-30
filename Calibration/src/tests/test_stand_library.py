"""The scene inventory is fixed to the current PEK asset. Test all layouts in image space."""

import copy
import json
import unittest
from collections import Counter

import numpy as np

from algorithm.runtime.calibrate import fingerprint, library_path, lookup
from algorithm.runtime.vision import MatchFailure, solve
from management.build_scene_library import layout_id
from tests.test_calibration import MODEL, fixture


class StandLibraryTests(unittest.TestCase):
    def setUp(self):
        self.lib = json.loads(library_path().read_text())

    def test_inventory(self):
        stands = self.lib["stands"]
        self.assertEqual(len(stands), 397)
        self.assertEqual(len({s["face"] for s in stands.values()}), len(stands))
        self.assertEqual(
            Counter(s["evidence"] for s in stands.values()),
            {"paired": 279, "trace": 96, "review": 22},
        )
        use = Counter(s["layout_id"] for s in stands.values())
        self.assertEqual(set(use), set(self.lib["layouts"]))
        sizes = Counter()
        for key, layout in self.lib["layouts"].items():
            self.assertEqual(layout_id(layout), key)
            sizes[len(layout["stop_lines"])] += use[key]
        self.assertEqual(sizes, {1: 85, 2: 117, 3: 28, 4: 12, 5: 1, 6: 154})
        self.assertEqual(len(use), 11)
        with self.assertRaisesRegex(ValueError, "stand ID"):
            lookup()
        self.assertEqual(lookup("w113")["stop_lines"][0]["aircraft"], "")
        self.assertIn("A300", lookup("W113")["stop_lines"][2]["aircraft"])
        self.assertNotIn("A380", lookup("G358")["stop_lines"][1]["aircraft"])
        self.assertIn("A380", lookup("G336")["stop_lines"][1]["aircraft"])
        self.assertNotIn("A380", lookup("G360")["stop_lines"][1]["aircraft"])
        self.assertEqual(lookup("G464")["stop_lines"][2]["aircraft"], "")

    def test_airport_isolation(self):
        self.assertEqual(lookup("105")["stand"], "G105")
        self.assertEqual(lookup("105", airport="ZHEC")["stations_m"][1], 1.956)
        self.assertEqual(lookup("216l", airport="ZHEC")["stand"], "216L")
        self.assertNotEqual(fingerprint(), fingerprint("ZHEC"))
        for airport, gate in [("ZHEC", "G105"), ("ZBAA", "216L"), ("../ZHEC", "105")]:
            with self.assertRaises(ValueError):
                lookup(gate, airport=airport)
        for airport, count, layouts, lines in [
            ("ZBAA", 397, 11, 1380),
            ("ZHEC", 151, 20, 523),
        ]:
            db = json.loads(library_path(airport).read_text())
            self.assertEqual(len(db["stands"]), count)
            self.assertEqual(len(db["layouts"]), layouts)
            total = 0
            for gate, record in db["stands"].items():
                model = lookup(gate, airport=airport)
                self.assertEqual(model["stand"], gate)
                self.assertEqual(model["layout_id"], record["layout_id"])
                total += len(model["stop_lines"])
            self.assertEqual(total, lines)

    def test_every_layout_synthetic(self):
        examples = {s["layout_id"]: k for k, s in self.lib["stands"].items()}
        for lid, gate in examples.items():
            with self.subTest(gate=gate):
                model = {**MODEL, **lookup(gate)}
                self.assertEqual(lid, model["layout_id"])
                im, _, _ = fixture(-46, 1.0, 88.6, model=model)
                result = solve(model, im)
                self.assertEqual(result["match"]["status"], "matched")
                self.assertEqual(result["match"]["scope"], "stop_count_only")
                self.assertEqual(result["match"]["extra_stops"], [])
                self.assertFalse(result["match"]["stand_identity_verified"])
                self.assertEqual(result["detected_count"], len(model["stop_lines"]))
                self.assertEqual(len(result["markings"]), len(model["stop_lines"]) + 1)

    def test_missing_short_bar(self):
        model = {**MODEL, **lookup("G360")}
        im, _, _ = fixture(-46, 1.0, 88.6, model=model, omit=2)
        with self.assertRaisesRegex(MatchFailure, "检出 1 条，模板 2 条"):
            solve(model, im)

    def test_different_counts_rejected(self):
        gates = ["G251", "G360", "G205", "W113", "G105", "G336"]
        for actual in gates:
            img, _, _ = fixture(-46, 1.0, 88.6, model=lookup(actual))
            for declared in gates:
                if actual == declared:
                    continue
                with self.subTest(actual=actual, declared=declared):
                    with self.assertRaises(MatchFailure) as ctx:
                        solve({**MODEL, **lookup(declared)}, img)
                    diag = ctx.exception.diagnostics
                    key = (
                        "extra_stops"
                        if gates.index(actual) > gates.index(declared)
                        else "missing_ids"
                    )
                    self.assertTrue(diag[key])

    def test_non_template_extra(self):
        for pos, lo, hi in [(14.4, 0, 1.52), (6.4, -1.52, 0), (3.6, 0, 1.52)]:
            with self.subTest(pos=pos):
                im, _, _ = fixture(-46, 1.0, 88.6, extra=[(pos, lo, hi)])
                with self.assertRaises(MatchFailure) as ctx:
                    solve(MODEL, im)
                self.assertTrue(ctx.exception.diagnostics["extra_stops"])

    def test_opposite_arms_are_one_station(self):
        img, _, _ = fixture(-46, 1.0, 88.6, extra=[(5.05, -1.52, 0)])
        result = solve(MODEL, img)
        self.assertEqual(result["match"]["observed_count"], 6)
        self.assertEqual(sorted(result["match"]["observations"][2]["sides"]), [-1, 1])

    def test_template_position_and_length_do_not_affect_pose(self):
        img, _, _ = fixture(-46, 1.0, 88.6)
        base = solve(MODEL, img)
        altered = copy.deepcopy(MODEL)
        stations = [0, 1, 3.3, 4.5, 13, 21]
        for row, x in zip(altered["stop_lines"], stations, strict=True):
            row.update(x_m=x, y_range_m=[-0.33, 0.6])
        altered.update(stations_m=stations, widths_m=[0.93] * 6)
        changed = solve(altered, img)
        self.assertEqual(base["match"], changed["match"])
        np.testing.assert_array_equal(
            base["T_stand_from_lidar"], changed["T_stand_from_lidar"]
        )
        self.assertEqual(
            [r["x_m"] for r in base["stop_lines"]],
            [r["x_m"] for r in changed["stop_lines"]],
        )
        self.assertNotEqual(changed["stop_lines"][1]["x_m"], stations[1])
