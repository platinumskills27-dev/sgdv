"""Validate the S-frame contract before exposing static data to other processes."""

from copy import deepcopy

import numpy as np

from . import SceneStaticBundle

S_DEFINITION = {
    "origin": "intersection_of_centerline_and_first_stop_line",
    "x_axis": "right_when_facing_apron",
    "y_axis": "along_centerline_away_from_terminal",
    "z_axis": "upward_normal_to_apron",
    "handedness": "right",
}


def _numbers(value, shape, field):
    try:
        a = np.asarray(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field}: invalid numeric array") from exc
    if a.dtype.kind not in "iuf" or a.shape != shape or not np.isfinite(a).all():
        raise ValueError(f"{field}: expected finite numbers with shape {shape}")
    return a.astype(float, copy=False)


def _transform(value, field):
    # p_destination = T_destination_from_source @ p_source, homogeneous columns.
    matrix = _numbers(value, (4, 4), field)
    rotation = matrix[:3, :3]
    if (
        not np.allclose(matrix[3], [0, 0, 0, 1], atol=1e-8, rtol=0)
        or not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5, rtol=0)
        or np.linalg.det(rotation) <= 0
    ):
        raise ValueError(f"{field}: expected a right-handed rigid transform")


def _stop_line(key, line):
    field = f"stop_lines.{key}"
    if line.get("stop_line_id") != key or line.setdefault("frame_id", "S") != "S":
        raise ValueError(f"{field}: invalid stop_line_id or frame_id")
    center = line.get("centerline")
    if not isinstance(center, dict):
        raise TypeError(f"{field}.centerline: expected start_xyz and end_xyz")
    start = _numbers(center.get("start_xyz"), (3,), f"{field}.centerline.start_xyz")
    end = _numbers(center.get("end_xyz"), (3,), f"{field}.centerline.end_xyz")
    if end[1] <= start[1] or not np.allclose([start[[0, 2]], end[[0, 2]]], 0):
        raise ValueError(f"{field}.centerline: expected the S axis pointing along +Y")
    point = _numbers(line.get("stop_point_xyz"), (3,), f"{field}.stop_point_xyz")
    y = _numbers(
        line.setdefault("template_y_m", float(point[1])), (), f"{field}.template_y_m"
    )
    if y < 0 or not np.allclose(point, [0, y, 0], rtol=0, atol=1e-6):
        raise ValueError(f"{field}.stop_point_xyz must be [0, template_y_m, 0] in S")
    if "stop_bar_segment" in line:
        bar = line["stop_bar_segment"]
        if not isinstance(bar, dict):
            raise ValueError(
                f"{field}.stop_bar_segment: expected left_xyz and right_xyz"
            )
        left = _numbers(bar.get("left_xyz"), (3,), f"{field}.stop_bar_segment.left_xyz")
        right = _numbers(
            bar.get("right_xyz"), (3,), f"{field}.stop_bar_segment.right_xyz"
        )
        if not left[0] <= 0 <= right[0] or left[0] == right[0]:
            raise ValueError(f"{field}.stop_bar_segment: invalid X bounds")
        crossing = left + (right - left) * (-left[0] / (right[0] - left[0]))
        if not np.allclose(crossing, point, rtol=0, atol=1e-6):
            raise ValueError(f"{field}.stop_bar_segment misses stop_point_xyz")
    if "capture_zone_polygon_xy" in line:
        polygon = line["capture_zone_polygon_xy"]
        if not isinstance(polygon, list) or len(polygon) < 3:
            raise ValueError(
                f"{field}.capture_zone_polygon_xy: expected at least three points"
            )
        _numbers(polygon, (len(polygon), 2), f"{field}.capture_zone_polygon_xy")


def _sensor(sid, cal, has_lidar):
    field = f"calibration.{sid}"
    if cal.get("sensor_id") != sid:
        raise ValueError(f"{field}.sensor_id mismatch")
    if "extrinsic_to_stand" in cal or "extrinsic_lidar_to_cam" in cal:
        raise ValueError(
            f"{field}: replace legacy extrinsics with explicit T_destination_from_source matrices"
        )
    kind = cal.get("sensor_type")
    if kind == "video":
        if cal.setdefault("pixel_convention", "pixel_center_0_0") != "pixel_center_0_0":
            raise ValueError(f"{field}.pixel_convention must be pixel_center_0_0")
        k = _numbers(cal.get("intrinsic_k"), (3, 3), f"{field}.intrinsic_k")
        if min(k[0, 0], k[1, 1]) <= 0 or not np.allclose(k[2], [0, 0, 1]):
            raise ValueError(f"{field}.intrinsic_k: invalid camera matrix")
        distortion = cal.get("distortion_d")
        if not isinstance(distortion, list) or not cal.get("distortion_model"):
            raise ValueError(f"{field}: expected distortion_model and distortion_d")
        _numbers(distortion, (len(distortion),), f"{field}.distortion_d")
        if has_lidar or cal.get("T_camera_from_lidar") is not None:
            _transform(cal.get("T_camera_from_lidar"), f"{field}.T_camera_from_lidar")
        prior = "T_S_from_camera_init"
    elif kind == "lidar":
        height = _numbers(
            cal.get("nominal_mount_height_m"), (), f"{field}.nominal_mount_height_m"
        )
        if height <= 0:
            raise ValueError(f"{field}.nominal_mount_height_m must be positive")
        prior = "T_S_from_lidar_init"
    else:
        return  # Reserved sensor types are passed through.
    if cal.setdefault(prior, None) is not None:
        _transform(cal[prior], f"{field}.{prior}")


def prepare_static(bundle: SceneStaticBundle) -> SceneStaticBundle:
    """Complete unambiguous S defaults, preserving source data and matrix direction."""
    b = deepcopy(bundle)
    if b.base.get("coord_frame") != "S":
        raise ValueError(
            "base.coord_frame must be S. Convert geometry to S before import."
        )
    definition = b.base.setdefault("coord_definition", {})
    if not isinstance(definition, dict):
        raise TypeError("base.coord_definition must be an object")
    for key, value in S_DEFINITION.items():
        if definition.setdefault(key, value) != value:
            raise ValueError(f"base.coord_definition.{key} must be {value}")
    for key, line in b.stop_lines.items():
        _stop_line(key, line)
    has_lidar = any(c.get("sensor_type") == "lidar" for c in b.calibration.values())
    for sid, cal in b.calibration.items():
        _sensor(sid, cal, has_lidar)
    return b
