# VDGS 数据生成工作区

本机入口为 `~/mingqi_workspace/VDGS/DataGen`。这里维护 Blender 靠泊生成、OT128 扫描、双路视频、真值、机位配置、验收与 MQ 交付。打开 [导航页](index.html) 或直接进入 [当前脚本](current/)。

**截至 2026-12-28，ZHEC_Lateral_20261228 只完成预检，尚未录制。** 现有授权为整理工程，未启动批量计算或定时任务。实时情况以 MQ 进度文件为准。

## 常用入口

| 工作 | 位置 |
|---|---|
| 当前计划和样本分配 | [生成计划](MQ/ZHEC/Reg/Plans/ZHEC_Lateral_20261228/index.html) · [逐组清单](review/schedule.csv) · [安装参数](review/stands.csv) |
| 生成要求 | [静态提示词](00_Inbox/VDGS_Docking_Prompt.md) · [工程约定](references/AGENTS.md) · [靠泊技能](references/vdgs-docking/SKILL.md) |
| 当前批次 | [参数说明](current/README.md) · [计划脚本](current/plan.py) · [批次控制](current/batch.py) · [机位配置导出](current/stand_config.py) |
| 交接资料 | [脚本与环境](docs/workflow.md) · [数据和验收](docs/delivery.md) · [历史工作](docs/history.md) |
| 346 机位 | [支架布局图](review/support-layout.png) · [立杆调整](MQ/ZHEC/Reg/ZHEC_MastPilot_20261228/index.html) · [后移 6 米](MQ/ZHEC/Reg/ZHEC_Shift6_20261228/index.html) · [CONFIG 样例](review/config.json) |
| 正式数据 | [MQ 总索引](MQ/index.html) · [北京首都 ZBAA](MQ/ZBAA/index.html) · [鄂州花湖 ZHEC](MQ/ZHEC/index.html) |
| 源码归档 | [归档说明](archive/README.md) · [文件清单](archive/inventory.csv) · [校验清单](archive/SHA256SUMS) |

## 只读检查

以下命令不启动录制、审批、调度或消息发送。默认在本机执行。使用前先确认 `~/MQ` 已挂载。

~~~bash
cd ~/mingqi_workspace/VDGS/DataGen
./bin/status
./bin/check
./bin/check --remote
(cd archive && sha256sum -c SHA256SUMS)
~~~

`status` 读取新批次在 MQ 的状态。`check` 校验计划、安装、场景和计算脚本。加 `--remote` 会通过 wellocean 核对 GPU、雷达库和远端脚本。旧批次的服务状态与新批次分开。

## 目录归属

| 目录 | 内容与维护方式 |
|---|---|
| `current/` | 本机主版本的快捷入口，指向 `06_Scripts/airports/ZHEC_Lateral/`。此目录内是真实脚本、计划与预检记录。 |
| `00_Inbox/` | 数据生成静态提示词的主版本和原始需求入口。 |
| `06_Scripts/` | 当前生成代码和按原名组织的历史脚本入口。历史目录通过链接引用原件，另有压缩快照。 |
| `02_Tools/`、`03_Reference/`、`05_Models/` | 工程共用的 Blender、Python、CAD 和模型链接，保持原资产位置。 |
| `07_QA/`、`08_Exports/` | 旧验收和试验导出链接。新交付只写 MQ。 |
| `references/`、`review/`、`MQ/` | 工程规则、标定参考、已安装技能及共享盘资料的链接。对链接内文件的编辑会影响原件。 |
| `bin/`、`docs/`、`archive/` | 本目录的检查工具、中文说明及独立源码快照。 |

旧路径 `~/mingqi_workspace/VDGS/06_Scripts/airports/ZHEC_Lateral` 和 `~/mingqi_workspace/VDGS/00_Inbox/VDGS_Docking_Prompt.md` 通过相对链接指向这里。两处访问同一份文件。原脚本仍以 VDGS 为运行根目录。远端保留原计算路径。

Calibration、calibration、Dispatch、Validation10、Validation10B 和 airports/cal346 属于标定、调度或独立验证工作，未迁入此目录。归档不包含私人会话、账户配置、代理运行状态或其他项目目录。
