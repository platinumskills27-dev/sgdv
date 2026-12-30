"""Trial29 only. Frozen avf-002 works internally in (outward, left, up)."""

import hashlib
from collections import deque

import cv2
import numpy as np
import rfc8785

from .slots import check

OLD_FROM_S = np.array([[0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)
CAL_KEYS = [
    "schema",
    "airport_code",
    "stand_id",
    "calib_version",
    "source_mode",
    "solver_method",
    "policy_id",
    "policy_digest",
    "input_digest",
    "evidence_digest",
    "algorithm_sha256",
    "frame_ref",
    "extrinsics",
    "camera",
    "ground",
    "stand_line",
    "geometry_quality",
]


def geometry(cal, stand):
    digest = hashlib.sha256(rfc8785.dumps({k: cal[k] for k in CAL_KEYS})).hexdigest()
    check(
        cal["calib_digest"] == digest and cal["schema"] == "vdgs.calibration.v2",
        "calibration digest/schema",
    )
    check(
        cal["approved"] is False
        and cal["preview_only"] is True
        and cal["airport_code"] == "ZHEC"
        and cal["stand_id"] == stand,
        "candidate domain",
    )
    ref = cal["frame_ref"]
    check(
        ref["frame_id"] == "S"
        and ref["origin_stop_id"] == "S1"
        and ref["handedness"] == "right"
        and ref["axes"]
        == {
            "x": "right_when_facing_apron",
            "y": "along_centerline_away_from_terminal",
            "z": "upward_normal_to_apron",
        }
        and ref["line_id"] == "CL" + stand,
        "new S frame",
    )
    ext = cal["extrinsics"]
    L, C, M = [
        np.asarray(ext[k], float) for k in ("T_S_from_lidar", "T_S_from_camera", "T_camera_from_lidar")
    ]
    for m in (L, C, M):
        check(
            m.shape == (4, 4)
            and np.isfinite(m).all()
            and np.allclose(m[3], [0, 0, 0, 1])
            and np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), atol=1e-5)
            and np.linalg.det(m[:3, :3]) > 0.9999,
            "rigid transform",
        )
    check(np.allclose(C @ M, L, atol=1e-5, rtol=0), "extrinsics closure")
    cam = cal["camera"]
    K, D = np.array(cam["intrinsic_k"], float), np.array(cam["distortion_d"], float)
    check(
        K.shape == (3, 3)
        and np.isfinite(K).all()
        and min(K[0, 0], K[1, 1]) > 0
        and D.size in (4, 5, 8, 12, 14)
        and np.isfinite(D).all()
        and cam["resolution"] == [4096, 3000]
        and cam["pixel_convention"] == "pixel_center_0_0",
        "raw camera",
    )
    return (
        {
            "T_stand_from_lidar": OLD_FROM_S @ L,
            "T_stand_from_camera": OLD_FROM_S @ C,
            "T_camera_from_lidar": M,
        },
        {"K": K, "distortion": D, "image_size": cam["resolution"]},
    )


def point(p):
    return [-p[1], p[0], p[2]] if p is not None else None


def angle(a):
    return (a + 270) % 360 - 180


def convert(raw, source, at, run):
    """Consume the engine return object once. Never reuse its static gear projection."""
    body, gear = raw["aircraft"], raw["nose_gear"]
    if body is None:
        return None
    for obj in (body, gear):
        box = obj["bbox_3d"]
        if box:
            box.update(center_s_m=point(box["center_s_m"]), yaw_deg=angle(box["yaw_deg"]))
    body.update(nose_anchor_s_m=point(body["nose_anchor_s_m"]), heading_deg=angle(body["heading_deg"]))
    kind = body["type"]
    evidence = kind["state"] == "CONFIRMED"
    end = source["lidar_end_ms"]
    kind.update(
        evidence_id=f"{run}:class:{source['lidar_scan_id']}" if evidence else None,
        evidence_at_ms=end if evidence else None,
        evidence_age_ms=at - end if evidence else None,
    )
    gear.update(projection=None, bbox_2d_xyxy_px=None, bbox_2d_source=None)
    contact = gear["contact"]
    p = point(contact["point_s_m"])
    check((contact["state"] == "MEASURED") == (p is not None), "measurement validity")
    contact["point_s_m"] = p
    raw["status"] = "PARTIAL"
    return p


class Motion:
    def __init__(self):
        self.samples = deque(maxlen=5)

    def update(self, track, ns, p, heading):
        q = self.samples
        if p is None or (q and (track != q[-1][0] or not 0 < ns - q[-1][1] <= 150_000_000)):
            q.clear()
        if p is not None:
            q.append((track, ns, p, heading))
        if len(q) < 2:
            return None, None
        t = np.array([(row[1] - ns) * 1e-9 for row in q])
        t -= t.mean()
        y = np.array([row[2][:2] for row in q])
        yaw = np.unwrap(np.array([row[3] for row in q]), period=360.0)
        return (t @ y / (t @ t)).tolist(), float(t @ yaw / (t @ t))


def projection(engine, box, p, velocity, rate, skew):
    if not box or velocity is None or skew is None:
        return None
    from 算法.src.识别.engine import corners

    dt = -skew / 1000
    delta = np.array([*velocity, 0]) * dt
    moved = dict(
        box, center_s_m=np.asarray(box["center_s_m"]) + delta, yaw_deg=box["yaw_deg"] + rate * dt
    )
    T = engine.C @ OLD_FROM_S
    xyz = np.vstack((corners(moved), np.asarray(p) + delta)) @ T[:3, :3].T + T[:3, 3]
    if (xyz[:, 2] <= 0).any():
        return None
    uv = cv2.projectPoints(xyz, np.zeros(3), np.zeros(3), engine.K, engine.D)[0].reshape(-1, 2)
    if not np.isfinite(uv).all():
        return None
    rect = np.clip(np.r_[uv[:8].min(0), uv[:8].max(0)], 0, engine.wh * 2)
    if (rect[2:] <= rect[:2]).any():
        return None
    return {
        "basis": "RAW_IMAGE_AT_EXPOSURE",
        "dt_ms": -skew,
        "translation_s_m": delta.tolist(),
        "yaw_delta_deg": rate * dt,
        "contact_uv_px": uv[-1].tolist(),
        "bbox_2d_xyxy_px": rect.tolist(),
    }


def blank(keys):
    return dict.fromkeys(keys.split())


class Results:
    def __init__(self, ready, cal, engine):
        self.engine = engine
        self.motion = Motion()
        self.origin = int(ready["origin_ns"])
        stand = cal["stand_id"]
        self.header = {
            k: ready[k]
            for k in [
                "stream",
                "rev",
                "activation_id",
                "writer_id",
                "instance_id",
                "replay_id",
                "scene_version",
                "run_id",
            ]
        }
        self.header.update(
            algorithm="AVFusion",
            schema_version="3.0",
            mode="REPLAY",
            time_base="REPLAY_UNIX_MS",
            preview_only=True,
            approved=False,
            airport_id="ZHEC",
            stand_id=stand,
            gate=stand,
            target="LED-" + stand,
            frame_id="S",
            frame_ref=cal["frame_ref"],
            calib_version=cal["calib_version"],
            config=ready["config_version"],
            config_version=ready.get("config_version"),
            models_version=ready.get("models_version"),
            versions={
                "calibration": cal["calib_digest"],
                "models": ready["bundle_id"],
                "taxonomy": engine.contour.lib.version,
                "config": ready["config_version"],
                "config_hash": ready["config_hash"],
            },
            **blank(
                "turn_id arrival_id departure_id business_date arrival_flight outbound_flight occupancy_id active_stop_line_id"
            ),
            **blank("reference_id reference_point_s_m position_at_ms expires_ms"),
            position_valid=False,
            quality=dict(
                calibrated=False, **blank("error_profile_id error_bound_xyz_m static_error_upper_m")
            ),
            motion=dict(
                approach_speed_valid=False,
                **blank("velocity_s_mps approach_speed_mps stationary stationary_at_ms movement_event"),
            ),
            safety_observation={
                "occupancy": blank("source occupied occupancy_id at_ms expires_ms evidence_id"),
                "obstruction": dict(
                    classes=[],
                    **blank("source blocked zone_id safe_to_wait at_ms expires_ms evidence_id"),
                ),
            },
            target_check=dict(
                status="NO_TARGET_SPECIFIED",
                valid=False,
                contour_excluded=False,
                **blank(
                    "expected_aviation match_level evidence_id classification_evidence_id exclusion_evidence evidence_at_ms valid_until_ms detail"
                ),
            ),
        )

    def make(self, seq, src, raw=None):
        at = self.origin // 1_000_000 + (seq + 1) * 50
        p = v = proj = None
        if raw is None:
            src = dict.fromkeys(src)
            src.update(clock_valid=False, motion_compensated=False)
            raw = {
                "status": "INPUT_INVALID",
                "reasons": ["NO_NEW_SCAN"],
                "track_id": None,
                "aircraft": None,
                "nose_gear": None,
            }
        else:
            end = int(src["scan_end_ns"])
            check((end - self.origin) // 50_000_000 == seq, "scan outside cycle")
            p = convert(raw, src, at, self.header["run_id"])
            v, rate = self.motion.update(
                raw["track_id"], end, p, raw["aircraft"]["heading_deg"] if p else None
            )
            if p:
                proj = projection(
                    self.engine, raw["nose_gear"]["bbox_3d"], p, v, rate, src["pair_skew_ms"]
                )
        stamp = src["lidar_end_ms"] if p else None
        preview = {
            "position_at_ms": stamp,
            "position_expires_ms": stamp + 100 if p else None,
            "motion": {
                "velocity_s_mps": v,
                "approach_speed_mps": -v[1] if v else None,
                "sample_count": len(self.motion.samples) if p else 0,
            },
            "nose_gear_projection": proj,
        }
        raw["reasons"] += ["CALIBRATION_UNAPPROVED", "PREVIEW_ONLY"]
        return dict(
            self.header, seq=seq, at=at, t_ms=at, expires=at + 200, source=src, preview=preview, **raw
        )
