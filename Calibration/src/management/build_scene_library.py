"""Build the PEK stand library from the WFSS geometry extracted by extract_markings.py.

All atlas coordinates are pixel positions measured from the top left. The decoded
labels below belong to these two packed textures only. Different assets must be
reviewed first. Neither gate poses nor transformed sensor points are exported.
"""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from management.build_library import template
from management.paths import FLEET

TEXTURES = {
    "ZBAA_GE_LINE.PNG": "704b130b84faf33b89476e1dd49b62c4295aa0218fe62c5b1c665850d04aada8",
    "ZBAA_GE_NUM.PNG": "6ca0788467b00c73e07f5a207b292ffb6f732ed6747225298b1c74d05713ae29",
}
# Left UV edge of the aircraft lettering block on ZBAA_GE_LINE.
LABELS = {
    4032: "A350-900 B777-300",
    3812: "A340-200/300/500 A330-300 B787-9 A380-800 B747-8 B747-400 B767-400",
    3416: "A330-300 B787-9 B747-400 B747-8",
    3528: "B777-200 B787-8 MD11",
    3700: "A330-200 B767-300 DC10",
    3584: "A300 A310 B757 B767-200",
    3306: "A321 A320 A319 A318 B737-900/800/700",
}
GLYPHS = "1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ-"
U = np.array(
    [
        58,
        150,
        244,
        346,
        454,
        558,
        660,
        768,
        873,
        976,
        1061,
        1130,
        1194,
        1258,
        1322,
        1386,
        1452,
        1520,
        1577,
        1622,
        1688,
        1757,
        1828,
        1903,
        1972,
        2038,
        2105,
        2173,
        2239,
        2302,
        2364,
        2434,
        2509,
        2584,
        2649,
        2719,
        2800,
    ]
)
# Reviewed on the plan view, keyed by the lower GE05 triangle index. Broken strips,
# shared lead-ins and offset signs preclude a reliable automated join here.
REVIEW = {
    66653: "N215",
    66728: "N218",
    68734: "N217",
    68736: "N220",
    87150: "216",
    87178: "215",
    90000: "206",
    90001: "207",
    105731: "228",
    105784: "227",
    105815: "229",
    106424: "232",
    107324: "236",
    107479: "237",
    110173: "105",
    110256: "106",
    110406: "107",
    114303: "111",
    114537: "112",
    114964: "A113",
    115050: "114",
    118109: "W307",
}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read_mesh(folder, name):
    with np.load(folder / (name + ".npz")) as data:
        return data["v"][data["f"]][:, :, :2], data["uv"] * [4096, -4096] + [0, 4096]


def normalize(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def rects(verts, uv, idx):
    """One triangle per rectangular stamp, selected by its duplicated left U."""
    patches = uv[idx]
    idx = idx[(patches[:, :, 0] == patches[:, :, 0].min(1)[:, None]).sum(1) == 2]
    patches = uv[idx]
    matrices = np.linalg.solve(
        np.concatenate([patches, np.ones((*patches.shape[:2], 1))], 2), verts[idx]
    )
    centers = (patches.min(1) + patches.max(1)) / 2
    world = np.einsum("ij,ijk->ik", np.c_[centers, np.ones(len(idx))], matrices)
    return idx, centers, world, matrices


def read_numbers(verts, uv):
    x, y = uv.transpose(2, 0, 1)
    idx = np.flatnonzero(
        (x.max(1) < 2850)
        & (y.max(1) < 550)
        & (np.ptp(y, axis=1) > 100)
        & (np.ptp(x, axis=1) < 105)
    )
    _, glyph, xy, m = rects(verts, uv, idx)
    right, top = normalize(m[:, 0]), -normalize(m[:, 1])
    chars = np.array([GLYPHS[np.argmin(abs(u - U))] for u in glyph[:, 0]])
    tags = []
    for j, p in enumerate(xy):
        delta = xy - p
        dx, dy = delta @ right[j], delta @ top[j]
        row = np.flatnonzero(
            (abs(dx) < 10.5)
            & (abs(dy) < 0.42)
            & (right @ right[j] > 0.986)
            & (abs(glyph[:, 1] - glyph[j, 1]) < 10)
        )
        row = row[dx[row].argsort()]
        row = row[: next(iter(np.flatnonzero(np.diff(dx[row]) > 2.42) + 1), len(row))]
        if row[0] != j:
            continue
        code = "".join(chars[row])
        if re.fullmatch(r"(?:[NMWA]\d\d\d?[LR]?|[0-9]{3}[LR]?)", code):
            tags.append((code, xy[row].mean(0), right[j]))
    return (
        np.array([t[0] for t in tags]),
        np.array([t[1] for t in tags]),
        np.array([t[2] for t in tags]),
    )


def read_pads(v, uv):
    x, y = uv.transpose(2, 0, 1)
    idx = np.flatnonzero(
        (abs(x.min(1) - 1973) < 1)
        & (abs(x.max(1) - 3026) < 1)
        & (abs(y.min(1) - 16) < 1)
    )
    # The two affine maps must agree on the center of each rectangular stop decal.
    grouped = defaultdict(list)
    for j in idx:
        mat = np.linalg.solve(np.c_[uv[j], np.ones(3)], v[j])
        mid = np.r_[(uv[j].min(0) + uv[j].max(0)) / 2, 1] @ mat
        grouped[tuple(np.round(mid, 2))].append((int(j), mat))
    require(all(len(g) == 2 for g in grouped.values()), "Unpaired stop decal")
    return [group[0] for group in grouped.values()]


def lead_graph(v, uv):
    """Recover yellow center strips as segments by matching shared UV diagonals."""
    x, y = uv.transpose(2, 0, 1)
    ii = np.flatnonzero(
        (abs(x.min(1) - 226) < 1) & (abs(x.max(1) - 354) < 1) & (np.ptp(y, axis=1) > 0)
    )
    left = x[ii] < 300
    low = y[ii] < (y[ii].max(1) + y[ii].min(1))[:, None] / 2

    def odd(a):
        return np.where(a != (a.sum(1) == 2)[:, None])[1]

    u, t = odd(left), odd(low)
    good = u != t
    ii, u, t = ii[good], u[good], t[good]
    a, b, c = v[ii, u], v[ii, t], v[ii, 3 - u - t]
    groups = defaultdict(list)
    for i, mid in enumerate(np.rint((a + b) * 250).astype(int)):
        groups[tuple(mid)].append(i)
    segments = []
    for ids in groups.values():
        if len(ids) != 2:
            continue
        i, j = ids
        if np.linalg.norm(a[i] - b[j]) < 0.01:
            segments.append([(a[i] + c[i]) / 2, (a[j] + c[j]) / 2])
    seg = np.array(segments)
    seg = np.concatenate([seg, seg[:, ::-1]])
    index = defaultdict(list)
    for i, point in enumerate(seg[:, 0]):
        index[tuple(np.rint(point).astype(int))].append(i)
    vectors = seg[:, 1] - seg[:, 0]
    distances = np.linalg.norm(vectors, axis=1)
    directions = normalize(vectors)

    def trace(start, heading):
        todo = [(start, heading, 0.0, None)]
        seen = {}
        while todo:
            p, f, length, parent = todo.pop()
            if length > 185:
                continue
            u1, v1 = np.rint(p).astype(int)
            for key in (
                (j, k) for j in range(u1 - 1, u1 + 2) for k in range(v1 - 1, v1 + 2)
            ):
                for i in index.get(key, ()):
                    if (
                        i in seen
                        or np.linalg.norm(seg[i, 0] - p) > 0.14
                        or directions[i] @ f < 0.87
                    ):
                        continue
                    seen[i] = parent
                    todo.append((seg[i, 1], directions[i], length + distances[i], i))
        return seen

    def nearest(start, heading, numbers, *, with_path=False):
        parents = trace(start, heading)
        route = sorted(parents)
        if not route:
            return None
        vec = directions[route]
        delta = numbers[:, None, :] - seg[route, 0]
        proj = np.clip((delta * vec).sum(2), 0, distances[route])
        residual = np.linalg.norm(delta - proj[..., None] * vec, axis=2)
        err = residual.min(1)
        if err.min() <= 6.1:
            k = int(np.argmin(err))
            if not with_path:
                return k
            j = int(np.argmin(residual[k]))
            i = route[j]
            path = [seg[i, 0] + proj[k, j] * vec[j]]
            while i is not None:
                path.append(seg[i, 0])
                i = parents[i]
            return np.array(path[::-1])
        return None

    return nearest


def gate_name(raw):
    return "G" + raw if raw.isdigit() else raw


def number_for(face, origin, axis, left, lead_end, numbers, nearest):
    codes, positions, rights = numbers
    ds = positions - origin
    dx, dy, align = ds @ axis, ds @ left, rights @ axis
    hit = np.flatnonzero(
        (dx > 30)
        & (dx < 168)
        & (abs(abs(dy) - 3.95) < 0.4)
        & (dy * align < 0)
        & (abs(align) > 0.99)
    )
    if len(hit) == 2 and codes[hit[0]] == codes[hit[1]] and dy[hit[0]] * dy[hit[1]] < 0:
        return str(codes[hit[0]]), "paired"
    near = nearest(lead_end, axis, positions)
    if near is not None:
        return str(codes[near]), "trace"
    if face in REVIEW:
        gate = REVIEW[face]
        require(
            np.any((codes == gate) & (dx >= -5) & (dx < 155) & (abs(dy) < 40)),
            f"Review mapping no longer near {gate}",
        )
        return gate, "review"
    raise ValueError(f"No gate number for GE05 face {face}")


def texture_rows(folder):
    for filename, expected in TEXTURES.items():
        require(
            hashlib.sha256((folder / filename).read_bytes()).hexdigest() == expected,
            filename + " has changed",
        )
    strip = np.asarray(
        Image.open(folder / "ZBAA_GE_LINE.PNG").crop((1973, 0, 3026, 4096))
    )
    r, g, b, a = strip.transpose(2, 0, 1)
    paint = (r > 140) & (g > 100) & (b < 114) & (a > 128)
    active = np.flatnonzero(paint[:, 620:900].mean(1) > 0.45)
    runs = [
        q for q in np.split(active, np.where(np.diff(active) > 1)[0] + 1) if len(q) > 6
    ]
    centers = np.array([q.mean() for q in runs])
    require(
        len(runs) == 6 and all(60 <= len(q) <= 64 for q in runs),
        "Unexpected painted crossbar profile",
    )
    require(
        [bool(paint[q, :390].mean() > 0.45) for q in runs] == [True] + [False] * 5,
        "Unexpected through-bar",
    )
    return centers


def layout_id(layout):
    return (
        "layout_"
        + hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()[:10]
    )


def assemble(folder):
    rows = texture_rows(folder)
    v, uv = read_mesh(folder, "GE05")
    numbers = read_numbers(*read_mesh(folder, "GE06"))
    pads = read_pads(v, uv)
    trace = lead_graph(v, uv)
    x, y = uv.transpose(2, 0, 1)
    txt = np.flatnonzero((x.min(1) > 3200) & (y.max(1) < 629))
    idx, _, xy, _ = rects(v, uv, txt)
    used = Counter()
    # The project uses a nominal 12.71 m scale for the full 4080 px decal
    # and 1.52 m arms. Retain the original six-line datum to the last digit.
    stations = np.array([0, 2.45789, 5.04973, 7.68830, 9.89386, 12.12279])
    layouts, stands, origins = {}, {}, []
    max_delta = 0.0
    for face, mat in pads:
        left, axis = normalize(mat[:2])
        # The western apron includes reflected, symmetric single-bar decals.
        handedness = np.linalg.det(np.stack([axis, left]))
        require(abs(handedness) > 0.999, "Skewed stand")
        if handedness < 0:
            require(y[face].max() < rows[1], "Unexpected mirrored side-arm")
            left = -left
        origin = np.array([2499.5, rows[0], 1]) @ mat
        stop_y = y[face].max()
        end = np.array([2499.5, stop_y, 1]) @ mat
        code, method = number_for(face, origin, axis, left, end, numbers, trace)
        gate = gate_name(code)
        require(gate not in stands, "Duplicate gate " + gate)
        count = int(np.sum(rows < stop_y))
        require(count and np.min(abs(rows - stop_y)) > 31, "Partial painted bar")
        measured = (rows[:count] - rows[0]) * np.linalg.norm(mat[1])
        diff = float(abs(measured - stations[:count]).max())
        require(diff < 0.012, f"Scale mismatch at {gate}")
        max_delta = max(max_delta, diff)
        dx, dy = (xy - origin) @ axis, (xy - origin) @ left
        labels = [""] * count
        for k in np.flatnonzero((dx > -1.3) & (dx < 13.5) & (abs(dy - 4) < 2.5)):
            i = int(np.argmin(abs(measured - dx[k])))
            require(
                abs(measured[i] - dx[k]) < 0.2 and not labels[i],
                f"Ambiguous aircraft block at {gate}",
            )
            labels[i] = LABELS[round(float(x[idx[k]].min()))]
            used[int(idx[k])] += 1
        layout = {
            "centerline_start_m": [0, 0],
            "centerline_direction": [1, 0],
            "stop_lines": [
                {
                    "id": i + 1,
                    "aircraft": label,
                    "x_m": float(stations[i]),
                    "y_range_m": [0.0 if i else -1.52, 1.52],
                }
                for i, label in enumerate(labels)
            ],
        }
        lid = layout_id(layout)
        layouts[lid] = layout
        stands[gate] = {"layout_id": lid, "evidence": method, "face": face}
        origins.append((gate, origin))
    require(
        len(used) == len(idx) and set(used.values()) == {1},
        "Unassigned or reused lettering",
    )
    require(
        set(stands) == {gate_name(str(c)) for c in numbers[0]},
        "Gate and paint inventories differ",
    )
    require(len(stands) == 397 and len(used) == 1260, "Scene inventory changed")
    require(
        {v["face"] for v in stands.values() if v["evidence"] == "review"}
        == set(REVIEW),
        "Review IDs changed",
    )
    names, anchors = zip(*origins, strict=True)
    planes = json.loads((folder / "planes.json").read_text())
    for plane in planes.values():
        dist = np.linalg.norm(np.array(anchors) - np.array(plane["M"])[:2, 3], axis=1)
        require(dist.min() < 13, "Cannot cross-check aircraft placement")
        seen = names[int(dist.argmin())]
        declared = gate_name(str(plane["stand"]))
        if seen != declared:
            stands[seen]["note"] = (
                f"该处飞机对象名指向 {declared}，本库沿用地面编号 {seen}。"
            )
            stands[declared]["note"] = (
                f"标为 {declared} 的飞机对象实际位于地面编号 {seen} 处。本库按地面标记归类。"
            )
    return {
        "version": 2,
        "unit": "m",
        "source": {
            "scene": "PEK_332_Cycles.blend",
            "mesh": "GE05 / GE06",
            "atlas_sha256": TEXTURES,
            "position_basis": "Fleet30 nominal metres",
            "max_station_delta_m": round(max_delta, 6),
            "aircraft_label_count": len(used),
            "aircraft_cross_checks": len(planes),
        },
        "layouts": dict(sorted(layouts.items())),
        "stands": dict(sorted(stands.items())),
    }


def verify_fleet(library, fleet):
    # Verify only the geometry exposed by the 30 calibration scenes. Never add
    # missing gates, expand a cropped decal or replace any scene labels here.
    cases = []
    for path in sorted(fleet.glob("[0-9][0-9]/gt.json")):
        meta = json.loads(path.read_text())
        shape, _ = template(meta)
        key = library["stands"][meta["stand"]]["layout_id"]
        require(shape == library["layouts"][key], f"Scene/GT mismatch at {path}")
        cases.append(meta["stand"])
    require(len(cases) == 30 and len(set(cases)) == 16, "Incomplete Fleet30 reference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesh", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--fleet",
        type=Path,
        default=FLEET,
        help="Fleet30 reference folder for offline verification",
    )
    opts = parser.parse_args()
    library = assemble(opts.mesh)
    verify_fleet(library, opts.fleet)
    opts.output.write_text(json.dumps(library, ensure_ascii=False, indent=2) + "\n")
    print(len(library["stands"]), "stands", len(library["layouts"]), "styles")


if __name__ == "__main__":
    main()
