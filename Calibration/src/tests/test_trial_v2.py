"""Offline contract and temporary Unix-socket Redis tests. No replay data."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from algorithm import crossbars, joint, marked_trial, native_edges
from algorithm import trial_v2 as v
from tests.test_redis_output import IsolatedRedis


class TrialContract(unittest.TestCase):
    def test_s_axes(self):
        rig = np.eye(4)
        rig[:3, 3] = [0.1, -0.2, 0.03]
        L = np.eye(4)
        L[:3, 3] = [-14.0, 1.0, 5.0]
        pose = {
            "T_stand_from_lidar": L,
            "T_stand_from_camera": L @ np.linalg.inv(rig),
            "T_camera_from_lidar": rig,
        }
        g = {"normal": [0, 0, 1], "height_m": 5}
        p = v.geometry(pose, g)
        actual = np.array(p["T_S_from_lidar"])
        np.testing.assert_allclose(actual @ [0, 0, 0, 1], [-1, -14, 5, 1])
        np.testing.assert_allclose(actual @ [14, -1, -5, 1], [0, 0, 0, 1])
        np.testing.assert_allclose(actual @ p["T_lidar_from_S"], np.eye(4))
        np.testing.assert_allclose(np.asarray(p["T_S_from_camera"]) @ rig, actual)
        pose["T_stand_from_camera"] = L
        with self.assertRaises(ValueError):
            v.geometry(pose, g)
        pose["T_stand_from_lidar"] = np.diag([-1, 1, 1, 1]) @ L
        with self.assertRaises(ValueError):
            v.geometry(pose, g)

    def test_count_only_and_unknown_endpoints(self):
        p = {
            "layout_id": "test",
            "match": {
                "status": "matched",
                "scope": "stop_count_only",
                "expected_count": 2,
                "observed_count": 2,
            },
            "stop_lines": [
                {
                    "id": 1,
                    "aircraft": "",
                    "x_m": 0,
                    "measured_x_m": 0,
                    "y_range_m": [-0.2, 0.4],
                },
                {
                    "id": 2,
                    "aircraft": "A B",
                    "x_m": 1.2,
                    "measured_x_m": 1.3,
                    "y_range_m": [-0.6, 0.4],
                },
            ],
        }
        a, b = v.lines(p)["stops"]
        self.assertEqual(a["adapted_aircrafts"], [])
        self.assertEqual(b["observed_bar_s_m"], [None, None])
        self.assertEqual(b["template_bar_s_m"], [[-0.4, 1.2, 0], [0.6, 1.2, 0]])
        self.assertEqual(b["observed_center_s_m"], [0, 1.3, 0])
        p["match"]["expected_count"] = 3
        with self.assertRaises(ValueError):
            v.lines(p)

    def test_frame_sets(self):
        sets = [
            {k + n for k in joint.KEYS}
            for n in [
                0,
                *crossbars.OFFSETS,
                *native_edges.OFFSETS,
                *marked_trial.OFFSETS,
            ]
        ]
        self.assertEqual(len(set.union(*sets)), 50)
        self.assertFalse(set(joint.CHECK) & set(joint.PRIMARY))

    def test_pair_limits(self):
        def pose(n, dx):
            L = np.eye(4)
            L[0, 3] = dx
            return {
                "frames": [n],
                "T_stand_from_lidar": L,
                "stop_lines": [{"measured_x_m": 0}],
            }

        pairs = crossbars.compare([pose(1, 0), pose(2, 0.05), pose(3, 0.11)])
        self.assertEqual([p["pass"] for p in pairs], [True, False, True])

    def test_raw_opposite_edges(self):
        a = np.full((3000, 10, 3), 120, np.uint8)
        uv = np.column_stack(
            [
                np.full(len(native_edges.Q), 5),
                np.linspace(2900, 100, len(native_edges.Q)),
            ]
        )
        a[1300:1306] = [70, 170, 220]
        hits = native_edges.steps(a, uv)
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0]["row"], 1302.5)
        a[1300:1306] = [180, 180, 180]
        self.assertFalse(native_edges.steps(a, uv))

    def test_canonical(self):
        self.assertEqual(
            v.canonical({"z": 1e-7, "b": -0.0, "a": 1e-6}),
            b'{"a":0.000001,"b":0,"z":1e-7}',
        )
        with self.assertRaises(ValueError):
            v.encode({"z": float("nan")})

    def test_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "result"
            v.seal(p, b"a")
            v.seal(p, b"a")
            with self.assertRaises(ValueError):
                v.seal(p, b"b")
            self.assertEqual(p.read_bytes(), b"a")

    def test_paths_outside_trial(self):
        for d in ("/tmp", "/dev/shm/trial29/0000", "/dev/shm/trial29/0011", "relative"):
            with self.assertRaises(ValueError):
                joint.solve_once(d)


class CandidatePublication(IsolatedRedis):
    prefix = "vdgs:test:unit:scene:ZHEC:123:"

    def pub(self, i, raw):
        return v.publish(self.client, self.prefix, {"msg_id": str(i)}, raw)

    def test_immutable_retry_and_failure(self):
        self.pub(1, None)
        key = self.prefix + "calib:candidate:1"
        self.assertIsNone(self.client.get(key))
        first = self.pub(2, b"abc")
        self.assertEqual(first, self.pub(2, b"abc"))
        self.pub(3, None)
        with self.assertRaises(v.Conflict):
            self.pub(2, b"conflict")
        with self.assertRaises(v.Conflict):
            self.pub(4, b"new")
        self.assertEqual(self.client.get(self.prefix + "calib:latest"), b"abc")
        self.assertEqual(self.client.xlen(self.prefix + "events:calibration"), 3)
        self.assertFalse(self.client.exists(self.prefix + "calib:active"))
        self.assertEqual(self.client.ttl(key), -1)

    def test_incomplete_publication(self):
        self.client.set(self.prefix + "calib:candidate:1", b"abc")
        with self.assertRaises(v.Conflict):
            self.pub(2, b"abc")
        self.assertIsNone(self.client.get(self.prefix + "calib:latest"))

    def test_preflight(self):
        self.client.set(self.prefix + "events:calibration", b"occupied")
        with self.assertRaises(v.Conflict):
            self.pub(2, b"abc")
        self.assertFalse(self.client.exists(self.prefix + "calib:candidate:1"))
