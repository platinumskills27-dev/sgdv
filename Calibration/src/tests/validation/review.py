"""Visual checks in the rectified pixel space, never used to alter calibration."""

import shutil
from html import escape

import cv2 as cv
import numpy as np

from algorithm.common import digest, require


def image(path, pixels):
    require(cv.imwrite(str(path), pixels), f"Unable to save {path.name}")


def project_returns(raw_points, T, K, ground_z):
    p = raw_points[:, :3].astype("d")
    q = p @ T[:3, :3].T + T[:3, 3]
    select = (q[:, 2] > 2) & (ground_z > 0.15)
    uv = q[select] @ K.T
    return np.rint(uv[:, :2] / uv[:, 2:]).astype(int)


def save_review(
    folder, source, rect, lens, model, pose, scan, *, ground_file="../ground.json"
):
    # The annotation page checks file bytes, not just decoded pixel values.
    suffix = source.suffix.lower()
    require(
        suffix in (".png", ".jpg", ".jpeg", ".webp"), "Unsupported raw frame file type"
    )
    original = folder / ("frame" + suffix)
    if source.resolve() != original.resolve():
        shutil.copyfile(source, original)
    require(
        digest(original) == pose["image_sha256"], "Source changed during calibration"
    )
    image(folder / "rectified.png", rect)
    view = rect.copy()
    pts = pose["points_rectified_px"]
    match = pose["match"]
    H = lens.K @ np.linalg.inv(pose["T_stand_from_camera"])[:3, [0, 1, 3]]
    h, w = view.shape[:2]
    if scan is not None:
        T = np.array(pose["T_stand_from_lidar"])
        z = scan[:, :3] @ T[2, :3] + T[2, 3]
        x, y = project_returns(scan, np.array(pose["T_camera_from_lidar"]), lens.K, z).T
        good = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        mask = np.zeros((h, w), np.uint8)
        mask[y[good], x[good]] = 255
        view[cv.dilate(mask, cv.getStructuringElement(cv.MORPH_CROSS, (3, 3))) != 0] = [
            240,
            205,
            243,
        ]

    def line(a, b, color, thickness):
        cv.line(
            view,
            tuple(np.rint(a).astype(int)),
            tuple(np.rint(b).astype(int)),
            color,
            thickness,
            cv.LINE_AA,
        )

    amber = (40, 185, 255)
    cyan = (226, 246, 38)
    for key, p in pts.items():
        if key != "O":
            line(pts["O"], p, cyan, 3)
    # Keep the reference overlay separate from the counted observations.
    observed_view = view.copy()
    for row in model["stop_lines"]:
        xy = np.array([[row["x_m"], y] for y in row["y_range_m"]])
        a, b = cv.perspectiveTransform(xy[None], H)[0]
        for step in range(0, 12, 2):
            line(a + (b - a) * step / 12, a + (b - a) * (step + 1) / 12, amber, 3)
        x, y = np.rint(a).astype(int)
        cv.putText(
            view, "S" + str(row["id"]), (x + 8, y - 7), 0, 0.6, amber, 2, cv.LINE_AA
        )
    image(folder / "template.png", view)
    view = observed_view
    for key, p in pts.items():
        center = tuple(np.rint(p).astype(int))
        cv.circle(view, center, 6, cyan, 2, cv.LINE_AA)
        cv.putText(
            view, key, (center[0] - 8, center[1] + 30), 0, 0.64, cyan, 2, cv.LINE_AA
        )
    positions = [p["x_m"] for p in match["visual"].get("observations", [])]
    for i, station in enumerate(positions, 1):
        point = cv.perspectiveTransform(np.array([[[station, 0.0]]]), H)[0, 0]
        u, v = np.rint(point).astype(int)
        green = (90, 255, 135)
        cv.circle(view, (u, v), 11, green, 3, cv.LINE_AA)
        cv.line(view, (u - 13, v), (u - 46, v), green, 2, cv.LINE_AA)
        cv.putText(view, str(i), (u - 70, v + 7), 0, 0.70, green, 2, cv.LINE_AA)
    image(folder / "review.png", view)
    x, y = np.rint(pts["O"]).astype(int)
    dx = max(180, w // 9)
    image(
        folder / "detail.png",
        view[max(0, y - dx) : min(h, y + dx // 3), max(0, x - dx) : min(w, x + dx)],
    )
    status = (
        "条数核对未通过 · 请勿部署"
        if match["reasons"]
        else "停止线条数一致 · 仍需人工复核"
    )
    count = match["observed_count"] if match["observed_count"] is not None else "不可用"
    distances = "、".join(f"{pos:.2f}" for pos in positions)
    summary = f"检出 {count} 条，模板 {match['expected_count']} 条。"
    if positions:
        summary += f" 交点相对人工原点的 X 坐标为 {distances} 米。"
    reason = escape("。".join(match["reasons"]))
    position = "，".join(f"{q:.3f}" for q in pose["t_stand_from_lidar_m"])
    name = escape(pose["airport"] + " / " + pose["stand"])
    lidar = (
        "浅粉点为同一时间窗内高于地面 15 cm 的雷达回波。"
        if scan is not None
        else "没有视频时间映射，未叠加雷达回波。"
    )
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} 现场标定复核</title>
<style>
body{{background:#0c1520;color:#e4eff5;font:16px/1.65 system-ui,sans-serif;margin:24px auto;width:min(94%,1180px)}}
h1{{font-size:24px;margin:0}}p{{margin:10px 0}}strong{{color:#ffca70}}b,a{{color:#50ede5}}
img{{width:100%;display:block;margin:10px 0}}button{{color:inherit;cursor:pointer;border:1px solid #52667a;border-radius:5px;padding:8px 14px;background:#1c3040}}
section{{display:grid;grid-template-columns:3fr 2fr;gap:24px;align-items:center}}
@media(max-width:760px){{section{{grid-template-columns:1fr}}}}
</style>
<h1>{name}　人工标定复核</h1>
<section><img src="detail.png" alt="停止区细节"><div>
<strong>{status}</strong><p>{summary}{reason}</p>
<p>雷达位置 (X, Y, Z) 约为 ({position}) 米。地面法向决定 Z 轴，原点取人工标记 O，正 X 从 O 指向 X。</p>
<p><b>青色实线</b>为人工标记，绿色圆圈为图像检出的停止线交点。切换到库内参考图可查看黄色虚线。长度、间距和机型均未核验。{lidar}</p>
<a href="manual_pose.json">查看人工解算记录</a>　<a href="{escape(ground_file)}">地面拟合</a></div></section>
<button onclick="showFrame('review')">实测交点</button> <button onclick="showFrame('template')">库内参考图</button> <button onclick="showFrame('rectified')">去畸变</button> <button onclick="showFrame('frame')">原始画面</button>
<a id="zoom" href="review.png" target="_blank"><img id="main" src="review.png" alt="整幅画面"></a>
<script>function showFrame(k){{document.querySelector('#main').src=document.querySelector('#zoom').href=k==='frame'?'{original.name}':k+'.png'}}</script>
</html>"""
    (folder / "index.html").write_text(html, encoding="utf-8")


def projection_document(ann, lens, model, pose):
    """Project from the solved metric chart to the original (distorted) UI pixels."""
    cam = np.linalg.inv(pose["T_stand_from_camera"])

    def original(xyz):
        xyz = np.asarray(xyz, dtype=float)
        q = xyz @ cam[:3, :3].T + cam[:3, 3]
        require(np.all(q[:, 2] > 0), "Template behind the camera")
        return (
            cv.projectPoints(q, np.zeros(3), np.zeros(3), lens.K, lens.D)[0]
            .reshape(-1, 2)
            .tolist()
        )

    bars = [
        {"id": r["id"], "ends": original([[r["x_m"], y, 0] for y in r["y_range_m"]])}
        for r in model["stop_lines"]
    ]
    span = pose["direction_span_m"]
    match = pose["match"]
    positions = [p["x_m"] for p in match.get("visual", {}).get("observations", [])]
    centers = original([[x, 0.0, 0.0] for x in positions]) if positions else []
    return {
        "schema": "vdgs.field-projection.v1",
        "annotation": ann,
        "algorithm_sha256": pose["algorithm_sha256"],
        "projection": {
            "axis": original([[0, 0, 0], [span, 0, 0]]),
            "stops": bars,
            "span_m": span,
            "endpoint_residual_px": {},
            "match_scope": match.get("scope"),
            "expected_count": match.get("expected_count"),
            "observed_count": match.get("observed_count"),
            "centers_px": centers,
            "height_m": pose["t_stand_from_lidar_m"][2],
            "reasons": pose["match"]["reasons"],
        },
    }
