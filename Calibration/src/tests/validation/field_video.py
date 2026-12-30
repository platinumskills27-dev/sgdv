"""Optional offline, synchronized diagnostic replay of a completed field run."""

import argparse
import json
import subprocess
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from algorithm.lidar import STEP_US, digest, require

cv.setNumThreads(1)
WIDTH, HEIGHT = 860, 600
GRID = np.array(
    [[[x, -90, 0], [x, 90, 0]] for x in range(-35, 136, 5)]
    + [[[-35, y, 0], [135, y, 0]] for y in range(-90, 91, 5)]
)


def frame_indices(video, run):
    sync = run["sync"]
    log = video.with_name("frames.jsonl")
    require(
        sync
        and digest(video) == sync["video_sha256"]
        and digest(log) == sync["frames_sha256"],
        "Expected the linked original RGB recording",
    )
    times = []
    with log.open() as f:
        for line in f:
            data = json.loads(line)
            require(
                data[0] == len(times) and data[-1]["boot"] == sync["boot"],
                "Clock mismatch",
            )
            times.append(data[-1]["utc_ns"])
    times = np.array(times)
    require(np.all(np.diff(times) > 0), "Non-monotonic source times")
    window = run["window"]
    begin = (window["epoch_us"] + window["start_offset_us"]) * 1000
    mid = begin + np.arange(window["sweeps"]) * STEP_US * 1000 + STEP_US * 500
    j = times.searchsorted(mid).clip(1, len(times) - 1)
    ix = np.where(abs(mid - times[j - 1]) <= abs(times[j] - mid), j - 1, j)
    require(
        np.all(np.diff(ix) > 0) and np.max(abs(times[ix] - mid)) < STEP_US * 500,
        "Missing RGB match for sweep",
    )
    return ix


def perspective(xyzi, pose, t):
    # Move only the observer. The cloud is already in surveyed-by-click coordinates.
    blend = np.clip((t - 15) / 45, 0, 1)
    blend = blend**2 * (3 - 2 * blend)
    orbit = np.clip((t - 60) / 60, 0, 1)
    orbit = orbit**2 * (3 - 2 * orbit)
    az, el = np.radians([57 - 34 * blend - 40 * orbit, 36 - 13 * blend - 8 * orbit])
    ca, sa, ce, se = np.cos(az), np.sin(az), np.cos(el), np.sin(el)
    rot = np.array([[sa, -ca, 0], [-se * ca, -se * sa, -ce], [ce * ca, ce * sa, -se]])
    mix = np.sin(np.pi * blend)
    target = np.array(
        [
            40 - 26 * blend + 10 * mix,
            17 - 19 * blend - 5 * mix + 4 * orbit,
            1 + 1.5 * blend,
        ]
    )

    def project(v):
        q = (np.asarray(v) - target) @ rot.T
        return np.rint(
            q[..., :2] * (1000 / np.maximum(1, 174 - 110 * blend + q[..., 2:]))
            + [WIDTH / 2, HEIGHT / 2]
        ).astype("i")

    im = np.full((HEIGHT, WIDTH, 3), (35, 23, 11), np.uint8)
    cv.polylines(im, list(project(GRID)), False, (67, 49, 28), 1, cv.LINE_AA)
    x, y, z, _ = xyzi.T
    m = (x > -20) & (x < 125) & (abs(y) < 82) & (z > -0.25) & (z < 30)
    p = xyzi[m, :3]
    a, b = project(p).T
    keep = (a >= 0) & (a < WIDTH) & (b >= 0) & (b < HEIGHT)
    low = p[:, 2] <= 0.15
    k = keep & low
    im[b[k], a[k]] = (100, 72, 48)
    pts = pose["points_stand_m"]
    cv.line(im, project([0, 0, 0]), project(pts["X"]), (69, 195, 244), 2, cv.LINE_AA)
    for key in ("A", "B"):
        if key in pts:
            cv.line(
                im, project(pts[key]), project(pts["O"]), (69, 195, 244), 3, cv.LINE_AA
            )
    cv.circle(im, project(pts["O"]), 6, (69, 195, 244), 2, cv.LINE_AA)
    sensor = np.array(pose["t_stand_from_lidar_m"])
    o = project(sensor)
    cv.line(im, o, project(sensor * [1, 1, 0]), (186, 215, 85), 2, cv.LINE_AA)
    cv.circle(im, o, 5, (186, 254, 89), 2, cv.LINE_AA)
    cv.putText(im, "CAM / OT128", o + [10, -6], 0, 0.43, (211, 250, 125), 1, cv.LINE_AA)
    g = keep & ~low
    idx = np.flatnonzero(g)
    idx = idx[np.argsort(p[idx] @ rot[2])[::-1]]
    dots = np.zeros_like(im)
    dots[b[idx], a[idx]] = np.column_stack(
        [
            np.interp(p[idx, 2], [0, 2, 4, 7, 12], v)
            for v in [
                [250, 204, 244, 95, 72],
                [175, 245, 250, 221, 132],
                [52, 69, 190, 255, 255],
            ]
        ]
    )
    cv.dilate(dots, cv.getStructuringElement(cv.MORPH_CROSS, (3, 3)), dst=dots)
    cv.copyTo(dots, dots[:, :, 1], im)
    return im


def header(run, pose, folder, font):
    im = Image.new("RGB", (1280, 720), "#09121d")
    d = ImageDraw.Draw(im)

    def label(x, y, txt, size=18, color="#e2f0ff"):
        d.text(
            (x, y),
            txt,
            font=ImageFont.truetype(str(font), size),
            fill=color,
            anchor="lm",
        )

    label(
        20,
        37,
        run["airport"] + "  /  " + run["stand"] + "    现场点云 · 人工位姿复核",
        25,
    )
    counted = run.get("match_scope") == "stop_count_only"
    message = "人工解算  /  待复核"
    if counted:
        num = run["observed_count"] if run["observed_count"] is not None else "?"
        message = f"停止线 {num} / {run['expected_count']} 条  ·  人工待复核"
    label(
        560,
        37,
        "模板核对未通过  /  仅供复核" if run["status"] == "match_failed" else message,
        20,
        "#ffc367",
    )
    label(900, 88, "同步实拍与雷达回投")
    label(900, 407, "停止区 · 关键帧")
    label(
        900,
        663,
        "青色为人工标记，绿色圆圈为实测交点"
        if counted
        else "青色为人工标记，黄色虚线为库内模板",
        16,
        "#ffd193",
    )
    label(
        20,
        697,
        "雷达拟合高度  {:.3f} m      网格  5 m      黄色实线为人工标记      点云按离地高度着色".format(
            pose["t_stand_from_lidar_m"][2]
        ),
        16,
        "#a5c5dd",
    )
    out = np.array(im)[:, :, ::-1].copy()
    detail = cv.imread(str(folder / "detail.png"))
    out[430:630, 900:1260] = cv.resize(detail, (360, 200), interpolation=cv.INTER_AREA)
    return out


def render(args, *, detail_folder=None):
    review = args.run / "review"
    run = json.loads((args.run / "run.json").read_text())
    require(
        run["status"] in ("match_failed", "manual_review") and run["clouds"] == "all",
        "Need a complete --export-clouds run",
    )
    pose = json.loads((review / "manual_pose.json").read_text())
    require(
        pose["algorithm_sha256"] == run["algorithm_sha256"]
        and pose["match"]["status"] == run["match_status"],
        "Mixed run files",
    )
    camera = json.loads((review / "camera.json").read_text())
    T = np.linalg.inv(pose["T_stand_from_camera"])
    K, D = np.array(camera["K"]), np.array(camera["distortion"])
    indices = frame_indices(args.video, run)
    bg = header(run, pose, detail_folder or review, args.font)
    require(
        not args.output.exists() and args.output.suffix == ".mp4",
        "Choose a new .mp4 output",
    )
    cap = cv.VideoCapture(str(args.video), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 4])
    require(cap.isOpened() and cap.set(1, float(indices[0])), "Cannot open video")
    temp = args.output.with_suffix(".part.mp4")
    cmd = [
        str(args.ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1280x720",
        "-r",
        "10",
        "-i",
        "-",
        "-an",
        "-threads",
        "4",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
        pos = indices[0]
        for i, j in enumerate(indices):
            while pos <= j:
                require(cap.grab(), "Missing camera frame")
                pos += 1
            ok, frame = cap.retrieve()
            require(
                ok
                and int(cap.get(1)) == j + 1
                and list(frame.shape[:2][::-1]) == camera["image_size"],
                "Frame or stream mismatch",
            )
            points = np.load(review / "clouds" / f"{i:06d}.npy", allow_pickle=False)
            out = bg.copy()
            out[74:674, 20:880] = perspective(points, pose, i / 10)
            small = cv.resize(frame, (360, 264), interpolation=cv.INTER_AREA)
            small = cv.convertScaleAbs(small, alpha=1.22)
            q = points[points[:, 2] > 0.15, :3] @ T[:3, :3].T + T[:3, 3]
            q = q[q[:, 2] > 2]
            if len(q):
                uv = cv.projectPoints(q, np.zeros(3), np.zeros(3), K, D)[0].reshape(
                    -1, 2
                )
                a, b = (
                    np.floor((uv + 0.5) * [360, 264] / camera["image_size"])
                    .astype(int)
                    .T
                )
                k = (a >= 0) & (b >= 0) & (a < 360) & (b < 264)
                small[b[k], a[k]] = (218, 240, 88)
            out[112:376, 900:1260] = small
            t = run["window"]["start_offset_us"] / 1e6 + i / 10
            cv.putText(
                out,
                f"{int(t // 60):02d}:{t % 60:04.1f}    10 Hz",
                (1020, 46),
                0,
                0.78,
                (214, 243, 105),
                2,
                cv.LINE_AA,
            )
            enc.stdin.write(out)
            if i % 200 == 0:
                print(i, len(indices), flush=True)
        enc.stdin.close()
        cap.release()
        require(enc.wait() == 0, "Encoder failed")
    temp.rename(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("video", "run", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument(
        "--font",
        type=Path,
        default=Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    )
    render(parser.parse_args())


if __name__ == "__main__":
    main()
