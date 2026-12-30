"""Airport-specific image-only calibration entry point. No annotations or LiDAR input required."""

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

if __package__:
    from . import vision
else:
    import vision

ROOT = Path(__file__).resolve().parent
RUNTIME_FILES = (
    "calibrate.py",
    "vision.py",
    "sensors.json",
    "fleet30.json",
)
DEFAULT_AIRPORT = "ZBAA"
AIRPORT_SCENES = {"ZBAA": "PEK_332_Cycles.blend", "ZHEC": "ZHEC.blend"}


def library_path(airport=DEFAULT_AIRPORT):
    """Resolve only the selected airport, independently of the current directory."""
    if airport not in AIRPORT_SCENES:
        raise ValueError(f"Unknown airport: {airport}")
    return (
        ROOT.parents[1]
        / "management/airports"
        / airport
        / "Reg/StandLibrary/stand_library.json"
    )


def input_airport(path, airport=None):
    """A known <ICAO>/Cal tree disambiguates numeric stands. Other paths retain PEK defaults."""
    for parent in Path(path).absolute().parents:
        if parent.name == "Cal" and parent.parent.name in AIRPORT_SCENES:
            owner = parent.parent.name
            if airport is not None and owner != airport:
                raise ValueError(f"Input belongs to {owner}, requested {airport}")
            return owner
    return DEFAULT_AIRPORT if airport is None else airport


def deployment_files(airport=DEFAULT_AIRPORT):
    return (*(ROOT / name for name in RUNTIME_FILES), library_path(airport))


def fingerprint(airport=DEFAULT_AIRPORT):
    return hashlib.sha256(
        b"".join(path.read_bytes() for path in deployment_files(airport))
    ).hexdigest()


def read_video(path, model, indices, *, full=False):
    cap = cv.VideoCapture(str(path))
    frames, hashes = [], []
    x, y = model["origin_px"]
    w, h = model["roi_size"]
    try:
        if not cap.isOpened():
            raise ValueError(f"Cannot open {path}")
        for k in indices:
            if not cap.set(cv.CAP_PROP_POS_FRAMES, int(k)):
                raise ValueError(f"Cannot seek to frame {k}")
            ok, frame = cap.read()
            if not ok or int(cap.get(cv.CAP_PROP_POS_FRAMES)) != k + 1:
                raise ValueError(f"Frame {k} missing")
            if list(frame.shape[:2][::-1]) != model["image_size"]:
                raise ValueError("Video size does not match intrinsic calibration")
            hashes.append(hashlib.sha256(frame).hexdigest())
            frames.append(frame if full else frame[y : y + h, x : x + w].copy())
    finally:
        cap.release()
    return np.stack(frames), hashes


def lookup(stand=None, *, airport=DEFAULT_AIRPORT):
    """A gate number selects local paint geometry, never the sensor transformation."""
    library = json.loads(library_path(airport).read_text())
    if library.get("source", {}).get("scene") != AIRPORT_SCENES[airport]:
        raise ValueError(f"Stand library does not belong to {airport}")
    if library["unit"] != "m":
        raise ValueError("Expected a metric stand library")
    if stand is not None:
        stand = str(stand).strip().upper()
        if airport == "ZBAA" and stand.isdigit():
            stand = "G" + stand
        if stand not in library["stands"]:
            raise ValueError(f"Stand not in library: {airport}/{stand}")
        key = library["stands"][stand]["layout_id"]
    elif len(library["layouts"]) == 1:
        key = next(iter(library["layouts"]))
    else:
        raise ValueError("A stand ID is required for multiple templates")
    lines = library["layouts"][key]["stop_lines"]
    if not lines or any(r["id"] != j + 1 for j, r in enumerate(lines)):
        raise ValueError("Expected consecutive stop line IDs starting at 1")
    if lines[0]["x_m"] != 0 or any(
        a["x_m"] >= b["x_m"] for a, b in itertools.pairwise(lines)
    ):
        raise ValueError("Expected increasing stop positions from the terminal origin")
    return {
        "stand": stand,
        "layout_id": key,
        "stop_lines": lines,
        "stations_m": [r["x_m"] for r in lines],
        "widths_m": [r["y_range_m"][1] - r["y_range_m"][0] for r in lines],
    }


def project_fit(model, pose):
    """Project exactly the accepted markings into the original, uncropped BGR frame."""
    camera = np.linalg.inv(pose["T_stand_from_camera"])
    projection = np.asarray(model["K"]) @ camera[:3]
    result = []
    for line in pose["markings"]:
        p = np.c_[line["ends"], np.ones(2)] @ projection.T
        uv = p[:, :2] / p[:, 2:] - 0.5
        result.append({"id": line["id"], "uv": uv.tolist()})
    return result


def frame_quality(model, frames, median, trace):
    """Rank only for display. No per-frame solve, fit residual, label or GT is used."""
    mask = np.zeros(median.shape[:2], np.uint8)
    segments = [p["uv"] for p in trace.get("peaks", [])] + trace.get("extra_uv", [])
    if trace.get("axis_uv"):
        segments.append(trace["axis_uv"])
    for uv in segments:
        a, b = np.rint(np.asarray(uv) - model["origin_px"]).astype("i")
        cv.line(mask, a, b, 1, 9)
    if not mask.any():
        mask[:] = 1
    use = mask.astype(bool)
    values = []
    for frame in frames:
        b, g, r = cv.split(frame.astype("f"))
        yellow = (r + g) * 0.5 - b
        local = yellow - cv.GaussianBlur(yellow, (0, 0), 2)
        contrast = np.clip(local[use] / 18, 0, 1).mean()
        gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
        edge = cv.magnitude(
            cv.Sobel(gray, cv.CV_32F, 1, 0), cv.Sobel(gray, cv.CV_32F, 0, 1)
        )
        sharpness = np.clip(edge[use] / 120, 0, 1).mean()
        # Penalize transient occlusion most at the paint and less in the surrounding ROI.
        diff = np.clip(np.abs(frame - median) / 50, 0, 1)
        change = 0.8 * diff[use].mean() + 0.2 * diff.mean()
        values.append(float(0.45 * contrast + 0.20 * sharpness + 0.35 * (1 - change)))
    return values


def review_box(model, trace):
    """Common crop for the unpainted, observed and fitted detail views."""
    w, h = model["image_size"]
    segments = [p["uv"] for p in trace.get("peaks", [])] + trace.get("extra_uv", [])
    segments += [p["uv"] for p in trace.get("fit", []) if p["id"]]
    if not segments:
        segments = (
            [trace["axis_uv"]]
            if trace.get("axis_uv")
            else [[model["origin_px"], np.add(model["origin_px"], model["roi_size"])]]
        )
    xy = np.asarray(segments).reshape(-1, 2)
    mid = (xy.min(0) + xy.max(0)) * 0.5
    dx, dy = np.ptp(xy, axis=0)
    unit = min(w // 8, h // 5, max(9, int(np.ceil(max(dx / 5.0, dy / 3.0)))))
    size = np.array([unit * 8, unit * 5])
    corner = np.clip(np.rint(mid - size * 0.5), 0, [w, h] - size).astype(int)
    return np.r_[corner, corner + size].tolist()


def review_image(model, frame, info, match):
    """One audit PNG. Full-size source plus aligned crops with no invented detections."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError(
            "Install the project Pillow dependency for review PNGs"
        ) from exc

    ink, paper, muted = "#102b3d", "#f5f8fa", "#526c7a"
    cyan, gold, red = "#42ffe2", "#ffd055", "#ff665a"
    ok = match["status"] == "matched"
    try:
        ImageFont.truetype("NotoSansCJK-Regular.ttc", 18, index=2)
        chinese = True
    except OSError:
        chinese = False

    def tr(zh, en):
        return zh if chinese else en

    fonts = {}

    def font(px):
        if px not in fonts:
            fonts[px] = (
                ImageFont.truetype("NotoSansCJK-Regular.ttc", px, index=2)
                if chinese
                else ImageFont.load_default(size=px)
            )
        return fonts[px]

    canvas = Image.new("RGB", (1920, 1320), ink)
    pen = ImageDraw.Draw(canvas)

    def text(x, y, s, color="white", px=20, anchor="lm"):
        pen.text((x, y), s, font=font(px), fill=color, anchor=anchor)

    src = Image.fromarray(cv.cvtColor(frame, cv.COLOR_BGR2RGB))
    canvas.paste(src, (0, 80))
    trace = info["pixels"]
    box = info["crop_xyxy"]
    crop = src.crop(box).resize((640, 400), Image.Resampling.BILINEAR)
    for x in (0, 640, 1280):
        canvas.paste(crop, (x, 860))
    scale = 640 / (box[2] - box[0])

    def stroke(uv, color, panel=None, label=None, axis=False):
        pts = np.array(uv, dtype=float)
        if panel is None:
            pts[:, 1] += 80
            width = 1
        else:
            pts = (pts - box[:2] + 0.5) * scale - 0.5
            visible, a, b = cv.clipLine((0, 0, 640, 400), *np.rint(pts).astype("i"))
            if not visible:
                return
            pts = np.asarray([a, b]) + [panel * 640, 860]
            width = 2
        a, b = map(tuple, np.rint(pts).astype(int))
        if axis and panel is not None:
            for t in np.arange(0, 1, 0.055):
                xy = pts[0] + (pts[1] - pts[0]) * np.array([[t], [min(t + 0.034, 1)]])
                pen.line([tuple(p) for p in xy], fill=color, width=width)
        else:
            pen.line((a, b), fill=color, width=width)
        if label:
            for x, y in [a, b]:
                pen.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color, outline=ink)
            x, y = max(a, b)
            return (x, y, label, color)

    def detail(panel, axis, segs):
        if axis:
            stroke(axis, "#e8faff", panel, axis=True)
        tags = []
        for uv, color, name in segs:
            tag = stroke(uv, color, panel, name)
            if tag:
                tags.append(tag)
        if not tags:
            return
        # Route leaders outside the paint; preserve vertical order of the labels.
        tags.sort(key=lambda t: t[1])
        tx = min((panel + 1) * 640 - 52, max(t[0] for t in tags) + 29)
        y0 = int(np.mean([t[1] for t in tags])) - (len(tags) - 1) * 16
        y0 = max(878, min(y0, 1240 - 32 * (len(tags) - 1)))
        for i, (x, y, name, color) in enumerate(tags):
            ty = y0 + i * 32
            if tx - x > 14:
                pen.line((x + 9, y, tx - 4, ty), fill="#afc4d0", width=1)
            pen.rounded_rectangle((tx, ty - 13, tx + 43, ty + 13), 4, fill=ink)
            text(tx + 21, ty, name, color, 17, "mm")

    observed = [(p["uv"], cyan, "S" + str(p["id"])) for p in trace.get("peaks", [])]
    extra = [
        (uv, red, "+" + str(i + 1)) for i, uv in enumerate(trace.get("extra_uv", []))
    ]
    fit = trace.get("fit", [])
    fitted = [(r["uv"], gold, "S" + str(r["id"])) for r in fit if r["id"]]
    axis = trace.get("axis_uv")
    if axis:
        stroke(fit[0]["uv"] if ok else axis, cyan)
    for uv, c, _ in fitted if ok else observed + extra:
        stroke(uv, c)
    if observed or axis:
        x, y, w, h = box
        pen.rectangle((x - 2, 80 + y - 2, w + 2, 80 + h + 2), outline="white", width=1)
    detail(1, axis, observed + extra)
    if ok:
        detail(2, fit[0]["uv"], fitted)
    else:
        # On a veto there is no fit. Give more context around the candidate axis.
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        w = min(1152, max(240, (box[2] - box[0]) * 3))
        h = w * 5 // 8
        x = int(np.clip(cx - w / 2, 0, src.width - w))
        y = int(np.clip(cy - h / 2, 0, src.height - h))
        canvas.paste(src.crop((x, y, x + w, y + h)).resize((640, 400)), (1280, 860))

    text(28, 38, "VDGS   /   " + str(model["stand"]), cyan, 30)
    text(310, 38, tr("机位线识别审核", "Stand marking review"), px=28)
    text(
        782,
        38,
        tr("视频帧", "Frame")
        + f"   #{info['frame_index']}    /    {src.width} x {src.height}",
        px=22,
    )
    text(
        1304,
        38,
        tr("停止线条数一致", "COUNT MATCH")
        if ok
        else tr("匹配失败 · 无外参", "REJECTED / NO POSE"),
        cyan if ok else red,
        26,
    )
    count = match.get("observed_count", "–")
    text(1895, 38, f"{count} / {len(model['stop_lines'])}", px=25, anchor="rm")
    pen.rectangle((1280, 80, 1919, 799), fill=paper)
    text(1306, 117, tr("停止线与适用机型", "Stops and aircraft"), ink, 25)
    text(
        1893,
        117,
        str(count)
        + " / "
        + str(len(model["stop_lines"]))
        + tr(" 检出 / 模板", " seen / expected"),
        muted,
        19,
        "rm",
    )
    pen.rectangle((1280, 152, 1919, 198), fill="#dde8ed")
    for x, s in zip(
        [1307, 1418, 1574, 1710],
        [
            tr("编号", "ID"),
            tr("模板 / m", "Model / m"),
            tr("原始 / m", "Peak / m"),
            tr("拟合 / m", "Fit / m"),
        ],
        strict=True,
    ):
        text(x, 174, s, muted, 18)
    peaks = {q["id"]: q for q in trace.get("peaks", [])}
    missing = match.get("missing_ids", [])
    for i, row in enumerate(model["stop_lines"]):
        j = row["id"]
        y = 222 + i * 76
        bad = j in missing
        text(1307, y, "S" + str(j), "#aa351e" if bad else "#006b64", 22)
        text(1418, y, f"{row['x_m']:.3f}", ink, 20)
        text(
            1574,
            y,
            f"{peaks[j]['x_from_s1_m']:.3f}"
            if j in peaks
            else tr("缺失", "MISS")
            if j in missing
            else "-",
            ink,
            20,
        )
        text(1710, y, f"{info['fit_x_m'][i]:.3f}" if ok else "-", ink, 20)
        if bad:
            text(1892, y, "!", "#aa351e", 24, "rm")
        s = row["aircraft"] or tr("无机型标注", "Unlabelled")
        px = 17
        while px > 11 and pen.textlength(s, font=font(px)) > 566:
            px -= 1
        text(1307, y + 30, s, muted, px)
        pen.line((1306, y + 52, 1894, y + 52), fill="#d5e0e6")
    if ok:
        notes = tr(
            "原始距离以首条观测峰为零点。横线长度取自模板。",
            "Peaks relative to S1. Widths come from the library.",
        )
        notes2 = tr(
            "只核对条数。长度、间距和机型文字未核验。",
            "Count only. Length, spacing and labels unverified.",
        )
    else:
        notes = tr(match["reason"], "Rejected. See the matching failure JSON.")
        notes2 = tr(
            "仅显示已有观测，缺线和多线编号为推测。", "Only supported peaks are shown."
        )
    text(1306, 692, tr("复核提示", "Review notes"), ink if ok else "#ac3820", 19)
    lines = [""]
    for ch in notes:
        if pen.textlength(lines[-1] + ch, font=font(17)) > 587:
            lines.append("")
        lines[-1] += ch
    for i, s in enumerate(lines[:3]):
        text(1306, 721 + i * 25, s, muted if ok else "#ac3820", 17)
    if len(lines) <= 2:
        text(1306, 775, notes2, muted, 16)
    titles = [
        tr("原帧局部 · 无标注", "Original crop") + f"   {scale:.1f}x",
        tr("原始峰值 · 额外线标红", "Raw peaks / extras in red"),
        tr("拟合结果 · S1 为原点", "Fitted / S1 origin")
        if ok
        else tr("未拟合 · 原帧环境", "No fit / wider view"),
    ]
    for i, (s, c) in enumerate(
        zip(titles, ["white", cyan, gold if ok else red], strict=True)
    ):
        text(24 + i * 640, 829, f"0{i + 1}    " + s, c, 21)
    for x in (639, 1279):
        pen.line((x, 860, x, 1260), fill=ink, width=2)
    text(
        24,
        1289,
        tr(
            "底图为单帧，识别基于多帧中值。白色虚线为中心线。",
            "Single frame / temporal median detections / white dashed axis",
        ),
        px=18,
    )
    text(
        1893,
        1289,
        "SHA256   " + info["frame_sha256"][:16],
        color="#b6d1db",
        px=18,
        anchor="rm",
    )
    return canvas


def original_path(review):
    """Match review.png / name.review.png and retain custom Python basenames."""
    if review.name == "review.png":
        return review.with_name("frame.png")
    return review.with_name(review.stem.removesuffix(".review") + ".frame.png")


def write_review(path, model, full, frames, median, trace, pose, error):
    """Write the selected decoded frame and its review as a pair after the decision."""
    quality = frame_quality(model, frames, median, trace)
    idx = int(np.argmax(quality))
    selected = full[idx]
    info = {
        "file": path.name,
        "frame_index": model["indices"][idx],
        "frame_sha256": model["hashes"][idx],
        "candidates": [
            {"frame": k, "quality": v}
            for k, v in zip(model["indices"], quality, strict=True)
        ],
        "image_size": model["image_size"],
        "pixels": trace,
    }
    if pose is not None:
        trace["fit"] = project_fit(model, pose)
        info["fit_x_m"] = [x["x_m"] for x in pose["stop_lines"]]
    info["crop_xyxy"] = review_box(model, trace)
    match = pose["match"] if pose is not None else error.diagnostics
    # Encode the original BGR buffer directly before doing any display processing.
    original = original_path(path)
    ok, png = cv.imencode(".png", selected, [cv.IMWRITE_PNG_COMPRESSION, 3])
    if not ok:
        raise OSError("Cannot encode original frame")
    info["original_file"] = original.name
    info["original_png_sha256"] = hashlib.sha256(png).hexdigest()
    image = review_image(model, selected, info, match)
    path.parent.mkdir(exist_ok=True, parents=True)
    created = []
    try:
        with original.open("xb") as f:
            created.append(original)
            f.write(png)
        with path.open("xb") as f:
            created.append(path)
            image.save(f, "PNG", compress_level=3)
        info["png_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        for output in created:
            output.unlink(missing_ok=True)
        raise
    return info


def estimate(video, indices=None, *, stand=None, airport=None, review_path=None):
    airport = input_airport(video, airport)
    model = json.loads((ROOT / "fleet30.json").read_text())
    model.update(lookup(stand, airport=airport))
    keys = model["frame_indices"] if indices is None else list(indices)
    if len(set(keys)) < 3:
        raise ValueError("At least 3 distinct keyframes required")
    trace = None
    if review_path is None:
        frames, hashes = read_video(video, model, keys)
    else:
        review_path = Path(review_path)
        if (
            review_path.suffix.lower() != ".png"
            or review_path.exists()
            or original_path(review_path).exists()
        ):
            raise ValueError("Use fresh .png paths for the review and original frame")
        full, hashes = read_video(video, model, keys, full=True)
        x, y = model["origin_px"]
        w, h = model["roi_size"]
        frames = full[:, y : y + h, x : x + w]
        trace = {}
    model.update(indices=keys, hashes=hashes, source=Path(video).name)
    # One predetermined aggregate. Frame ranking is display-only and comes later.
    median = np.median(frames, axis=0).astype("f")
    try:
        result = vision.solve(model, median, trace=trace)
    except ValueError as exc:
        error = (
            exc
            if isinstance(exc, vision.MatchFailure)
            else vision.MatchFailure(str(exc))
        )
        if review_path is not None:
            error.review = write_review(
                review_path, model, full, frames, median, trace, None, error
            )
        if error is exc:
            raise
        raise error from exc
    if review_path is not None:
        result["review"] = write_review(
            review_path, model, full, frames, median, trace, result, None
        )
    result["image_aggregation"] = "median"
    result["alternatives"] = []
    result.update(
        stand=model["stand"],
        layout_id=model["layout_id"],
        airport=airport,
        algorithm_sha256=fingerprint(airport),
        opencv=cv.__version__,
        numpy=np.__version__,
        T_camera_from_lidar=vision.T.tolist(),
        T_lidar_from_stand=np.linalg.inv(result["T_stand_from_lidar"]).tolist(),
    )
    return result


def write_json(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(p)


def write_failure(path, stand, error, *, airport=DEFAULT_AIRPORT):
    report = {
        "status": "match_failed",
        "stand": stand,
        "airport": airport,
        "algorithm_sha256": fingerprint(airport),
        "match": error.diagnostics,
    }
    if hasattr(error, "review"):
        report["review"] = error.review
    write_json(path, report)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--video", type=Path, help="Single video. Output is a JSON file."
    )
    group.add_argument(
        "--fleet", type=Path, help="Fleet folder. Output is a directory."
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--airport",
        type=str.upper,
        choices=tuple(AIRPORT_SCENES),
        help="ICAO code (default from <ICAO>/Cal path, otherwise ZBAA)",
    )
    parser.add_argument("--stand", help="ZBAA: G336 or 336. ZHEC: 105 or 216L.")
    parser.add_argument(
        "--stand-map",
        type=Path,
        help="JSON file mapping input folder names to stand numbers",
    )
    args = parser.parse_args()
    try:
        args.airport = input_airport(args.video or args.fleet, args.airport)
        if not library_path(args.airport).is_file():
            parser.error(f"Missing airport library: {library_path(args.airport)}")
    except ValueError as exc:
        parser.error(str(exc))
    if args.stand and args.stand_map:
        parser.error("Provide one stand or a stand map")
    mapping = json.loads(args.stand_map.read_text()) if args.stand_map else None
    if args.video and mapping is not None:
        parser.error("Use --stand for a single video")
    if args.video:
        if args.output.resolve() == args.video.resolve():
            raise SystemExit("Output cannot replace input video")
        failure = args.output.with_suffix(".match_failed.json")
        review = args.output.with_suffix(".review.png")
        if any(
            p.exists() for p in (args.output, failure, review, original_path(review))
        ):
            raise SystemExit(
                "Use a fresh output path to avoid stale calibration results"
            )
        try:
            value = estimate(
                args.video, stand=args.stand, airport=args.airport, review_path=review
            )
        except vision.MatchFailure as error:
            write_failure(failure, args.stand, error, airport=args.airport)
            raise SystemExit(str(error)) from None
        except (OSError, RuntimeError, ValueError, cv.error) as error:
            raise SystemExit(str(error)) from None
        write_json(args.output, value)
        return
    dirs = sorted(p for p in args.fleet.iterdir() if p.is_dir())
    if not dirs:
        raise SystemExit("No scene folders")
    if (
        args.output.resolve() == args.fleet.resolve()
        or args.fleet.resolve() in args.output.resolve().parents
    ):
        raise SystemExit("Use an output path outside the input fleet")
    if args.output.exists() and any(args.output.iterdir()):
        raise SystemExit(
            "Use an empty output directory to avoid stale calibration results"
        )
    errors = {}
    for folder in dirs:
        out = args.output / folder.name
        stand = mapping.get(folder.name) if mapping is not None else args.stand
        try:
            if mapping is not None and folder.name not in mapping:
                raise ValueError("Missing stand number")
            value = estimate(
                folder / "rgb.mp4",
                stand=stand,
                airport=args.airport,
                review_path=out / "review.png",
            )
            write_json(out / "extrinsics.json", value)
            print(folder.name, "estimated", flush=True)
        except (OSError, RuntimeError, ValueError, cv.error) as err:
            if isinstance(err, vision.MatchFailure):
                write_failure(
                    out / "match_failed.json", stand, err, airport=args.airport
                )
            errors[folder.name] = str(err)
            print(folder.name, str(err), file=sys.stderr, flush=True)
    write_json(
        args.output / "run.json",
        {
            "airport": args.airport,
            "algorithm_sha256": fingerprint(args.airport),
            "total": len(dirs),
            "errors": errors,
        },
    )
    if errors:
        raise SystemExit(f"{len(errors)} failed, see run.json")


if __name__ == "__main__":
    run()
