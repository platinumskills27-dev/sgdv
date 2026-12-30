"""Project stand-space points back into each raw distorted camera frame."""

import cv2 as cv
import numpy as np

from field.lidar import require


class Mapper:
    def __init__(self, d, audit):
        self.d = d
        self.L = np.array(audit["T_stand_from_lidar"])
        self.C = np.linalg.inv(audit["T_stand_from_camera"])
        require(
            np.allclose(self.C @ self.L, d.T, atol=1e-7), "Mismatched physical poses"
        )
        self.K = d.K
        self.D = d.D
        self.zbuf = np.full((3000 * 4096,), np.inf, dtype=np.float32)

    def frame(self, i):
        xyz, keys = self.d.scan(i)
        p = cv.transform(xyz[:, None, :], self.L[:3])[:, 0, :]
        cam = cv.transform(p[:, None, :], self.C[:3])[:, 0, :]
        a, b, z = cam.T
        sel = np.flatnonzero((z > 0.1) & (abs(a) < z * 0.73) & (abs(b) < z * 0.62))
        q = cam[sel]
        x, y = (q[:, :2] / q[:, 2:]).T
        k1, k2, p1, p2, k3 = self.D.astype("f")
        ss = x * x + y * y
        radial = 1 + ss * (k1 + ss * (k2 + ss * k3))
        t = 2 * (p1 * y + p2 * x)
        u = np.rint(self.K[0, 0] * (x * (radial + t) + p2 * ss) + self.K[0, 2]).astype(
            "i"
        )
        v = np.rint(self.K[1, 1] * (y * (radial + t) + p1 * ss) + self.K[1, 2]).astype(
            "i"
        )
        inside = (u >= 0) & (v >= 0) & (u < 4096) & (v < 3000)
        pix = v[inside] * 4096 + u[inside]
        idx = sel[inside]
        depths = z[idx]
        np.minimum.at(self.zbuf, pix, depths)
        keep = self.zbuf[pix] == depths
        self.zbuf[pix] = np.inf
        require(keep.any(), "No valid RGB projection")
        return p, keys, idx[keep], pix[keep], len(pix)
