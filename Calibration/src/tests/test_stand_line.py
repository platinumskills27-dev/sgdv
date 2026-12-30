"""S-frame stop attributes, measurement provenance, and legacy conversion."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from algorithm.common import digest
from algorithm.contract import check_product
from algorithm.redis_output import FIELD, load_result
from algorithm.result import LINE_SCHEMA, build_stand_line, finish, make_result
from algorithm.runtime.calibrate import write_json
from algorithm.upgrade import upgrade
from tests.test_modules import PROFILE, inputs, product, read
from tests.test_redis_output import fixture, receipt
from tests.validation.__main__ import main as validate


class StandLineTests(unittest.TestCase):
    def test_auto_frame_and_manual_peak_do_not_share_a_forced_zero(self):
        auto = product(False)["stand_line"]
        pose, model = inputs(True)
        pose["match"]["visual"]["observations"][0]["x_m"] = 0.01849
        ground = {"normal": [0, 0, 1], "height_m": 5.0, "tilt_deg": 0.0}
        doc = make_result(pose, model, read(PROFILE), mode="manual", ground=ground)
        check_product(doc)
        line = doc["stand_line"]
        self.assertEqual(line["schema"], LINE_SCHEMA)
        self.assertEqual(line["frame_id"], "S")
        self.assertEqual(line["frame_ref"], auto["frame_ref"])
        self.assertEqual(line["origin_source"], "marked_O")
        self.assertEqual(auto["origin_source"], "first_image_peak")
        self.assertEqual(auto["stops"][0]["observed_center_s_m"], [0, 0, 0])
        self.assertEqual(line["stops"][0]["observed_center_s_m"], [0.01849, 0, 0])
        ref = line["frame_ref"]
        self.assertEqual(ref["origin"], "FIRST_STOP_CENTERLINE_INTERSECTION")
        self.assertEqual(ref["origin_stop_id"], 1)
        self.assertEqual(
            [ref[k + "_axis"] for k in "xyz"],
            ["OUTBOUND", "LEFT_FACING_OUTBOUND", "UP"],
        )
        self.assertFalse(line["approved"])
        self.assertFalse(line["stand_identity_verified"])
        self.assertEqual(line["association"], "ascending_x_order")
        self.assertEqual(line["match_scope"], "stop_count_only")
        for stop, row, obs in zip(
            line["stops"], line["template_stops"], line["observed_x_m"], strict=True
        ):
            self.assertEqual(stop["stop_id"], row["id"])
            self.assertEqual(stop["status"], "candidate")
            self.assertEqual(stop["template_center_s_m"], [row["x_m"], 0, 0])
            self.assertEqual(stop["observed_center_s_m"], [obs, 0, 0])
            self.assertEqual(stop["observed_minus_template_x_m"], obs - row["x_m"])
            self.assertEqual(
                stop["template_endpoints_s_m"],
                [[row["x_m"], y, 0] for y in row["y_range_m"]],
            )

    def test_template_only_preserves_unknowns_and_label_groups(self):
        rows = [
            {"id": 1, "aircraft": "", "x_m": 0.0, "y_range_m": [-1, 1]},
            {
                "id": 2,
                "aircraft": "B737-700/800/900 A320",
                "x_m": 3.0,
                "y_range_m": [0, 2],
            },
        ]
        template = build_stand_line("ZHEC", "346", "layout", rows)
        self.assertIsNone(template["observed_x_m"])
        self.assertIsNone(template["match_scope"])
        first, second = template["stops"]
        self.assertEqual(first["aircraft"], "")
        self.assertFalse(first["aircraft_known"])
        self.assertEqual(first["aircraft_labels"], [])
        self.assertEqual(second["aircraft_labels"], ["B737-700/800/900", "A320"])
        self.assertEqual(second["template_center_s_m"], [3, 0, 0])
        for stop in (first, second):
            self.assertEqual(stop["status"], "template_only")
            for k in (
                "observed_x_m",
                "observed_center_s_m",
                "observed_minus_template_x_m",
                "observation_source",
            ):
                self.assertIsNone(stop[k])
        observed = build_stand_line(
            "ZHEC", "346", "layout", rows, [0, 9.0], mode="auto"
        )
        self.assertEqual(template["frame_ref"], observed["frame_ref"])
        other = build_stand_line("ZHEC", "347", "layout", rows)
        self.assertNotEqual(first["stop_uid"], other["stops"][0]["stop_uid"])
        rows[1]["x_m"] = 4.0
        changed = build_stand_line("ZHEC", "346", "layout", rows)
        self.assertNotEqual(
            template["frame_ref"]["line_version"], changed["frame_ref"]["line_version"]
        )

    def test_invalid_measurements_do_not_become_candidates(self):
        rows = inputs(False)[1]["stop_lines"]
        for stations in (
            [0, 2],
            [0, 2, 2],
            [0, 7, 2],
            [0, float("nan"), 9],
            [0.1, 2, 3],
        ):
            with self.assertRaises(ValueError):
                build_stand_line("ZHEC", "346", "layout", rows, stations, mode="auto")
        rows[1]["id"] = 1
        with self.assertRaises(ValueError):
            build_stand_line("ZHEC", "346", "layout", rows)

    def test_candidate_corruption_is_detected(self):
        base = product(False)
        for key, value in [
            ("stop_id", True),
            ("observed_center_s_m", [8, 0, 0]),
            ("aircraft", "wrong"),
            ("status", "approved"),
        ]:
            doc = copy.deepcopy(base)
            doc["stand_line"]["stops"][0][key] = value
            with self.assertRaises(ValueError):
                check_product(doc)
        base["stand_line"]["frame_ref"]["origin_stop_id"] = 2
        with self.assertRaises(ValueError):
            check_product(base)


def legacy(path, manual):
    fixture(path, manual)
    doc = read(path / FIELD)
    line = doc["stand_line"]
    doc["stand_line"] = {k: line[k] for k in ("template_stops", "observed_x_m")}
    if manual:
        doc["stand_line"]["observed_x_m"][0] = 0.01849
    write_json(path / FIELD, doc)
    run = read(path / "run.json")
    del run["stand_line_schema"]
    run["calibration_sha256"] = digest(path / FIELD)
    (path / "extrinsics.json").unlink()
    finish(path, run, 0)
    return doc


class UpgradeTests(unittest.TestCase):
    def test_offline_upgrade_without_live_library_or_redis(self):
        for manual in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src, out = root / "src", root / "out"
                doc = legacy(src, manual)
                old_hash = digest(src / FIELD)
                old_run = digest(src / "run.json")
                with (
                    patch("algorithm.redis_output._publish") as writer,
                    patch("algorithm.runtime.calibrate.lookup") as lookup,
                ):
                    self.assertEqual(receipt(src)[0], 2)
                    run = upgrade(src, out)
                    lookup.assert_not_called()
                    writer.assert_not_called()
                self.assertEqual(digest(src / FIELD), old_hash)
                self.assertEqual(digest(src / "run.json"), old_run)
                self.assertEqual(run["source_run_sha256"], old_run)
                self.assertEqual(run["source_calibration_sha256"], old_hash)
                _, raw, _ = load_result(out)
                upgraded = json.loads(raw)
                line = upgraded.pop("stand_line")
                previous = doc.pop("stand_line")
                self.assertEqual(upgraded, doc)
                self.assertEqual(previous, {k: line[k] for k in previous})
                self.assertEqual(
                    validate(["--run", str(out), "--output", str(root / "check")]), 0
                )
                self.assertEqual(
                    read(root / "check/validation.json")["scope"], "upgraded_product"
                )
                with self.assertRaises(ValueError):
                    upgrade(out, root / "second")
                with self.assertRaises(FileExistsError):
                    upgrade(src, out)

    def test_refuse_bad_seal_or_nested_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            legacy(src, True)
            with self.assertRaises(ValueError):
                upgrade(src, src / "nested")
            (src / FIELD).write_bytes((src / FIELD).read_bytes() + b" ")
            with self.assertRaises(ValueError):
                upgrade(src, root / "out")
            self.assertFalse((root / "out").exists())
