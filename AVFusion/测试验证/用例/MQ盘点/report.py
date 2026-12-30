"""Build an offline HTML inventory and a UTF-8 CSV for data review only."""

import csv
import io
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
L = "ZHEC_Lateral_20261228"
ROLES = dict(
    train="原训练",
    validation="原验证",
    test="原测试",
    blind="原盲测",
    acceptance_candidate="旧验收候选",
    demo="展示",
    test10="联调测试",
    pilot="支架试验",
    isolate="新增隔离",
    candidate="待划分候选",
)


def write_report(result):
    rows = result["rows"]
    stats = result["start"]
    by_key = {x["key"]: x for x in rows}
    assert len(rows) == len(by_key)
    assert all(
        x["role"] != "candidate"
        or (x["batch"] == L and not (x["stand346"] or x["test_overlap"] or x["issues"] or x["flags"]))
        for x in rows
    )
    assert all(x["airport"] == "ZBAA" for x in rows if x["role"] == "train")

    def reason(r):
        s = r["flags"]
        if r["batch"] == "ZHEC346_20261224" and r["id"] in ("051", "052"):
            s += " · 已抽测回归"
        if r["role"] == "test10":
            s = (s + " " if s else "") + "已用于联调批次"
        if r["role"] == "blind":
            s = "保留盲测身份"
        if r["batch"] == L and r["id"] in ("0013", "0118", "0929"):
            s = (s + " " if s else "") + "有专项复核记录"
        return s

    def compact(r):
        m = r["model"]
        return [
            r["airport"],
            r["batch"],
            r["id"],
            r["stand"],
            m,
            ROLES[r["role"]],
            reason(r),
            r["issues"],
            (("有" if r["visual"] else "缺") + " / " + ("有" if r["pl"] else "缺")) if m else "—",
            r["pcap_sum_same"],
            r["route"],
            r.get("wh", ""),
            int(r["config"] > 0),
        ]

    order = {L: 0, "ZHEC_TEST10_20261228": 1}
    rows.sort(key=lambda x: (order.get(x["batch"], 2), x["key"]))
    stream = io.StringIO(newline="")
    w = csv.writer(stream)
    w.writerow(
        [
            "关联键",
            "机场",
            "批次",
            "编号",
            "机位",
            "机型",
            "审计分组_并非训练授权",
            "备注",
            "文件异常",
            "视觉 / PlaneLib",
            "PCAP同摘要关联键",
            "路线",
            "相机配置像素",
            "有CONFIG",
            "首轮划分",
            "346隔离",
            "与TEST10重叠_新批次侧",
            "种子",
            "种子相同关联键",
            "RGB同摘要关联键",
            "RGB字节",
            "PCAP字节",
            "lidar视频字节",
            "angles字节",
            "fire字节",
            "camera字节",
            "GT文件字节",
            "线表字节",
            "CONFIG字节",
            "verified字节",
            "SHA256SUMS字节",
            "PCAP清单摘要",
            "RGB清单摘要",
        ]
    )
    for r in rows:
        w.writerow(
            [
                r["key"],
                *compact(r),
                r["original"],
                int(r["stand346"]),
                int(r["test_overlap"]),
                r["seed"],
                r["seed_same"],
                r["rgb_sum_same"],
                *(
                    r[f]
                    for f in [
                        "rgb",
                        "pcap",
                        "lidar",
                        "angles",
                        "fire",
                        "camera",
                        "gt",
                        "lines",
                        "config",
                        "verified",
                        "sums",
                        "pcap_sum",
                        "rgb_sum",
                    ]
                ),
            ]
        )
    meta = dict(
        progress=stats,
        finished=result["end"],
        extra=result["extras"],
        csv=result["n_csv"],
        bytes=sum(
            r["rgb"] + r["pcap"] + r["angles"] + r["fire"] + r["camera"]
            for r in rows
            if r["role"] == "candidate"
        ),
        pcap=sum(bool(r["pcap_sum_same"]) for r in rows if r["role"] == "test10"),
        seed=sum(bool(r["seed_same"]) for r in rows if r["role"] == "test10"),
        rgb=sum(bool(r["rgb_sum_same"]) for r in rows if r["role"] == "test10"),
        repeats={
            k: sum(n - 1 for v, n in Counter(x[k] for x in rows if x[k]).items())
            for k in ["pcap_sum", "rgb_sum"]
        },
        all346=sum(r["stand346"] for r in rows),
        both=sum(r["test_overlap"] and r["stand346"] for r in rows),
        x346=sum(r["stand346"] and r["batch"] == L for r in rows),
        overlap=sum(r["test_overlap"] for r in rows),
        old=sum(bool(r["original"]) for r in rows),
        rows=[compact(r) for r in rows],
    )
    html = (
        (HERE / "view.html.in")
        .read_text()
        .replace(
            "/*DATA*/",
            json.dumps(meta, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
        )
    )
    for name, data in [
        ("MQ-training-audit.csv", "\ufeff" + stream.getvalue()),
        ("MQ-training-audit.html", html),
    ]:
        p = HERE / name
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data.encode("utf-8"))
        tmp.replace(p)
    print(
        "snapshot",
        stats["updated"],
        "batch",
        stats["accepted"],
        "total",
        len(rows),
        "matched TEST10",
        meta["pcap"],
        meta["seed"],
        meta["rgb"],
        "346",
        meta["x346"],
        "intersection",
        meta["both"],
    )
