import hashlib
import io
import json
import math
import subprocess as sp
import tarfile
import tempfile
from collections import Counter
from contextlib import closing
from datetime import datetime

from gallery import gallery
from inputs import Path, Share, base, binding, remote
from notify import receipts, send

run = "E2E_20261225_1944"
ledger = base / "published"
ledger.mkdir(exist_ok=True)
video_python = base.parent / "02_Tools/tour-env/bin/python"


def digest(x):
    return hashlib.sha256(x).hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, indent=2).encode()


def atomic(p, x):
    t = p.with_suffix(".tmp")
    t.write_bytes(dump(x))
    t.replace(p)


def selected(k):
    return 1 <= k <= 10 or k > 10 and (k - 10) % 20 == 0


def entries():
    return sorted(
        [json.loads(p.read_text()) for p in ledger.glob("*.json")],
        key=lambda r: r["ordinal"],
    )


def destination(n, c):
    return Path(c["airport"]) / "Reg" / run / ("%04d" % n)


def manifest(conn, rows):
    for airport in ("ZBAA", "ZHEC"):
        directory = Path(airport) / "Reg" / run
        docs = [r for r in rows if r["airport"] == airport]
        md = [
            "# VDGS · " + airport + " · 离线联调录像",
            "",
            "仿真结果仅供回放。机位坐标、机型与停位线匹配均以算法实际输出为准，未核准的引导信息不可用于现场。",
            "",
            "|出片序号|输入批次|机位|合成录像|飞机检出周期|鼻轮三维框周期|标定与识别|",
            "|---|---|---|---|---|---|---|",
        ]
        for r in docs:
            d = "%04d" % r["n"]
            md.append(
                f"|{r['ordinal']}|{r['batch']} {r['id']}|{r['stand']}|[{d}]({d}/result.mp4)|{r['plane']}/{r['cycles']}|{r['gear']}/{r['cycles']}|[标定]({d}/calibration.json) · [识别]({d}/results.jsonl) · [视觉候选]({d}/visual.jsonl) · [校验]({d}/summary.json)|"
            )
        for name, b in [
            ("index.md", ("\n".join(md) + "\n").encode()),
            ("published.json", dump(docs)),
            ("index.html", gallery(airport, docs)),
        ]:
            conn.put(directory / name, io.BytesIO(b), digest(b), replace=True)


def validate(t, c):
    cal = json.loads((t / "calibration.json").read_text())
    if json.loads((t / "case.json").read_text()) != binding(c):
        raise ValueError("wrong input")
    if (
        cal["airport"] != c["airport"]
        or cal["stand"] != c["stand"]
        or cal["stand_line"]["frame_id"] != "S"
    ):
        raise ValueError("wrong calibration")
    A, B = cal["T_stand_from_lidar"], cal["T_lidar_from_stand"]
    if not all(
        math.isclose(
            sum(A[i][k] * B[k][j] for k in range(4)), int(i == j), abs_tol=1e-5
        )
        for i in range(4)
        for j in range(4)
    ):
        raise ValueError("misaligned transforms")
    rs = [json.loads(x) for x in (t / "results.jsonl").read_text().splitlines()]
    if len(rs) != 450 or any(
        r["seq"] != i
        or r["t_ms"] != rs[0]["t_ms"] + i * 200
        or str(r["stand_id"]) != c["stand"]
        or r["airport_id"] != c["airport"]
        for i, r in enumerate(rs)
    ):
        raise ValueError("unexpected sequence or case")
    calsha = digest((t / "calibration.json").read_bytes())
    if len({r["run_id"] for r in rs}) != 1 or not all(
        r["versions"]["calibration"] == calsha
        and r["frame_id"] == "S"
        and r["mode"] == "REPLAY"
        and r["versions"]["models"] == "avf-002"
        for r in rs
    ):
        raise ValueError("inference provenance")
    if any(
        r["source"]["lidar_scan_id"] != i * 2 - 1
        or r["source"]["video_frame_id"] != i * 2 - 1
        for i, r in enumerate(rs)
        if i
    ):
        raise ValueError("sensor sync")
    visual = [json.loads(x) for x in (t / "visual.jsonl").read_text().splitlines()]
    h = digest((t / "results.jsonl").read_bytes())
    if len(visual) != len(rs) or not all(
        v["results_sha256"] == h
        and v["verified"] is False
        and v["seq"] == r["seq"]
        and v["run_id"] == r["run_id"]
        and v["video_frame_id"] == r["source"]["video_frame_id"]
        for v, r in zip(visual, rs, strict=True)
    ):
        raise ValueError("visual diagnostics not bound to result")
    candidates = Counter(v["label"] for v in visual if v["associated"] and v["label"])
    planes = [r["aircraft"] for r in rs if r["aircraft"]]
    gear = [r["nose_gear"] for r in rs if r["nose_gear"]]
    if not planes:
        raise ValueError("no aircraft throughout")
    labels = Counter((r.get("type") or {}).get("label") or "UNKNOWN" for r in planes)
    stats = json.loads(
        sp.check_output(
            [video_python, base / "check_video.py", t / "result.mp4"], timeout=180
        )
    )
    measured = sum((g.get("contact") or {}).get("state") == "MEASURED" for g in gear)
    return dict(
        cycles=len(rs),
        plane=len(planes),
        gear=sum(bool(g.get("bbox_3d")) for g in gear),
        measured=measured,
        labels=dict(labels),
        visual_candidates=dict(candidates),
        calibration_mode=cal["mode"],
        calibration_status=cal["status"],
        models=rs[0]["versions"]["models"],
        **stats,
    )


def publish(n, c, ordinal):
    root = destination(n, c)
    names = [
        "case.json",
        "inputs.sha256",
        "calibration.json",
        "results.jsonl",
        "visual.jsonl",
        "result.mp4",
    ]
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp, closing(Share()) as conn:
        t = Path(tmp)
        if conn.stat(root / "summary.json"):
            row = json.loads(b"".join(conn.read(root / "summary.json")))
            if row["ordinal"] != ordinal or row["n"] != n:
                raise ValueError("orphan result")
        else:
            command = f"cd {remote(n)} && tar -cf - " + " ".join(names)
            with sp.Popen(["wellocean", command], stdout=sp.PIPE) as proc:
                with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                    for f in tar:
                        if f.name not in names or not f.isfile():
                            raise ValueError("invalid tar")
                        tar.extract(f, path=t, filter="data")
                proc.stdout.read()
                if proc.wait():
                    raise IOError("fetch failed")
            stats = validate(t, c)
            names += ["cover.jpg"]
            sums = {}
            for name in names:
                p = t / name
                with p.open("rb") as f:
                    sums[name] = hashlib.file_digest(f, "sha256").hexdigest()
                    f.seek(0)
                    conn.put(root / name, f, sums[name], replace=True)
            row = dict(
                n=n,
                ordinal=ordinal,
                **c,
                **stats,
                path=str(root),
                sha256=sums,
                created=datetime.now().isoformat(timespec="seconds"),
            )
            b = dump(row)
            conn.put(root / "summary.json", io.BytesIO(b), digest(b))
        atomic(ledger / ("%04d.json" % n), row)
    return row


def deliver(r):
    k = r["ordinal"]
    key = f"video-{k}"
    if not selected(k) or (receipts / (key + ".json")).exists():
        return
    if sp.check_output(["stat", "-f", "-c", "%T", "/tmp"]).strip() != b"tmpfs":
        raise RuntimeError("memory staging unavailable")
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="vdgs-delivery-") as tmp,
        closing(Share()) as conn,
    ):
        video = Path(tmp) / f"VDGS_{k:03d}_{r['airport']}_{r['stand']}_{r['n']:04d}.mp4"
        for orig, p in [("result.mp4", video), ("cover.jpg", Path(tmp) / "cover.jpg")]:
            b = b"".join(conn.read(Path(r["path"]) / orig))
            if digest(b) != r["sha256"][orig]:
                raise ValueError("publication integrity error")
            p.write_bytes(b)
        if video.stat().st_size > 29000000:
            ffmpeg = next(
                (base.parent / "02_Tools/tour-env/lib").glob(
                    "python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux*"
                )
            )
            compressed = video.with_name("mobile.mp4")
            sp.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-i",
                    video,
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-threads",
                    "5",
                    "-crf",
                    "21",
                    "-maxrate",
                    "2350k",
                    "-bufsize",
                    "3200k",
                    "-movflags",
                    "+faststart",
                    compressed,
                ],
                timeout=240,
                check=True,
            )
            stats = json.loads(
                sp.check_output(
                    [video_python, base / "check_video.py", compressed], timeout=180
                )
            )
            if stats["frames"] != r["frames"] or compressed.stat().st_size > 29000000:
                raise ValueError("Feishu encode")
            compressed.replace(video)
        send(key, video=video)
