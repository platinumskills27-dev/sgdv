"""Bundle only files intended for the project owner's private Feishu conversation."""

import csv
import hashlib
import json
import zipfile
from pathlib import Path

base = Path(__file__).resolve().parent
project = base.parent
audit = base / "audit"
rows = json.loads((audit / "cases.json").read_text())
assert len(rows) == 10


def outcome(value):
    return {None: "缺测", True: "通过", False: "未通过"}[value]


def f(row, name, factor=1):
    return round(row[name] * factor, 6) if row.get(name) is not None else ""


with (base / "Blind10B-逐架结果.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as out:
    w = csv.writer(out)
    w.writerow(
        [
            "场景",
            "机型",
            "机位",
            "随机种子",
            "目标停位线",
            "主测位姿",
            "复测位姿",
            "全项验收",
            "失败或缺测原因",
            "雷达位置误差(cm)",
            "相机位置误差(cm)",
            "旋转误差(°)",
            "纵向有符号误差(cm)",
            "横向有符号误差(cm)",
            "高度有符号误差(cm)",
            "原点重投影(px)",
            "40米横偏(cm)",
            "复测位置误差(cm)",
            "复测旋转误差(°)",
            "两次位置差(cm)",
            "主测停位线检出数",
            "复测停位线检出数",
            "两次最大端点误差(cm)",
            "地面绝对高度中位数(cm)",
            "机身射线P95(cm)",
            "动态点P95(cm)",
            "动态帧数",
            "总帧数",
            "数据包数",
            "有效点数",
        ]
    )
    for r in rows:
        w.writerow(
            [
                "B" + r["case"],
                r["model"],
                r["stand"],
                r["seed"],
                "S" + str(r["target"]),
                outcome(r.get("pose_pass")),
                outcome(r.get("holdout_pose_pass")),
                outcome(r.get("full_pass")),
                r["issues"],
                f(r, "translation_error_m", 100),
                f(r, "camera_error_m", 100),
                f(r, "angle_deg"),
                f(r, "dx_m", 100),
                f(r, "dy_m", 100),
                f(r, "dz_m", 100),
                f(r, "origin_reprojection_px"),
                f(r, "cross_track_40m_m", 100),
                f(r, "holdout_translation_error_m", 100),
                f(r, "holdout_angle_deg"),
                f(r, "repeat_position_m", 100),
                f(r, "stop_count"),
                f(r, "holdout_stop_count"),
                f(r, "max_stop_endpoint_m", 100),
                f(r, "ground_median_abs_z_m", 100),
                f(r, "aircraft_hit_p95_m", 100),
                f(r, "moving_alignment_p95_m", 100),
                f(r, "moving_frames"),
                f(r, "frames"),
                f(r, "packets"),
                f(r, "valid_points"),
            ]
        )
out = base / "Blind10B-evidence.zip"
intro = """# Blind10B 外参验证复核包

先查看 Blind10B-report.pdf 和 Blind10B-逐架结果.csv。表格中的 B01 至 B10 对应 01 至 10 号目录。报告距离采用厘米，原始 JSON 和英文 CSV 距离采用米。空值表示没有可用测量，分母保留所有场景。

- protocol.md 记录预测前冻结的评价规则，baseline 目录保留原有代码、配置、机位库和验收阈值。baseline 下文档和历史脚本中 Fleet30 的结果属于旧批次，不能作为本批结论。
- predictions 为原始只读预测。inference.json 保存预测的起止时间、输入摘要和异常记录。extrinsics.json 为主测，repeatability.json 内 holdout 为复测。用 predictions.sha256 核对预测文件。
- audit/summary.json 给出统计，audit/poses.json 给出真值与预测矩阵，audit/Blind10B-cases.csv 和 audit/Blind10B-stops.csv 保留原始数值。方向约定为列向量，T_stand_from_lidar 将雷达坐标变换到机位坐标。坐标原点位于近端机位标线。相机和雷达位姿共用固定刚性变换。
- scored/eval/src/tests/results 包含原验收器的逐架结果、停止线、逐圈统计及飞机表面射线误差。scored/eval/src/tests/logs 保存正常或异常日志。路径别名 Fleet30 仅用于适配冻结脚本，本次所有数据链接均指向 Blind10B 和 Blind10B_GT，未读取历史预测作为本批输出。
- data 内有生成清单、机位号、评分真值、射线抽查表及校验值。两类视频已分开发送，原始 OT128.pcap 只保存在 wellocean 的 08_Exports/Blind10B 下。
- freeze_predict.sh 调用 predict.py 在隔离环境运行。verify_locked.sh 和 remote_verify.sh 只做评分。audit.py 复算坐标与误差，render_report.py 生成 PDF。脚本依赖原工程工作区与已部署的环境。复核时可以单独检查数据和矩阵，无需再次运行识别。

- previous 为对照的旧版五个推理文件。control 保存旧版处理本轮新输入的输出。history 保存新版处理上轮输入的输出。comparison 给出同输入逐场景对照和两台机器的时钟偏差记录。历史回放不计入本批验收。
- 本机时间见 predictions.frozen、control.frozen、sealed_at.txt 和 verification.sent，远端时间见 scored/verification.start 和 verification.end。时间差见 comparison/clock_finish.json 的 local_minus_remote_s。远端时钟较慢，顺序以校验脚本和预测摘要为据。
- 本轮独立编译了更新版解码器。编译记录在 compile.log。当前工作树基于 head.txt 记录的提交，工作树含未提交调整，以 baseline 快照为准。归档不包含飞书通知脚本。

baseline.sha256 记录工程完整封存清单，包含已排除的通知脚本摘要。归档内的文件以根目录 SHA256SUMS 为准。每个文件均用 SHA-256 校验，解压后可在根目录执行 sha256sum -c SHA256SUMS。
"""
sources = {}


def add(name, content):
    assert (
        not name.startswith("/")
        and ".." not in Path(name).parts
        and name not in sources
        and not name.lower().endswith((".pcap", ".pcapng", ".bin", ".mp4"))
    )
    assert len(content) < 5_000_000
    sources[name] = content


add("读我.md", intro.encode())
for fn in [
    "Blind10B-report.pdf",
    "Blind10B-逐架结果.csv",
    "freeze_predict.sh",
    "predict.py",
    "verify_locked.sh",
    "remote_verify.sh",
    "render_report.py",
    "audit.py",
    "protocol.md",
    "predictions.frozen",
    "frozen_at.txt",
    "predictions.log",
    "control.log",
    "control.frozen",
    "history.log",
    "history.frozen",
    "sealed_at.txt",
    "verification.sent",
    "head.txt",
    "status.txt",
    "fingerprint.txt",
    "unit-tests.log",
    "compile.log",
    "compile_decoder.sh",
    "compare_versions.py",
    "clocks.py",
    "verify.log",
    "verification.done",
]:
    add(fn, (base / fn).read_bytes())
for p in base.glob("*.sha256"):
    add(p.name, p.read_bytes())
for d in [
    "audit",
    "baseline",
    "predictions",
    "scored",
    "previous",
    "comparison",
    "control",
    "history",
]:
    for p in sorted((base / d).rglob("*")):
        if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts:
            if d == "baseline" and p.name in {
                "notify.py",
                "finish_batch.py",
                "sample_send.py",
            }:
                continue
            add(str(p.relative_to(base)), p.read_bytes())
for fn in [
    "07_QA/Blind10B/locked.json",
    "07_QA/Blind10B/lock.sha256",
    "08_Exports/Blind10B/stands.json",
    "08_Exports/Blind10B_GT/inventory.csv",
]:
    add("data/" + fn, (project / fn).read_bytes())
for r in rows:
    case = r["case"]
    for fn in [
        "gt.json",
        "angles.csv",
        "fire.csv",
        "lines.csv",
        "verified.json",
        "SHA256SUMS",
    ]:
        path = "08_Exports/Blind10B_GT/" + case + "/" + fn
        add("data/" + path, (project / path).read_bytes())
for p in sorted((base / "rays").glob("??/rays.csv")):
    add("data/07_QA/Blind10B/" + p.parent.name + "/rays.csv", p.read_bytes())
assert len(list((base / "rays").glob("??/rays.csv"))) == 10
add(
    "SHA256SUMS",
    "".join(
        f"{hashlib.sha256(v).hexdigest()}  {name}\n" for name, v in sources.items()
    ).encode(),
)
with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as z:
    for key, v in sources.items():
        z.writestr(key, v)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None and not any(
        ".pcap" in name.lower() for name in z.namelist()
    )
    assert all(z.read(k) == v for k, v in sources.items())
print(
    len(sources),
    out.name,
    out.stat().st_size,
    hashlib.sha256(out.read_bytes()).hexdigest(),
)
