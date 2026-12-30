"""Compute Blender camera framing from the PEK meshes, independently of template dimensions."""

import argparse
import json
from pathlib import Path

import numpy as np

from management.build_scene_library import (
    gate_name,
    lead_graph,
    normalize,
    number_for,
    read_mesh,
    read_numbers,
    read_pads,
    require,
    texture_rows,
)
from management.paths import STAND_LIBRARY


def perp(v):
    return np.array([-v[1], v[0]])


def view(center, right, width, angle):
    return {
        "center": center.tolist(),
        "right": right.tolist(),
        "meters": float(width),
        "down": angle,
    }


def plan(folder):
    rows = texture_rows(folder)
    v, uv = read_mesh(folder, "GE05")
    numbers = read_numbers(*read_mesh(folder, "GE06"))
    codes, positions, rights = numbers
    nearest = lead_graph(v, uv)
    shots = {}
    for face, mat in read_pads(v, uv):
        axis = normalize(mat[1])
        left = perp(axis)
        start = np.array([2499.5, rows[0], 1]) @ mat
        cut = uv[face, :, 1].max()
        end = np.array([2499.5, cut, 1]) @ mat
        code, evidence = number_for(face, start, axis, left, end, numbers, nearest)
        gate = gate_name(code)
        require(gate not in shots, "Duplicate " + gate)
        # Prefer a painted number on the outbound lead-in, facing the viewer.
        indices = np.flatnonzero(codes == code)
        offsets = positions[indices] - start
        dx, dy = offsets @ axis, offsets @ left
        ranks = (
            np.hypot(dx, dy)
            + abs(dy) * 0.6
            + (dx < 10) * 160
            + (rights[indices] @ axis < 0) * 2
        )
        # Some north-apron positions only have a number at the near end.
        if not np.any(dx > 10):
            ranks = np.linalg.norm(offsets, axis=1)
        k = indices[ranks.argmin()]
        num = positions[k]
        count = int((rows < cut).sum())
        length = (rows[count - 1] - rows[0]) * np.linalg.norm(mat[1])
        # Frame the near bar, every visible side arm and the separate aircraft markings.
        stop_center = start + axis * max(4.3, length * 0.5) + left * 2.43
        corners = np.array(
            [start + x * axis + y * left for x in (-2, length + 2) for y in (-2.6, 7.5)]
        )
        label = np.array(
            [
                num + x * rights[k] + y * perp(rights[k])
                for x in (-5, 5)
                for y in (-3, 3)
            ]
        )
        points = np.vstack([corners, label])
        if evidence != "paired":
            route = nearest(end, axis, positions[[k]], with_path=True)
            if route is not None:
                points = np.vstack([points, route])
        ray = num - start
        right = normalize(ray) if np.linalg.norm(ray) > 25 else axis
        angle = np.deg2rad(-5)
        right = np.cos(angle) * right + np.sin(angle) * perp(right)
        pitch = 52
        basis = np.stack([right, perp(right)])
        xy = (points - start) @ basis.T
        center = start + ((xy.min(0) + xy.max(0)) / 2) @ basis
        span = np.ptp(xy, axis=0)
        width = 1.10 * max(36, span[0], span[1] * np.sin(np.deg2rad(pitch)) * 854 / 250)
        shots[gate] = {
            "face": face,
            "evidence": evidence,
            "number": code,
            "cameras": [
                view(center, right, width, pitch),
                view(stop_center, axis, 17.8, 49),
                view(num, rights[k], max(10.6, len(code) * 1.98 + 2.2), 66),
            ],
        }
    db = json.loads((STAND_LIBRARY).read_text())
    require(set(shots) == set(db["stands"]), "Gate inventory mismatch")
    return dict(sorted(shots.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesh", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    shots = plan(args.mesh)
    args.output.write_text(json.dumps(shots, indent=2))
    print(len(shots), "camera sets")
