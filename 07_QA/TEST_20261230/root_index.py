from common import *
import re
stats=rd(j/'split_snapshot.json');n=stats['accepted'];m=stats['train'];stamp=stats['stamp']
assert dst.is_dir()
old=(j/'index.md.before').read_text()
ids='、'.join(a['id'] for a in samples)
md=f"""# MQ · VDGS 飞机靠泊数据集

数据根目录为 `~/MQ/VDGS/`。这里保存北京首都机场（ZBAA）和鄂州花湖机场（ZHEC）的飞机靠泊仿真，以及单独归档的现场采集和评估资料。每组仿真覆盖最后转弯、沿机位线进位、减速和停稳。

[新测试集 · 10 组](TEST数据/index.md)　|　[测试清单](TEST数据/test.csv)　|　[训练编号](TEST数据/train.txt)　|　[机器可读划分](TEST数据/split.json)　|　[机场导航](index.html)　|　[可搜索盘点报告](MQ_inventory.html)

## 规模与批次

以下为 **{stamp}（北京时间）** 的入库快照。原始批次共 **{401+214+n:,} 组**，其中北京 401 组、鄂州 {214+n:,} 组。包含历史测试和试验，按批次与编号计数。新建的 `TEST数据` 是原批次副本，不重复计数。HTML 盘点报告有自己的统计时间。

| 机场 | 数据 | 组数 | 内容与入口 |
|---|---|---:|---|
| ZBAA | Fleet30、Fleet50、Fleet100、Fleet200 | 380 | [多机型客货机靠泊](ZBAA/index.html)，覆盖廊桥及货机坪立杆等场景 |
| ZBAA | Blind10、Blind10B、Pilot_A380_G518 | 21 | [两轮盲测与 G518 单机试验](ZBAA/index.md) |
| ZHEC | {b} | {n:,} / 1,200 | [3 号货机坪训练集](ZHEC/Reg/{b}/index.html)，12 种机型、24 个机位，按机位固定安装，立杆横移在 ±3 米内 |
| ZHEC | ZHEC346_20261224 | 200 | [346 机位固定安装](ZHEC/Reg/ZHEC346_20261224/index.html)，MQ 只含 051–250，另有点云与像素对齐视频 |
| ZHEC | ZHEC_TEST10_20261228 | 10 | [早期横向偏移测试](ZHEC/Reg/ZHEC_TEST10_20261228/index.html)，与正式批次前十组共用轨迹及点云 |
| ZHEC | 单组试验 | 4 | [105、307 机位和两次 346 机位安装试验](ZHEC/index.md) |

正式训练集持续更新。查看 [实时验收进度](ZHEC/Reg/{b}/QA/progress.json) 和 [批次清单](ZHEC/Reg/{b}/cases.json)。清单定期刷新，逐组接收时应核对 QA 下相同编号的 `case-编号.json` 和 `ingest-编号.json`。旧计划 ZHEC1200_20261225 的诊断资料不计入完整靠泊组。

## TEST数据与训练划分

从鄂州 3 号货机坪正式批次中选出 **10 组**，覆盖 10 种机型、9 个机位，波音与空客各 5 组。客机 9 组，货机 1 组。原始编号为 **{ids}**。333 机位使用两条不同路线。

1. 测试时使用 [TEST数据目录](TEST数据/) 内的副本，按 [test.txt](TEST数据/test.txt) 读取。每组的视频、雷达包、配置与真值都有 [直达链接](TEST数据/index.md)。
2. 训练时从 `ZHEC/` 下的原批次读取 [train.txt](TEST数据/train.txt) 中的 **{m:,} 组**。这是上述快照中去掉测试编号的清单。原批次仍有这十组，直接遍历全目录会造成训练与测试重叠。
3. 原批次新增数据验收后，使用全部已验收编号减去 [split.json](TEST数据/split.json) 中的 `test_ids`，保留编号前导零。跨批次合并时同时排除其中列出的 PCAP 校验值。旧 TEST10 的 PCAP 和点云视频与正式批次 0001–0010 相同，本次抽样已避开这些组。
4. 本次只按样本隔离，测试机位可能也出现在训练集中。已使用这些样本训练过的模型不能将它们当作未见过的样本。盲测需隔离 GT、带目标标记的 CONFIG、QA、划分清单及含标签的文件名。

## 文件结构

原始数据按 `机场/类别/批次/编号/` 组织。新测试集按 `TEST数据/类别/{b}/编号/` 组织，保留源批次目录名。北京 G518 单机试验直接使用批次目录。早期批次可能没有单独的 CONFIG 文件。

| 目录 | 文件 | 内容 |
|---|---|---|
| Cal | rgb.mp4、lidar.mp4 | 90 秒相机画面和由 PCAP 解码的纯点云回放。鄂州横向训练集的 RGB 为 4096×3000，点云视频为 1280×720 |
| Reg | OT128.pcap、angles.csv、fire.csv | 禾赛 OT128 仿真点云、角度与发射时序表 |
| Reg | camera.json、verified.json、QA/ | 相机参数、传感器间变换、射线验证、解码和验收资料，具体文件随批次变化 |
| GT | gt.json、lines.csv | 逐帧航向、鼻轮位置、飞机姿态、中心线与停位线。鄂州横向批次每组 900 帧，10 Hz |
| CONFIG | config.json | 机位号、雷达坐标系下的中心线、停位线数量与端点、编号、适用机型和目标标记，距离单位为米 |
| ZHEC/Site | 现场 PCAP 和浏览资料 | [现场数据浏览](ZHEC/Site/vdgs/Trial29_20261229/index.html)，独立于仿真批次 |

机位库提供 [北京 397 个机位](ZBAA/Reg/StandLibrary/stand_library.html) 和 [鄂州 151 个机位](ZHEC/Reg/StandLibrary/stand_library.html) 的标线资料。实际仿真覆盖范围以对应批次清单为准。

## 机场索引与历史试验

"""+old[old.index('- [ZBAA'):].replace('【测试数据】ZHEC','【旧 TEST10】ZHEC')
html0=(j/'index.html.before').read_text()
html=html0.replace('<a href="ZBAA/index.html">','<a href="TEST数据/index.md">TEST数据 · 鄂州正式批次抽取的 10 组与训练划分</a><a href="index.md">数据集说明 · 批次与文件结构</a><a href="MQ_inventory.html">可搜索盘点报告 · 历史快照</a><a href="ZBAA/index.html">',1)
assert html!=html0
for root,doc in [(D,md),(dst,(dst/'index.md').read_text())]:
 for k in re.findall(r'\]\(([^)]+)\)',doc):
  target=(D/k[3:] if root==dst and k.startswith('../') else root/k)
  assert target.exists(),target
for x in re.findall('href="([^"]+)"',html):assert (D/x).exists(),x
assert set(re.findall(r'\]\(([^)]+)\)',old))<=set(re.findall(r'\]\(([^)]+)\)',md))
for filename,content in [('index.md',md),('index.html',html)]:
 file=D/filename
 assert file.read_text() in [(j/(filename+'.before')).read_text(),content]
 put(file,content,True)
 (j/filename).write_text(content)
print('index OK',n,m,401+214+n,stamp)
