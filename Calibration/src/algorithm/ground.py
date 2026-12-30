"""Shared deterministic three-point hypotheses and robust apron fit."""

import numpy as np

from .common import require


def fit_plane(samples):
    """Return coefficients of z = ax + by + c and the original inlier mask."""
    X = np.concatenate(samples)
    require(
        X.ndim == 2 and X.shape[1] == 3 and len(X) >= 3 and np.isfinite(X).all(),
        "Invalid ground samples",
    )
    A = np.column_stack([X[:, :2], np.ones(len(X))])
    # Seed with 3-point plane hypotheses. Ordinary least squares can tilt
    # towards high-leverage stationary structures such as a boarding bridge.
    rng = np.random.default_rng(20261222)
    sampled = rng.integers(0, len(X), size=(192, 3))
    good = sampled[np.abs(np.linalg.det(A[sampled])) > 2.0]
    if not len(good):
        raise RuntimeError("Degenerate plane samples")
    planes = np.linalg.solve(A[good], X[good, 2, None])[:, :, 0]
    residual = np.abs(X[:, 2, None] - A @ planes.T)
    keep = residual[:, np.argmax(np.sum(residual < 0.035, axis=0))] < 0.035
    for _ in range(3):
        if keep.mean() < 0.5:
            raise RuntimeError("No dominant static ground surface")
        coeff = np.linalg.lstsq(A[keep], X[keep, 2], rcond=None)[0]
        keep = np.abs(X[:, 2] - A @ coeff) < 0.035
    return coeff, keep


def plane_check(samples):
    """Legacy Fleet30 evaluator API. Never feed ground back into its visual run."""
    coeff, keep = fit_plane(samples)
    d = np.linalg.norm(coeff[:2])
    return {
        "fitted_mount_height_m": float(-coeff[2] / np.hypot(1, d)),
        "fitted_mount_tilt_deg": float(np.rad2deg(np.arctan(d))),
        "plane_inlier_fraction": float(keep.mean()),
    }


def scan_fit(xyzi):
    """Use a broad fixed patch in front of the rig, without an expected mounting height."""
    xyz = xyzi[:, :3].astype("d")
    x, y, z = xyz.T
    patch = xyz[(abs(x) < 18) & (y < -10) & (y > -40) & (z < 0)]
    require(len(patch) >= 500, "Too few ground candidates")
    # Equal sample budgets per time, 192 seeded hypotheses as in the evaluator.
    if len(patch) > 3500:
        patch = patch[np.linspace(0, len(patch) - 1, 3500).astype(int)]
    coeff, mask = fit_plane([patch])
    require(mask.mean() >= 0.5, "No dominant ground plane")
    ground = patch[mask]
    require(
        np.linalg.svd(ground[:, :2] - ground[:, :2].mean(0), compute_uv=False)[1]
        / np.sqrt(len(ground))
        > 1.0,
        "Insufficient ground footprint",
    )
    n = np.r_[-coeff[:2], 1.0]
    height = -coeff[2] / np.linalg.norm(n)
    n /= np.linalg.norm(n)
    require(height > 0 and n[2] > 0.85, "Unexpected ground direction or position")
    return {
        "normal": n.tolist(),
        "height_m": float(height),
        "inliers": int(mask.sum()),
        "candidates": len(patch),
        "median_residual_m": float(np.median(abs(ground @ n + height))),
    }


def consensus(fits):
    """Require a stationary rig and agreement across independent time bins."""
    good = [f for f in fits if "normal" in f]
    require(
        len(good) >= max(3, int(np.ceil(len(fits) * 0.7))),
        "Insufficient ground estimates over time",
    )
    normals = np.array([f["normal"] for f in good])
    heights = np.array([f["height_m"] for f in good])
    normal = np.median(normals, axis=0)
    normal /= np.linalg.norm(normal)
    height = float(np.median(heights))
    deviation = np.rad2deg(np.arccos(np.clip(normals @ normal, -1.0, 1.0)))
    require(
        np.max(deviation) <= 0.3 and np.max(abs(heights - height)) <= 0.10,
        "Inconsistent ground estimates across sweeps",
    )
    return {
        "normal": normal.tolist(),
        "height_m": height,
        "tilt_deg": float(np.degrees(np.arccos(normal[2]))),
        "max_normal_deviation_deg": float(deviation.max()),
        "height_range_m": [float(heights.min()), float(heights.max())],
        "samples": fits,
    }
