"""Fixed virtual observer and synchronous camera inset."""

from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

AA = cv.LINE_AA
GOLD = (82, 204, 255)
MINT = (194, 236, 89)
CYAN = (255, 191, 70)
FONT = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")


def label(frame, text, xy, scale=0.47, color=(225, 231, 237)):
    cv.putText(frame, text, xy, cv.FONT_HERSHEY_SIMPLEX, scale, (23, 13, 8), 3, AA)
    cv.putText(frame, text, xy, cv.FONT_HERSHEY_SIMPLEX, scale, color, 1, AA)


class View:
    def __init__(self, d, audit):
        self.d = d
        self.audit = audit
        self.L = np.array(audit["T_stand_from_lidar"])
        self.C = np.array(audit["T_stand_from_camera"])
        az, el = np.deg2rad([58, 32])
        ca, sa, ce, se = np.cos(az), np.sin(az), np.cos(el), np.sin(el)
        self.rot = np.array(
            [[sa, -ca, 0], [-se * ca, -se * sa, -ce], [ce * ca, ce * sa, -se]],
            np.float32,
        )
        self.target = np.array([34, -1, 2], np.float32)
        frame = np.full((720, 1280, 3), (28, 19, 11), np.uint8)
        frame[70:652] = (39, 27, 17)
        for i in range(-80, 146, 5):
            for seg in [[[i, -65, 0], [i, 65, 0]], [[-42, i, 0], [134, i, 0]]]:
                cv.line(
                    frame,
                    *self.project(np.array(seg)),
                    (72, 55, 40) if i % 20 == 0 else (51, 39, 28),
                    1,
                    AA,
                )
        frame[:70] = (30, 19, 10)
        frame[652:] = (30, 19, 10)
        im = Image.fromarray(frame[:, :, ::-1])
        pen = ImageDraw.Draw(im)

        def txt(x, y, s, size, col):
            pen.text(
                (x, y),
                s,
                font=ImageFont.truetype(str(FONT), size, index=2),
                fill=col,
                anchor="lm",
            )

        txt(25, 33, "ZHEC   /   346", 27, "#f5fcff")
        txt(
            239,
            33,
            "第 " + d.reg.name + " 组    ·    机位坐标系下的点云与像素对齐",
            23,
            "#9fcedd",
        )
        txt(26, 684, "原图像素着色", 18, "#edf2ff")
        txt(165, 684, "蓝灰  视野外点云", 18, "#84a5bf")
        txt(350, 684, "黄线  图像识别", 18, "#ffcc52")
        txt(518, 684, "网格  5 m", 18, "#a3bacb")
        txt(644, 684, f"OT128  高度 {self.L[2, 3]:.3f} m", 18, "#59ecc2")
        txt(
            855,
            684,
            "中心线残差中位数 {:.3f} m".format(audit["line_fit_median_abs_m"]),
            18,
            "#aecee5",
        )
        txt(1110, 684, "停止线  3 / 3", 18, "#ffcc52")
        self.bg = np.array(im)[:, :, ::-1].copy()
        self.cam = np.linalg.inv(self.C)
        self.frame_label = "RGB   /   4096 x 3000"
        self.dots = np.array(
            [
                [0, 0],
                [-1, 0],
                [1, 0],
                [0, -1],
                [0, 1],
                [-1, -1],
                [1, 1],
                [-1, 1],
                [1, -1],
                [2, 0],
                [0, 2],
                [-2, 0],
                [0, -2],
            ],
            int,
        )
        self.corners = []
        for line in audit["markings"]:
            points = np.array(line["ends"]) @ self.cam[:3, :3].T + self.cam[:3, 3]
            uv = cv.projectPoints(points, np.zeros(3), np.zeros(3), d.K, d.D)[0][
                :, 0, :
            ]
            self.corners.append(uv)
        u, v = self.corners[0][0]
        self.xy = np.clip(
            np.rint([u - 230, v - 176]), [0, 0], [4096 - 460, 3000 - 240]
        ).astype(int)

    def project(self, p):
        q = (p - self.target) @ self.rot.T
        return np.rint(
            q[..., :2] * (1420 / np.maximum(1, 232 + q[..., 2:])) + [510, 389]
        ).astype("i")

    def draw(self, raw, p, idx, pix, i):
        frame = self.bg.copy()
        x, y, z = p.T
        mask = (
            (x >= min(-35, self.L[0, 3] - 5))
            & (x < 150)
            & (abs(y) < 82)
            & (z > -0.15)
            & (z < 27)
        )
        keep = np.flatnonzero(mask)
        xy = self.project(p[keep])
        inside = (xy[:, 0] > 3) & (xy[:, 0] < 1276) & (xy[:, 1] > 74) & (xy[:, 1] < 647)
        keep = keep[inside]
        xy = xy[inside]
        colors = np.full((len(p), 3), (106, 80, 55), np.uint8)
        colors[idx] = raw.reshape(-1, 3)[pix]
        low = z[keep] < 0.20
        a, b = xy[low].T
        frame[b, a] = colors[keep[low]]
        elevated = keep[~low]
        pts = xy[~low]
        order = np.argsort(p[elevated] @ self.rot[2])[::-1]
        uv = pts[order, None, :] + self.dots
        a, b = uv.reshape(-1, 2).T
        frame[b, a] = np.repeat(colors[elevated[order]], len(self.dots), axis=0)
        for line in self.audit["markings"]:
            cv.line(frame, *self.project(np.array(line["ends"])), GOLD, 2, AA)
        zero = self.project(np.zeros(3))
        cv.circle(frame, zero, 7, GOLD, 1, AA)
        label(frame, "O / 346", zero + [-18, 31], 0.48, GOLD)
        for direction, color, text in [
            ([12, 0, 0], GOLD, "+X"),
            ([0, 9, 0], CYAN, "+Y"),
            ([0, 0, 7], MINT, "+Z"),
        ]:
            j = self.project(np.array(direction))
            cv.arrowedLine(frame, zero, j, color, 1, AA, tipLength=0.12)
            label(frame, text, j + [3, -3], 0.4, color)
        for T, name, color, offset, axis in [
            (self.L, "OT128", MINT, [-44, 34], -self.L[:3, 1]),
            (self.C, "CAM", CYAN, [-48, -21], self.C[:3, 2]),
        ]:
            pt = T[:3, 3]
            center = self.project(pt)
            cv.line(frame, center, self.project(pt * [1, 1, 0]), color, 1, AA)
            cv.arrowedLine(
                frame,
                center,
                self.project(pt + axis * 11),
                color,
                2,
                AA,
                tipLength=0.14,
            )
            cv.circle(frame, center, 5, color, 1, AA)
            cv.line(frame, center, center + np.array(offset) // 2, color, 1, AA)
            label(frame, name, center + offset, 0.46, color)
        frame[86:284, 21:291] = cv.resize(
            raw, (270, 198), interpolation=cv.INTER_LINEAR
        )
        cv.rectangle(frame, (20, 85), (291, 284), (130, 107, 80), 1)
        label(frame, self.frame_label, (24, 304), 0.43)
        u, v = self.xy
        crop = raw[v : v + 240, u : u + 460].copy()
        for line in self.corners:
            cv.line(crop, *np.rint(line - self.xy).astype("i"), GOLD, 2, AA)
        frame[116:236, 303:533] = cv.resize(
            crop, (230, 120), interpolation=cv.INTER_AREA
        )
        label(frame, "REPROJECTION / S1-S3", (304, 256), 0.43, GOLD)
        label(frame, f"{len(pix):,} RGB POINTS", (793, 43), 0.54, MINT)
        label(
            frame, f"{i // 600:02d}:{i % 600 / 10:04.1f}  /  01:30.0", (1056, 43), 0.57
        )
        cv.line(frame, (0, 652), (round(1279 * (i + 1) / 900), 652), MINT, 2)
        return frame
