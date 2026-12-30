"""Inspect the saved run without reading any current stand or camera configuration."""

import json
import shutil
from html import escape

import cv2 as cv
import numpy as np

from algorithm.cameras.undistort import Rectifier, load_frame
from algorithm.common import digest, require

from .check import check_clouds, check_product, read, verify_files


def write(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def manual_review(folder, out, run, doc):
    """Use only frozen evidence. A failed run can have a diagnostic manual pose."""
    from .review import projection_document, save_review

    evidence = folder / "review"
    pose = read(evidence / "manual_pose.json")
    camera = read(evidence / "camera.json")
    ann = read(evidence / "annotation.json")
    frame = evidence / run["frame_file"]
    rows = ann["template"]["layouts"][pose["layout_id"]]["stop_lines"]
    require(
        ann["stand"] == pose["stand"] == run["stand"]
        and ann["airport"] == pose["airport"] == run["airport"]
        and pose["algorithm_sha256"] == run["algorithm_sha256"]
        and pose["match"]["status"] == run["match_status"]
        and not pose["approved"]
        and digest(frame) == ann["source"]["sha256"] == pose["image_sha256"],
        "Mixed manual inputs",
    )
    if doc is not None:
        require(
            pose == read(folder / "extrinsics.json")
            and doc["stand_line"]["template_stops"] == rows
            and all(camera[key] == value for key, value in doc["camera"].items()),
            "Different camera, template or pose in evidence",
        )
    raw = load_frame(frame, None)
    lens = Rectifier(
        evidence / "camera.json", stream=camera["stream"], size=raw.shape[1::-1]
    )
    synced = run["sync"] is not None
    scan = (
        np.load(evidence / "synchronized_lidar.npy", allow_pickle=False)
        if synced
        else None
    )
    if out != evidence:
        shutil.copyfile(evidence / "manual_pose.json", out / "manual_pose.json")
        shutil.copyfile(folder / "ground.json", out / "ground.json")
    model = {"stop_lines": rows}
    write(out / "projection.json", projection_document(ann, lens, model, pose))
    save_review(
        out,
        frame,
        lens.frame(raw),
        lens,
        model,
        pose,
        scan,
        ground_file="../ground.json" if out == evidence else "ground.json",
    )
    return pose


def preview(folder, out, run, doc):
    """Read transformed points only, without estimating a new transformation."""
    pose = manual_review(folder, out, run, doc)
    checks = check_clouds(folder, run, pose)
    if doc is not None:
        raw = pose["points_raw_px"]["O"]
        origin = check_product(doc)["origin_raw_uv_px"]
        delta = float(np.linalg.norm(np.asarray(raw) - origin))
        require(delta < 0.05, "Optical origin and annotation disagree")
        checks["origin_round_trip_px"] = delta
    from .field_video import perspective

    clouds = folder / "review/clouds"
    idx = run["window"]["sweeps"] // 2
    points = np.load(clouds / f"{idx:06d}.npy", allow_pickle=False)
    require(
        cv.imwrite(str(out / "mapping.png"), perspective(points, pose, idx / 10)),
        "Unable to write 3D view",
    )
    return checks


def inspect_run(folder, out):
    run = read(folder / "run.json")
    doc = verify_files(folder, run)
    checks = check_product(doc) if doc else {}
    if run["mode"] == "manual":
        checks.update(preview(folder, out, run, doc))
    else:
        for name in ("frame.png", "review.png"):
            shutil.copyfile(folder / name, out / name)
        if doc:
            pose = read(folder / "extrinsics.json")
            require(
                pose["review"]["image_size"] == doc["camera"]["image_size"],
                "Resolution mismatch",
            )
            uv = np.array(pose["centerline_uv"][0])
            delta = float(np.linalg.norm(uv - checks["origin_raw_uv_px"]))
            require(delta < 0.05, "Optical origin and centerline disagree")
            checks["origin_round_trip_px"] = delta
        title = escape(f"{run['airport']} / {run['stand']}")
        (out / "index.html").write_text(
            f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} 自动标定复核</title>
<style>body{{margin:3% auto;width:min(94%,1350px);font:16px system-ui;background:#0c1520;color:#e4eff5}}img{{width:100%}}a{{color:#50ede5}}</style>
<h1>{title} 自动标定复核</h1><p>仅检查图像、坐标变换和条数记录。未校验外部真值。 <a href="frame.png">打开原图</a></p>
<img src="review.png" alt="图像检测结果"></html>""",
            encoding="utf-8",
        )
    return {
        "schema": "vdgs.validation.v1",
        "airport": run["airport"],
        "stand": run["stand"],
        "mode": run["mode"],
        "status": "consistent" if doc else "match_failed",
        "calibration_sha256": run.get("calibration_sha256"),
        "algorithm_sha256": run["algorithm_sha256"],
        "source_run_sha256": digest(folder / "run.json"),
        "approved": False,
        "independent_ground_truth_verified": False,
        "checks": checks,
    }


def add_links(out, video):
    page = out / "index.html"
    links = [
        ("validation.json", "核对数据"),
        ("mapping.png", "三维点云"),
        ("review.mp4", "同步回放"),
    ]
    menu = "　".join(
        f'<a href="{name}">{label}</a>'
        for name, label in links
        if (out / name).exists()
    )
    block = f"<p>{menu}</p>"
    if (out / "mapping.png").is_file():
        block += (
            '<h2>三维点云与人工机位线</h2><img src="mapping.png" alt="中间时刻的点云">'
        )
    if video:
        block += '<video controls preload="metadata" style="width:100%" src="review.mp4"></video>'
    page.write_text(
        page.read_text().replace("</html>", block + "</html>"), encoding="utf-8"
    )
