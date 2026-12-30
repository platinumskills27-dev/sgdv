"""Read-only RGB replay for two frozen five-file copies. No reference data is read."""

import hashlib
import inspect
import json
from unittest.mock import patch

import numpy as np

PRIMARY = [0, 75, 150, 225, 300, 375, 450]
REPEAT = [37, 112, 187, 262, 337, 412, 487]


def controls(library, gate):
    """Pick one gate per alternative bar count and one visually indistinguishable gate."""
    by_gate = library["stands"]
    layouts = library["layouts"]

    def shape(name):
        return layouts[by_gate[name]["layout_id"]]["stop_lines"]

    def geometry(name):
        return [(r["x_m"], *r["y_range_m"]) for r in shape(name)]

    reference = geometry(gate)
    wrong = {}
    for name in sorted(by_gate):
        lines = geometry(name)
        if len(lines) != len(reference):
            wrong.setdefault("different_" + str(len(lines)), name)
        elif lines == reference and shape(name) != shape(gate):
            wrong.setdefault("same_geometry", name)
    return wrong


def frame_cache(video, cfg, idx, raw, hashes):
    """Bind one immutable frame set for the duration of its stand-ID tests."""

    def cached(path, model, keys):
        if (
            path != video
            or list(keys) != idx
            or any(model[k] != cfg[k] for k in ("origin_px", "roi_size", "image_size"))
        ):
            raise RuntimeError("Invalid decoder cache key")
        return raw, hashes

    return cached


def run_video(video, entry, engines):
    """Run each engine with the actual decoder. Reuse immutable decoded RGB for ID swaps."""
    if hashlib.sha256(video.read_bytes()).hexdigest() != entry["rgb_sha256"]:
        raise RuntimeError("Video digest changed")
    if len({inspect.getsource(engine.read_video) for engine in engines.values()}) != 1:
        raise RuntimeError("Decoder implementations differ")
    results = {}
    for version, engine in engines.items():
        cfg = json.loads((engine.ROOT / "fleet30.json").read_text())
        if cfg["frame_indices"] != PRIMARY:
            raise RuntimeError("Primary set changed")
        stand = entry["stand"]
        results[version] = {}
        for mode, idx in (("primary", PRIMARY), ("repeat", REPEAT)):
            raw, hashes = engine.read_video(video, cfg, idx)
            raw.flags.writeable = False
            other = next(iter(results.values()))
            if mode in other and other[mode]["frame_sha256"] != hashes:
                raise RuntimeError("Frame mismatch between versions")

            cached = frame_cache(video, cfg, idx, raw, hashes)
            tasks = {mode: stand}
            if mode == "primary":
                tasks.update(entry["controls"])
            with patch.object(engine, "read_video", cached):
                for task, gate in tasks.items():
                    try:
                        answer = engine.estimate(video, idx, stand=gate)
                    except ValueError as exc:
                        results[version][task] = {
                            "status": "rejected",
                            "stand": gate,
                            "frame_sha256": hashes,
                            "reason": str(exc),
                            "match": getattr(exc, "diagnostics", None),
                        }
                        continue
                    if (
                        answer["stand"] != gate
                        or answer["frame_sha256"] != hashes
                        or not np.isfinite(answer["T_stand_from_lidar"]).all()
                    ):
                        raise RuntimeError("Prediction integrity error")
                    results[version][task] = {"status": "accepted", **answer}
    return results
