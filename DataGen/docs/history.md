# 历史脚本与当前依赖

[返回工作区](../README.md)

| 目录 | 用途和保留原因 |
|---|---|
| [airports/ZHEC_Lateral](../current/) | 当前主版本。24 个机位各自固定横移，带 CONFIG 交付。 |
| [airports/ZHEC_Shift6](../06_Scripts/airports/ZHEC_Shift6/) | 346 机位整套装置后移 6 米的单组试验，用于核对视野和安装。 |
| [airports/ZHEC_MastPilot](../06_Scripts/airports/ZHEC_MastPilot/) | 降低横臂、后移立杆、增加斜撑及简化外壳的首个试验。 |
| [airports/ZHEC1200](../06_Scripts/airports/ZHEC1200/) | 旧批次首例因横臂在仿真近距盲区内、无法满足支架回波检查而中止。保留机型库、计划、安装种子、路线和定时器原件。当前方案读取其中部分文件，不能删除。 |
| [airports/ZHEC346](../06_Scripts/airports/ZHEC346/) | 固定 346 机位的早期批次及原始相机交接配置。 |
| [airports/ZHEC](../06_Scripts/airports/ZHEC/) | 机场几何、机位标线及早期单例适配。 |
| [fleet30](../06_Scripts/fleet30/)、[fleet50](../06_Scripts/fleet50/)、[fleet100](../06_Scripts/fleet100/)、[fleet200](../06_Scripts/fleet200/) | 北京首都机场历史批次与机型组合。通用 ZBAA 技能使用 fleet200 的部分模板。 |
| [pilot](../06_Scripts/pilot/)、[dock](../06_Scripts/dock/) | 早期靠泊与雷达封包代码。pilot 的远端 packet.so 及 offline 仍在使用。 |
| [blind10](../06_Scripts/blind10/)、[blind10b](../06_Scripts/blind10b/) | 早期盲测和分层遮挡。当前依赖远端 blind10b/layered.so 以及本机相应通知配置。 |
| [signs](../06_Scripts/signs/)、[store](../06_Scripts/store/) | 北京机位标牌及历史 MQ 目录维护。 |
| [06_Scripts](../06_Scripts/) 顶层 | Blender 打开、场景核验和巡览脚本。旧输出仍在原处。 |

历史目录下的启动、同步、发送和发布脚本保留原逻辑。查历史信息优先打开源码、记录或 MQ 索引。旧脚本中的发件方式和本地交付路径不适用于新任务。

## 维护旧路径

当前脚本实际位于 `DataGen/06_Scripts/airports/ZHEC_Lateral/`，原工程的对应目录是兼容链接。提示词主版本位于 `DataGen/00_Inbox/VDGS_Docking_Prompt.md`。如需打包工程，使用下方归档中的真实文件或保留相对链接，不要对整个 DataGen 递归解引用，避免把 MQ、CAD 和历史视频一起打包。

[源码快照及还原说明](../archive/README.md)
