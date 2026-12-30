import json
from pathlib import Path

import numpy as np
import pytest

from load_scene.config import JsonLoader, Settings
from load_scene.control import DynamicStateManager
from load_scene.geometry import S_DEFINITION

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_static_redis_contract(cfg, db):
    b = JsonLoader().load_from_dir(EXAMPLES)
    settings = Settings(cfg.directory, "test", b, cfg.sources, cfg.options)
    control = DynamicStateManager(settings, db)
    control.load()
    prefix = "vdgs:scene:ZSPD:201:"
    base = json.loads(db.get(prefix + "static:base"))
    assert base["coord_frame"] == "S"
    assert base["coord_definition"] == S_DEFINITION
    assert base["run_mode"] == "test"
    assert base["origin_lla"] == b.base["origin_lla"]
    for name in ("stop_lines", "aircraft_map", "calibration"):
        rows = db.hgetall(prefix + "static:" + name)
        assert {k: json.loads(v) for k, v in rows.items()} == getattr(b, name)
    camera = json.loads(db.hget(prefix + "static:calibration", "cam_front_0"))
    # Nonzero translation and off-diagonal signs catch inverted/transposed transforms.
    camera_point = np.array(camera["T_camera_from_lidar"]) @ [1, 2, 3, 1]
    np.testing.assert_allclose(camera_point, [1.05, -3.18, 2.12, 1])
    assert control.read_active_calibration() is None
    assert db.keys(prefix + "calib:*") == []


def test_defaults_and_priors(cfg, db):
    b = cfg.static
    del b.base["coord_definition"]
    del b.stop_lines["SL_A"]["frame_id"]
    del b.stop_lines["SL_A"]["template_y_m"]
    cam = b.calibration["cam_front_0"]
    del cam["pixel_convention"]
    del cam["T_S_from_camera_init"]
    prior = np.eye(4)
    prior[2, 3] = 6.0
    b.calibration["lidar_ot128_0"]["T_S_from_lidar_init"] = prior.tolist()
    settings = Settings(cfg.directory, "test", b, cfg.sources, cfg.options)
    assert "coord_definition" not in b.base
    assert settings.static.base["coord_definition"] == S_DEFINITION
    line = settings.static.stop_lines["SL_A"]
    assert (line["frame_id"], line["template_y_m"]) == ("S", 12.5)
    control = DynamicStateManager(settings, db)
    control.load()
    key = control.prefix + "static:calibration"
    camera = json.loads(db.hget(key, "cam_front_0"))
    assert camera["T_S_from_camera_init"] is None
    assert camera["pixel_convention"] == "pixel_center_0_0"
    assert (
        json.loads(db.hget(key, "lidar_ot128_0"))["T_S_from_lidar_init"]
        == prior.tolist()
    )
    assert not db.exists(control.active_calibration_key)


@pytest.mark.parametrize(
    ("path", "value", "error"),
    [
        ("base.coord_frame", "STAND_ENU", "coord_frame"),
        ("base.coord_definition.y_axis", "toward_terminal", "y_axis"),
        ("base.coord_definition.handedness", "left", "handedness"),
        ("stop_lines.SL_A.frame_id", "ENU", "frame_id"),
        ("stop_lines.SL_A.centerline.end_xyz", [0, -80, 0], "centerline"),
        ("stop_lines.SL_A.template_y_m", 10.0, "template_y_m"),
        ("stop_lines.SL_A.stop_bar_segment.left_xyz", [-3, 20, 0], "stop_bar_segment"),
        (
            "calibration.cam_front_0.pixel_convention",
            "pixel_corner",
            "pixel_convention",
        ),
        ("calibration.cam_front_0.intrinsic_k", [[1, 2, 3]], "intrinsic_k"),
        ("calibration.cam_front_0.T_camera_from_lidar", None, "T_camera_from_lidar"),
        (
            "calibration.cam_front_0.T_camera_from_lidar",
            np.diag([-1, 1, 1, 1]).tolist(),
            "T_camera_from_lidar",
        ),
        (
            "calibration.cam_front_0.T_S_from_camera_init",
            np.diag([1, 1, 1, 0]).tolist(),
            "T_S_from_camera_init",
        ),
        (
            "calibration.lidar_ot128_0.T_S_from_lidar_init",
            np.diag([1, 2, 1, 1]).tolist(),
            "T_S_from_lidar_init",
        ),
        (
            "calibration.lidar_ot128_0.nominal_mount_height_m",
            -1,
            "nominal_mount_height_m",
        ),
        ("calibration.cam_front_0.extrinsic_lidar_to_cam", {}, "legacy"),
    ],
)
def test_bad_scene_rejected_at_import(cfg, path, value, error):
    filename = cfg.directory / "scene.json"
    scene = json.loads(filename.read_text())
    node = scene
    *parents, field = path.split(".")
    for key in parents:
        node = node[key]
    node[field] = value
    filename.write_text(json.dumps(scene))
    with pytest.raises(ValueError, match=error):
        Settings.load(cfg.directory, "test")
