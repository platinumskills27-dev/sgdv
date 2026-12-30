"""Read-only MQ metadata audit. No decoding, GT content, plan inputs or model calls."""

import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
MQ = Path.home() / "MQ/VDGS"
L = "ZHEC_Lateral_20261228"
T = "ZHEC_TEST10_20261228"
S = "ZHEC_Shift6_20261228"
M = "ZHEC_MastPilot_20261228"
R = MQ / "ZHEC/Reg"
P = "Pilot_A380_G518"
BUNDLE = {
    "A330-300",
    "A340-300",
    "A340-600",
    "A350-900",
    "A350F",
    "A380-800",
    "B747-400",
    "B757-200F",
    "B777-200ER",
    "B777-300",
    "B777-300ER",
    "B787-8",
    "MD-11F",
}
LIB = {
    x["subtype"]
    for x in json.loads((BASE.parents[1] / "算法/PlaneLib/catalog.json").read_bytes())["aircraft"]
}


def js(p):
    return json.loads(p.read_bytes())


def csvrows(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sizes(path):
    try:
        with os.scandir(path) as files:
            return {
                e.name: e.stat(follow_symlinks=False).st_size
                for e in files
                if e.is_file(follow_symlinks=False)
            }
    except FileNotFoundError:
        return {}


def look(key):
    airport, batch, *suffix = key.split("/")
    case = suffix[0] if suffix else ""
    rel = Path(batch, *suffix)
    root = MQ / airport
    reg = root / "Reg" / rel
    o = original.get(key, {})
    a = meta.get(key, o)
    stand, model = str(a.get("stand", "")), a.get("model", "")
    row = dict(
        key=key,
        airport=airport,
        batch=batch,
        id=case,
        stand=stand,
        model=model,
        seed=str(a.get("seed", "")),
        route=str(a.get("route", "")),
        original=split.get(key, ""),
        visual=model in BUNDLE,
        pl=model in LIB,
    )
    files = {}
    for area in ["Cal", "Reg", "GT"] + (["CONFIG"] if batch in (S, L, T) else []):
        files[area] = sizes(root / area / rel)
    paths = dict(
        rgb="Cal/rgb.mp4",
        lidar="Cal/lidar.mp4",
        pcap="Reg/OT128.pcap",
        angles="Reg/angles.csv",
        fire="Reg/fire.csv",
        gt="GT/gt.json",
        lines="GT/" + ("G518_lines.csv" if batch == P else "lines.csv"),
        camera="Reg/camera.json",
        config="CONFIG/config.json",
        sums="Reg/SHA256SUMS",
        verified="Reg/verified.json",
    )
    for k, ref in paths.items():
        area, name = ref.split("/")
        row[k] = files.get(area, {}).get(name, 0)
    alerts = []
    required = "rgb lidar pcap angles fire gt lines sums".split()
    if batch in [T, L, M, S, "ZHEC346_20261224"]:
        required += ["camera"]
    if batch in (S, L, T):
        required += ["config"]
    if batch in (L, M, T, S):
        required += ["verified"]
    alerts.extend("缺 " + k for k in required if not row[k])
    if row["pcap"] and row["pcap"] != 712800024:
        alerts.append("PCAP长度异例")
    sums = {}
    if row["sums"]:
        for line in (reg / "SHA256SUMS").read_text().splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) == 2 and re.fullmatch("[a-fA-F0-9]{64}", parts[0]):
                sums[parts[1].lstrip("*")] = parts[0].lower()
    for k in ("pcap", "rgb"):
        area, name = paths[k].split("/")
        digest = sums.get(str(Path(area) / rel / name), "")
        row[k + "_sum"] = digest
        if not digest:
            alerts.append("清单缺 " + k)
        elif o and o[k] != digest:
            alerts.append("原清单变化 " + k)
    if row["camera"]:
        raw = (reg / "camera.json").read_bytes()
        camera = json.loads(raw)
        wh = camera.get("camera", {}).get("image_size", [])
        row["wh"] = "×".join(map(str, wh))
        if batch in (L, T) and (
            wh != [4096, 3000]
            or str(camera.get("stand")) != stand
            or camera.get("airport") != airport
            or len(camera.get("T_camera_from_lidar", [])) != 4
        ):
            alerts.append("相机待复核")
    if batch in (L, T) and row["verified"]:
        v = js(reg / "verified.json")
        if not (
            v["id"] == case
            and str(v["stand"]) == stand
            and v["model"] == model
            and v["frames"] == 900
            and v["matched"] == v["rays"]
            and v["rays"] > 0
        ):
            alerts.append("逐组复核异常")
    if batch == L:
        qa = reg.parent / "QA"
        if not stand or not model or not row["seed"]:
            alerts.append("缺逐组记录")
        ing = qa / f"ingest-{case}.json"
        if ing.exists():
            checks = js(ing)
            for k in ("rgb", "pcap", "camera"):
                area, name = paths[k].split("/")
                sig = checks.get(str(Path(area) / rel / name))
                if sig and sig != (
                    hashlib.sha256(raw).hexdigest() if k == "camera" and row[k] else row.get(k + "_sum")
                ):
                    alerts.append("入库摘要不一致 " + k)
                if not sig:
                    alerts.append("入库摘要缺 " + k)
        else:
            alerts.append("缺入库清单")
        if case in summary and any(
            str(a.get(k, "")) != summary[case].get(k) for k in ("model", "stand", "seed", "route")
        ):
            alerts.append("与汇总表不一致")
    row["issues"] = "、".join(alerts)
    return row


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run():
    global split, original, meta, summary
    for p in [MQ / "index.md", MQ / "ZBAA/index.md", MQ / "ZHEC/index.md"]:
        assert p.read_text().strip()
    split = js(BASE / "split-1b4b9ecd8487.json")
    original = {
        x["key"]: x
        for code in ["ZBAA", "ZHEC"]
        for x in map(json.loads, (BASE / (code + ".jsonl")).read_text().splitlines())
    }
    assert set(split) == set(original)
    meta = {}
    for b in (T, M, S):
        for x in csvrows(R / b / ("inventory.csv" if b == T else "manifest.csv")):
            if b == T:
                x = dict(id=x["编号"], model=x["机型"], stand=x["机位"], seed=x["种子"])
            meta["ZHEC/" + b + "/" + x["id"]] = x
    prog = js(R / L / "QA/progress.json")
    summary = {x["id"]: x for x in csvrows(R / L / "inventory.csv")}
    seq = sorted((R / L / "QA").glob("case-????.json"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        for x in pool.map(js, seq):
            meta["ZHEC/" + L + "/" + x["id"]] = x
    scope = set(original) | set(meta)
    dirs = defaultdict(set)
    for airport in ("ZHEC", "ZBAA"):
        for area in ("Cal", "Reg", "GT", "CONFIG"):
            folder = MQ / airport / area
            if not folder.is_dir():
                continue
            for d in folder.iterdir():
                if (
                    not d.is_dir()
                    or d.name in ("Archive", "StandLibrary", "StandViews", "Calibration", "Plans")
                    or d.name.startswith("E2E_")
                ):
                    continue
                for n in os.listdir(d):
                    if str(n).isdigit():
                        dirs[f"{airport}/{d.name}/{n}"].add(area)
    unknown = sorted(set(dirs) - scope)
    print("Snapshot", prog, "cases", len(seq), "csv", len(summary), "extra", unknown[:15], flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(look, sorted(scope)))
    indexes = {}
    for field in ("pcap_sum", "rgb_sum", "seed"):
        d = defaultdict(list)
        for row in rows:
            if row[field]:
                d[row[field]].append(row["key"])
        indexes[field] = {k: v for k, v in d.items() if len(v) > 1}
    test_ids = {x["id"] for x in rows if x["batch"] == T}
    for row in rows:
        for field in indexes:
            row[field + "_same"] = "|".join(
                x for x in indexes[field].get(row[field], []) if x != row["key"]
            )
        b = row["batch"]
        row["stand346"] = row["airport"] == "ZHEC" and row["stand"] == "346"
        row["test_overlap"] = b == L and (
            row["id"] in test_ids or any(T in row[k + "_same"] for k in indexes)
        )
        flags = []
        if row["stand346"]:
            flags.append("346隔离")
        if row["test_overlap"]:
            flags.append("TEST10重叠")
        if b == L and not row["test_overlap"] and any(row[f + "_same"] for f in indexes):
            flags.append("重复待核")
        if row["issues"]:
            flags.append("文件待核")
        row["flags"] = "、".join(flags)
        row["role"] = row["original"] or (
            "test10" if b == T else "pilot" if b in (M, S) else "isolate" if flags else "candidate"
        )
    lateral = [x for x in rows if x["batch"] == L]
    if len(lateral) != prog["accepted"] or prog["pending_retries"] or len(set(seq)) != len(lateral):
        raise RuntimeError("Active batch changed or has pending retries. Recheck progress and rescan.")
    result = dict(start=prog, end=stamp(), n_csv=len(summary), extras=unknown, rows=rows)
    print("roles", Counter(x["role"] for x in rows), "flags", Counter(x["flags"] for x in lateral))
    print("issues", Counter((x["batch"], x["issues"]) for x in rows if x["issues"]).most_common(20))
    print("dups", {k: len(v) for k, v in indexes.items()})
    print("camera", Counter((x["airport"], x.get("wh")) for x in rows))
    return result


if __name__ == "__main__":
    from report import write_report

    result = run()
    write_report(result)
