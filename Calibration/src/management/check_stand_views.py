"""Verify the photographed signs against GE06 UVs and count yellow arms in rendered close-ups."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image

from management.build_scene_library import (
    GLYPHS,
    U,
    normalize,
    read_mesh,
    rects,
    require,
)
from management.paths import STAND_LIBRARY
from management.stand_views import perp


def read_signs(mesh):
    v, uv = read_mesh(mesh, "GE06")
    x, y = uv.transpose(2, 0, 1)
    ids = np.flatnonzero(
        (x.max(1) < 2850)
        & (y.max(1) < 550)
        & (np.ptp(y, axis=1) > 100)
        & (np.ptp(x, axis=1) < 105)
    )
    ids, glyphs, xy, affines = rects(v, uv, ids)
    rights = normalize(affines[:, 0])
    atlas = np.asarray(Image.open(mesh / "ZBAA_GE_NUM.PNG").crop((0, 0, 2850, 550)))[
        :, :, 3
    ].astype(np.float32)

    def score(spec, im, code):
        axis = np.array(spec["right"])
        basis = np.stack([axis, perp(axis)])
        center = np.array(spec["center"])
        dx, dy = ((xy - center) @ basis.T).T
        select = np.flatnonzero(
            (abs(dx) < 5) & (abs(dy) < 0.35) & (rights @ axis > 0.995)
        )
        select = select[np.argsort(abs(dx[select]))[: len(code)]]
        select = select[np.argsort(dx[select])]
        actual = "".join(GLYPHS[np.argmin(abs(glyphs[j, 0] - U))] for j in select)
        require(actual == code, f"GE06 label {actual} does not read {code}")
        scores = []
        for j in select:
            grid = uv[ids[j]]
            lo, hi = grid.min(0), grid.max(0)
            u, t = np.meshgrid(
                *[
                    np.linspace(a + 4, b - 4, n)
                    for a, b, n in zip(lo, hi, (32, 64), strict=True)
                ]
            )
            alpha = cv.remap(atlas, u.astype("f"), t.astype("f"), cv.INTER_LINEAR)
            points = np.stack([u, t, np.ones_like(u)], axis=2) @ affines[j]
            scale = 320 / spec["meters"]
            q = (points - center) @ basis.T * [
                scale,
                -scale * np.sin(np.deg2rad(spec["down"])),
            ] + [159.5, 112.5]
            require(np.all((q >= 0) & (q < [319, 225])), f"{code} sign is cropped")
            observed = cv.remap(im, q.astype("f"), None, cv.INTER_LINEAR)
            scores.append(
                float(abs(np.corrcoef(alpha.ravel(), observed.ravel())[0, 1]))
            )
        return min(scores)

    return score


def bars(im):
    # An independent count from the actual close-up. Sample above the centerline
    # along the painted arms, clear of the lettering. No template positions used.
    b, g, r = im[138:160, :, :].astype("int16").transpose(2, 0, 1)
    profile = ((r > 110) & (r - b > 65) & (g - b > 38)).mean(0)
    ix = np.flatnonzero(profile > 0.75)
    return [
        round(float(a.mean()), 1)
        for a in np.split(ix, np.where(np.diff(ix) > 1)[0] + 1)
        if len(a) >= 3
    ]


def check(mesh, plan, images):
    db = json.loads((STAND_LIBRARY).read_text())
    score = read_signs(mesh)
    out = {}
    for file in sorted(images.glob("*.png")):
        if file.name.endswith(".partial.png"):
            continue
        gate = file.stem
        raw = file.read_bytes()
        image = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
        require(
            image is not None and image.shape == (480, 854, 3), gate + " dimensions"
        )
        require(image[:250].std() > 8, gate + " overview")
        record = plan[gate]
        sign = cv.cvtColor(image[254:, 534:], cv.COLOR_BGR2GRAY)
        similarity = score(record["cameras"][2], sign, record["number"])
        detected = bars(image[254:, :530])
        ref = db["stands"][gate]
        lines = db["layouts"][ref["layout_id"]]["stop_lines"]
        delta = 0.0
        if len(lines) == len(detected):
            dx = np.array(detected) - detected[0]
            delta = max(
                abs(
                    dx * record["cameras"][1]["meters"] / 530
                    - np.array([l["x_m"] for l in lines])
                )
            )
        if len(detected) != len(lines) or similarity < 0.68 or delta > 0.06:
            print(
                "REVIEW",
                gate,
                "found",
                detected,
                "expected",
                len(lines),
                "sign",
                round(similarity, 3),
                "delta",
                round(delta, 3),
                flush=True,
            )
        out[gate] = {
            "file": file.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bars": len(detected),
            "expected": len(lines),
            "sign_corr": round(similarity, 4),
            "max_spacing_delta_m": round(float(delta), 4),
        }
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mesh", type=Path)
    p.add_argument("plan", type=Path)
    p.add_argument("images", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    plan = json.loads(args.plan.read_text())
    out = check(args.mesh, plan, args.images)
    args.report.write_text(json.dumps(out, indent=2))
    print(
        len(out),
        "images,",
        sum(x["bars"] for x in out.values()),
        "bars, min glyph correlation",
        min(x["sign_corr"] for x in out.values()),
        flush=True,
    )
    require(set(out) == set(plan), "Missing or extra PNG files")
    require(
        all(
            v["bars"] == v["expected"]
            and v["sign_corr"] >= 0.68
            and v["max_spacing_delta_m"] <= 0.06
            for v in out.values()
        ),
        "Review required",
    )
