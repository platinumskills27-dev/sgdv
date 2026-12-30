"""Render a print-friendly validation report from the reconciled measurements."""

import csv
import datetime as dt
import html
import json
from pathlib import Path

from weasyprint import HTML

D = Path(__file__).resolve().parent
A = D / "audit"


def load(name):
    return json.loads((A / name).read_text())


rows = load("cases.json")
s = load("summary.json")
stats = s["stats"]


def loadpath(p):
    return json.loads((D / p).read_text())


cmp = loadpath("comparison/Blind10B.json")
hist = loadpath("comparison/Blind10.json")
with (A / "Blind10B-stops.csv").open(encoding="utf-8-sig") as fp:
    stops = list(csv.DictReader(fp))
coverage = "、".join(f"{k} 共 {v} 架" for k, v in s["targets_by_bar"].items() if v)
off = loadpath("comparison/clock_finish.json")
offset = sum(o["local_minus_remote_s"] for o in off) / len(off)
seal = dt.datetime.fromisoformat(
    (D / "predictions.frozen").read_text().strip()
).strftime("%H:%M:%S")
weak = [q for q in stops if q["detected"] == "False"]
used = [q for q in stops if q["detected"] == "True"]
cmptext = f"在同一批新视频上，两版有 {cmp['pairs']}/20 对可比输出，其中 {cmp['identical']} 对的全部预测字段一致（版本指纹除外）。"
if cmp["identical"] == 20:
    cmptext += "本批没有观察到外参识别精度提升或下降。"

esc = html.escape


def num(val, scale=1, n=2, signed=False):
    if val is None:
        return "—"
    val *= scale
    if abs(val) < 0.5 * 10 ** (-n):
        val = 0.0
    return format(val, ("+" if signed else "") + "." + str(n) + "f")


def cm(v, d=2):
    return num(v, 100, d)


def summ(k, q="mean", scale=100, n=2):
    return num(stats[k][q], scale, n)


def worst(k):
    valid = [r for r in rows if r.get(k) != None]
    if not valid:
        return "无可用输出"
    r = max(valid, key=lambda r: abs(r[k]))
    return r["case"] + " 号 " + r["stand"]


def result(flag):
    if flag is None:
        return '<b class="bad">缺测</b>'
    return '<b class="good">通过</b>' if flag else '<b class="bad">未过</b>'


def table(headers, values, cl=""):
    return (
        '<table class="'
        + cl
        + '"><thead><tr>'
        + "".join("<th>" + h + "</th>" for h in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join("<td>" + str(x) + "</td>" for x in line) + "</tr>"
            for line in values
        )
        + "</tbody></table>"
    )


def metrics(tuples):
    return (
        '<div class="metrics">'
        + "".join(
            f"<div><span>{key}</span><strong>{v}</strong></div>" for key, v in tuples
        )
        + "</div>"
    )


stamp = (
    dt.datetime.fromisoformat(s["checked_utc"])
    .astimezone(dt.timezone(dt.timedelta(hours=8)))
    .strftime("%Y.%m.%d")
)


def head(k, title, info):
    return f'<section><header>VDGS &nbsp; / &nbsp; BLIND10B <span>{stamp} &nbsp;•&nbsp; 仿真验证 &nbsp;&nbsp; {k:02d} / 05</span></header><h1>{title}</h1><p class="lead">{info}</p>'


def note(title, desc, bad=False):
    return (
        '<aside class="'
        + ("warn" if bad else "")
        + '"><b>'
        + title
        + "</b><p>"
        + desc
        + "</p></aside>"
    )


def counts(k):
    return f"{s[k]}<small> / 10</small>"


def line_items(items):
    return (
        "<ul>"
        + "".join(f"<li><b>{title}</b>　{text}</li>" for title, text in items)
        + "</ul>"
    )


def bar(v, m):
    if v is None:
        return "—"
    return f'<div class="bar"><i style="width:{100 * v / m if m else 0:.2f}%"></i></div>{cm(v)}'


css = """
@page {size: A4; margin:14mm 16mm 16mm;
 @bottom-left {content:"PEK    /    机位引导系统      •      外参识别验证"; color:#576e7c; font:8pt 'Noto Sans CJK SC';}
 @bottom-right {content:"BLIND10B      /      " counter(page); font:bold 8pt 'DejaVu Sans'; color:#576e7c;}
}
*{box-sizing:border-box}
html{font:10pt/1.54 'Noto Sans CJK SC',sans-serif; color:#182f42}
body{margin:0} section{break-after:page}section:last-child{break-after:auto}
header{border-bottom:1.6pt solid #13364a; padding-bottom:2.3mm;color:#007974;font-weight:bold;letter-spacing:.06em;font-size:9pt}
header span{float:right;color:#536779;font-weight:normal;letter-spacing:.02em}
h1{margin:5mm 0 1.8mm;font-size:21pt;line-height:1.3;color:#102d43}
p{margin:1.3mm 0}.lead{color:#40586a;font-size:10pt;line-height:1.65}
h2{margin:5mm 0 2.2mm;font-size:12.5pt;line-height:1.35;color:#113c54}
h2 small{font-size:8.3pt;float:right;color:#516675;padding-top:1mm;font-weight:normal}
.metrics{display:flex;justify-content:space-between;background:#12354c;color:white;padding:3.8mm 0;margin:4.5mm 0}
.metrics div{width:25%;padding-left:4mm;border-right:0.4pt solid #497082}
.metrics div:last-child{border:0}
.metrics span{display:block;font-size:8.6pt;color:#d3eceb}
.metrics strong{display:block;font: bold 17.5pt/1.5 'DejaVu Sans','Noto Sans CJK SC'}
.metrics small{font-size:10pt;color:#c2ebe7}
table{border-collapse:collapse;width:100%;font-size:9.1pt;line-height:1.38; font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:1.55mm 1.35mm;white-space:nowrap;border-bottom:.45pt solid #d9e2e7}
th{color:#20495b;background:#e6eff2;font-size:8.5pt}
td:first-child, th:first-child{text-align:left}
tr:nth-child(even) td{background:#f6f9fa}
td:first-child{font-weight:600}
.main td:nth-child(2),.main th:nth-child(2){text-align:left}
.main td{padding:1.9mm 1.3mm}.main th{padding:1.8mm 1.3mm}
.bar{width:23mm;display:inline-block;text-align:left;background:#e0e9ec;vertical-align:middle;margin-right:1.8mm;line-height:0}
.bar i{height:1.65mm;background:#11847f;display:block}
.good{color:#04746f}.bad{color:#ad361d}
aside{margin:4mm 0 0;border-left:2.6pt solid #07807d;padding:2.6mm 3.4mm;background:#eff7f6;break-inside:avoid;font-size:9.5pt}
aside b{color:#056b67} aside p{margin-bottom:0} aside.warn{border-color:#bf551c;background:#fff4ea}aside.warn b{color:#9e3717}
small,.sub{font-size:8.6pt;color:#546b79}.sub{margin-top:2.3mm}
ul{padding-left:5mm;margin:1.8mm 0}li{margin:1.8mm 0}
.hash{font:7.6pt/1.55 'DejaVu Sans Mono';color:#27495a}
.compact td,.compact th{font-size:8.5pt;padding:1.45mm 1.2mm}
"""
pers = "translation_error_m"
ang = "angle_deg"
pages = []
issues = [(r["case"], esc(r["issues"])) for r in rows if r["issues"]]
t = head(
    1,
    "更新版外参识别验证 · 第二轮",
    f"本次新生成 {s['models']} 种机型、{s['stands']} 个已知机位的靠泊序列，每段 90 秒。用本机更新版完成主测和复测，全部结果封存后再读取真值与点云。没有用本批数据重新校准、调参或替换样本。",
)
t += metrics(
    [
        ("主测位姿通过", counts("pose_pass")),
        ("复测位姿通过", counts("holdout_pose_pass")),
        ("全项通过", counts("full_pass")),
        ("主测检出停位线", str(s["stop_count"]) + "<small> / 60</small>"),
    ]
)
t += "<h2>逐架结果<small>位置为三维距离，单位 cm　·　旋转为相对转角</small></h2>"
tab = []
for r in rows:
    tab.append(
        [
            r["case"],
            r["model"],
            r["stand"],
            bar(r.get(pers), stats[pers]["max"]),
            cm(r.get("camera_error_m")),
            num(r.get(ang), 1, 4),
            result(r.get("pose_pass")),
            result(r.get("holdout_pose_pass")),
            result(r["full_pass"]),
        ]
    )
t += table(
    ["编号", "机型", "机位", "雷达位置", "相机位置", "旋转 °", "主测", "复测", "全项"],
    tab,
    "main",
)
t += '<p class="sub">条形长度按本批最大位置误差缩放。相机与雷达通过固定外参关联，共用同一旋转误差。全项需要两组位姿、标线及点云检查均通过。缺失项不计入通过数。</p>'
t += "<h2>位置和旋转误差</h2>"
t += f"<p>主测雷达位置误差平均 <b>{summ(pers)} cm</b>，最大 <b>{summ(pers, 'max')} cm</b>（{worst(pers)}）。旋转误差平均 {summ(ang, 'mean', 1, 4)}°，最大 {summ(ang, 'max', 1, 4)}°（{worst(ang)}）。相机光心位置误差平均 {summ('camera_error_m')} cm。</p>"
if issues:
    t += note(
        "未通过或缺测的场景",
        "。".join(f"{i} 号 {rows[int(i) - 1]['stand']} {e}" for i, e in issues) + "。",
        True,
    )
    t += '<p class="sub">' + cmptext + "</p>"
else:
    t += note("新旧版本对照", cmptext)
t += '<p class="sub">视觉仅估计纵向、横向和航向角。高度、俯仰和横滚取自安装约束。结论限于本次已知布局的仿真输入。</p>'
pages.append(t + "</section>")
t = head(
    2,
    "位置与方向误差",
    "以靠近航站楼的机位中心线端点为原点。纵向 X 指向远离航站楼的方向，横向 Y 指向面朝 +X 时的左侧，Z 向上。带符号误差取估计值减真值。",
)
t += "<h2>主测误差与复测结果<small>距离用 cm，重投影用 px，角度用 °</small></h2>"
tab = []
for r in rows:
    tab.append(
        [
            r["case"],
            num(r.get("dx_m"), 100, 2, True),
            num(r.get("dy_m"), 100, 2, True),
            num(r.get("dz_m"), 100, 2, True),
            num(r.get("origin_reprojection_px"), 1, 3),
            cm(r.get("cross_track_40m_m")),
            cm(r.get("holdout_translation_error_m")),
            num(r.get("holdout_angle_deg"), 1, 4),
            cm(r.get("repeat_position_m")),
        ]
    )
t += table(
    [
        "编号",
        "ΔX",
        "ΔY",
        "ΔZ",
        "重投影",
        "40 m 横偏",
        "复测位置",
        "复测旋转",
        "两次位置差",
    ],
    tab,
)
t += '<p class="sub">40 m 横偏按中心线前方 40 m 处的横向偏移计算。复测使用同一视频中另一组互不重叠的帧。两次位置差衡量重复性，样本总数仍为 10。</p>'
t += "<h2>主测误差分布<small>按绝对值统计，P95 采用线性插值</small></h2>"
tab = []
for label, k, scale, n in [
    ("雷达位置 / cm", pers, 100, 2),
    ("相机位置 / cm", "camera_error_m", 100, 2),
    ("纵向 / cm", "dx_m", 100, 2),
    ("横向 / cm", "dy_m", 100, 2),
    ("旋转 / °", ang, 1, 4),
    ("原点重投影 / px", "origin_reprojection_px", 1, 3),
    ("40 m 横偏 / cm", "cross_track_40m_m", 100, 2),
]:
    tab.append(
        [label, stats[k]["n"]]
        + [summ(k, q, scale, n) for q in ["mean", "median", "rmse", "p95", "max"]]
    )
t += table(["项目", "有效数", "平均", "中位", "均方根", "P95", "最大"], tab)
t += note(
    "主测和复测分别判定",
    "原规则要求 |ΔX| ≤ 75 cm、|ΔY| ≤ 25 cm、|ΔZ| ≤ 10 cm，旋转误差 ≤ 0.30°，原点重投影误差 ≤ 1.5 px，40 m 处横偏 ≤ 25 cm。以上六项须同时满足。三维距离用于说明误差大小，判定时使用各分轴的阈值。",
)
t += '<p class="sub">报告显示值经过四舍五入，判定使用未舍入数值。P95 仅描述本批样本的分布，10 组数据不足以估计真实运行的尾部风险。</p>'
pages.append(t + "</section>")
t = head(
    3,
    "停位线与点云核验",
    f"主测识别 {s['stop_count']}/60 条停位线，复测识别 {s['holdout_stop_count']}/60 条。点云核验解码 {s['frames']:,} 圈、{s['packets']:,} 个数据包，合计 {s['valid_points']:,} 个有效回波。点云没有参与外参识别。",
)
t += "<h2>原始观测与模板拟合<small>纵向绝对误差与端点距离，单位 cm</small></h2>"
tab = []
for label, k in [
    ("主测观测峰值", "primary_raw_dx_m"),
    ("主测拟合位置", "primary_fitted_dx_m"),
    ("复测观测峰值", "holdout_raw_dx_m"),
    ("复测拟合位置", "holdout_fitted_dx_m"),
    ("主测每条线较大端点误差", "primary_max_endpoint_m"),
    ("复测每条线较大端点误差", "holdout_max_endpoint_m"),
]:
    tab.append(
        [label, stats[k]["n"]] + [summ(k, q) for q in ["mean", "median", "p95", "max"]]
    )
t += table(["项目", "有效数", "平均", "中位", "P95", "最大"], tab)
t += '<p class="sub">观测峰值来自图像局部亮度响应。拟合位置还使用了既有模板的线间距与宽度约束。端点误差同时包含位姿和标线拟合误差。漏检单列，未用模板补齐计数。</p>'
t += f'<p class="sub"><b>目标线覆盖</b>　{coverage}。主测检出 {s["target_detected"]["primary"]}/10，复测检出 {s["target_detected"]["holdout"]}/10。没有飞机以 S4 至 S6 为目标线。</p>'
t += "<h2>逐架检查<small>端点取两次测量最大值，点云误差均用 cm</small></h2>"
tab = []
for r in rows:
    tab.append(
        [
            r["case"],
            str(r.get("stop_count", "—"))
            + " / "
            + str(r.get("holdout_stop_count", "—")),
            cm(r.get("max_stop_endpoint_m")),
            num(r.get("centerline_span_m"), 1, 1),
            cm(r.get("ground_median_abs_z_m")),
            r.get("moving_frames", "—"),
            r.get("matched_aircraft_rays", "—"),
            cm(r.get("aircraft_hit_p95_m")),
            cm(r.get("moving_alignment_p95_m")),
        ]
    )
t += table(
    [
        "编号",
        "主测 / 复测",
        "端点",
        "中心线 m",
        "地面",
        "动态帧",
        "机身射线",
        "机身 P95",
        "动态 P95",
    ],
    tab,
    "compact",
)
t += f'<p class="sub">机身抽查共 {s["matched_aircraft_rays"]:,} 条同目标射线。机身 P95 将实解距离对应的点与 Blender 射线交点作比较。动态 P95 比较同一变化回波在预测变换与真值变换下的位置差，不能当作飞机目标检测精度。</p>'
t += note(
    "全项验收的附加条件",
    "两次各需检出 6 条停位线，端点最大误差 ≤ 20 cm，主测中心线有效跨度 ≥ 15 m。每架应有 900 帧、810,000 个数据包和至少 450 个动态帧。逐帧地面绝对高度中位数再取中位数应 ≤ 10 cm，两项点云 P95 均应 ≤ 100 cm。",
)
pages.append(t + "</section>")
t = head(
    4,
    "同一输入上的版本对照",
    "新版取自本机 Calibration/src 工作树，包含在 e1b1fef 之后尚未提交的修改。旧版取自上轮封存的五个部署文件。两版采用相同的 RGB、机位号、帧号、依赖和安装参数，分别在隔离进程中执行。",
)
t += "<h2>同视频逐项比较</h2>"
comparison = []
for label, v in [("新批次 Blind10B", cmp), ("上轮 Blind10 回放", hist)]:
    comparison.append(
        [
            label,
            str(v["pairs"]) + "/20",
            str(v["identical"]) + "/20",
            str(v["stops_equal"]) + "/20",
            "—"
            if v["max_matrix_delta"] is None
            else format(v["max_matrix_delta"], ".6g"),
        ]
    )
t += table(["样本", "可比对数", "预测一致", "停位线一致", "矩阵最大差值"], comparison)
t += '<p class="sub">每段视频有主测和复测两次输出。比较时只排除版本指纹，矩阵差值取相机和雷达 4×4 变换矩阵逐元素差的绝对最大值。旧版的历史结果来自已封存记录。上轮回放不计入本轮成绩。</p>'
t += note(
    "如何解读本次更新",
    cmptext
    + "主要改动为拆分目录、整理代码和修复解码器的断言检查。视觉估计公式、机位模板和验收阈值保持原样。",
)
t += "<h2>两组漏检都发生在 S5</h2>"
assert {q["case"] for q in weak} == {"01", "07"} and {q["stop_id"] for q in weak} == {
    "5"
}
t += "<p>01 号 G513 和 07 号 G521 各自的目标线 S1、S2 都检出，但两次都漏掉了非目标线 S5。上轮 G513 的视频在新版回放中仍两次漏检 S4。本轮 G513 的新视频两次都检出了 S4，机型和安装偏移也有变化。</p>"
diagnosis = []
for q in weak:
    part = q["split"]
    case = q["case"]
    d = loadpath(
        f"predictions/{case}/"
        + ("extrinsics.json" if part == "primary" else "repeatability.json")
    )
    if part == "holdout":
        d = d["holdout"]
    first, bar5 = d["stop_lines"][0], d["stop_lines"][4]
    assert not bar5["detected"] and bar5["x_m"] is None
    offset5 = bar5["measured_x_m"] - first["measured_x_m"] - bar5["template_x_m"]
    if case == "07":
        assert (
            bar5["score"] > 0.18
            and bar5["positive_fraction"] >= 0.35
            and abs(offset5) < 0.72 - 0.025 - 0.0125
        )
        reason = "线性插值复核未过¹"
    else:
        assert bar5["score"] <= 0.18
        reason = "图像响应不足"
    diagnosis.append(
        [
            q["stand"],
            "主测" if part == "primary" else "复测",
            num(bar5["score"], 1, 4),
            num(bar5["positive_fraction"], 100, 2) + "%",
            num(offset5, 100, 2, True),
            reason,
        ]
    )
t += table(
    ["机位", "帧组", "S5 响应", "正响应比例", "候选偏移 cm", "未通过条件"],
    diagnosis,
    "compact",
)
t += '<p class="sub">S5 响应须大于 0.18，正响应比例须至少为 35%。候选偏移取 S5 与 S1 的观测峰值之差再减模板间距，仅用于排查，未计入有效测量。</p>'
t += '<p class="sub">¹ 根据封存输出和判定逻辑推断。G521 两项响应达标，候选距搜索中心约 5.6 cm，远离 ±72 cm 窗口边界，剩余条件是线性插值峰值须大于 0.10。程序未保存该峰值，无法据此认定遮挡或反光等物理原因。</p>'
t += "<h2>模板约束对结果的影响</h2>"
if used:
    end = max(used, key=lambda m: float(m["max_endpoint_m"]))
    t += f"<p>检出项中，端点误差最大为 {cm(float(end['max_endpoint_m']))} cm（{end['case']} 号 {end['stand']} 的 S{end['stop_id']}）。主测原始纵向误差均值为 {summ('primary_raw_dx_m')} cm，使用既有模板约束后为 {summ('primary_fitted_dx_m')} cm，解读拟合精度时需考虑标线布局先验。</p>"
t += (
    '<h2>版本识别</h2><p class="sub">本机封存快照与评分机源码校验一致。新版 13 项单元测试全部通过。PCAP 使用本次重新编译的新版 C++ 解码器处理。</p><div class="hash">NEW  '
    + cmp["updated"]
    + '</div><div class="hash">OLD  '
    + cmp["previous"]
    + "</div>"
)
pages.append(t + "</section>")
t = head(
    5,
    "数据隔离与复核方法",
    "本轮使用更新后的 runtime 与 tests，沿用 16 个机位的模板库及工程验收规则。新样本仅用于验证。所有通过率的分母都保留预先确定的 10 个场景。",
)
t += "<h2>执行记录</h2>"
t += line_items(
    [
        (
            "生成前冻结",
            "先保存识别代码、相机内参、雷达到相机变换、模板库及 limits.json 的校验值。data-gen-A 锁定新种子和机位后生成 10 份靠泊数据。视频和随机种子均与历史 40 组不同。",
        ),
        (
            "隔离预测",
            "cal_dev-A 在禁用网络的独立文件系统中分别加载两版识别程序。测量输入只有每架的 RGB 视频和机位号。真值、点云、机型与安装偏移没有挂载到识别进程。",
        ),
        (
            "固定取帧",
            "主测帧号为 0、75、150、225、300、375、450，复测为 37、112、187、262、337、412、487。保留算法原有的图像聚合规则，不用复测替换主测。",
        ),
        (
            "先封存再评分",
            "10 组预测与异常记录完成后计算 SHA-256，再用新版验证器按场景读取真值、解码 OT128 数据包、核对射线与标线。最后重新检查算法和全部预测的校验值。",
        ),
    ]
)
t += "<h2>如何处理两个不同的坐标原点</h2>"
t += "<p>新版验证器以中心线近端和贯通停位线建立参考系。独立复核用仿真器保存的雷达位姿，将原点由该机型的停位点平移到近端标线，再核对正方向、位置、旋转和重投影误差。坐标变换只作用于评分参考系，保留预测矩阵原值。</p>"
t += "<p>雷达位置误差是两个原点坐标之差的欧氏距离。相机真值由同一雷达真值与固定的雷达到相机变换求得。两者共享安装参数和视觉证据，不能算作两份独立测量。</p>"
t += note(
    "适用边界",
    "本批使用同一机场仿真工程，停位线由同一标线贴图估算。雷达水平安装，距地面 6 m，标线高 2 cm。相机模型固定且无畸变，雷达使用示例校正与时序表，缺少对应实机采集包。结果只适用于上述条件，无法据此推断新标线、倾斜安装、复杂天气或真实机场的精度。",
)
t += "<h2>复查记录</h2>"
t += (
    f'<p class="sub">主机 {seal} 封存新版预测。评分机时钟比主机慢约 {offset:.1f} 秒，跨机时间记录已单独核对。评分前后预测清单一致。</p><p class="sub">识别代码和固定参数的 SHA-256</p><div class="hash">'
    + s["algorithm"]
    + "</div>"
)
t += (
    '<p class="sub">预测清单 predictions.sha256 的 SHA-256</p><div class="hash">'
    + s["predictions_manifest"]
    + "</div>"
)
t += '<p class="sub">附件包含逐架误差、主测与复测矩阵、标线测量、逐圈点云统计、机身对照点、冻结脚本和校验清单。原始 PCAP 仅保存在 wellocean。</p>'
pages.append(t + "</section>")
doc = (
    '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Blind10B | 10 架飞机外参识别独立验证</title><style>'
    + css
    + "</style><body>"
    + "".join(pages)
    + "</body></html>"
)
(D / "Blind10B-report.html").write_text(doc)
HTML(string=doc, base_url=str(D)).write_pdf(D / "Blind10B-report.pdf")
