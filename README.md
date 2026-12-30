# VDGS

本仓库统一维护飞机泊位引导系统的代码和设计。入口按数据生成、标定、场景加载、识别和集成划分。

## 设计与实现

| 模块 | 设计 | 代码和运行说明 |
| --- | --- | --- |
| 数据生成 | [生成流程](DataGen/docs/workflow.md) | [DataGen](DataGen/README.md)、[仿真脚本](06_Scripts/) |
| Redis | [数据契约](design/vdgs_redis.md) | [场景加载](LoadScene/)、[识别接口](AVFusion/算法/src/接口/) |
| Calibration | [标定设计](design/vdgs_calibration.md) | [算法、机位库与验证](Calibration/src/README.md) |
| LoadScene | [场景加载设计](design/vdgs_load_scene.md) | [模块说明](LoadScene/README.md) |
| AVFusion | [识别设计](design/vdgs_avfusion_recognize.md)、[训练设计](design/AVFusion-Training-Design.html) | [识别](AVFusion/算法/src/识别/)、[训练](AVFusion/算法/Model/)、[测试验证](AVFusion/测试验证/) |
| Integration | [集成决策](Trial29/integration.md) | [决策入口](Trial29/decide.py)、[引导逻辑](Trial29/guidance.py)、[离线界面](Trial29/viewer/) |

## 使用说明

- [Trial29 联调记录](Trial29/README.md)对应[当时的接口快照](Trial29/design/)。开发时以 [design](design/) 内的接口文档为准。联调的预览值未核准，不能作为现场放行依据。
- [Dispatch](Dispatch/README.md) 保存离线调度代码。新检出目录没有运行状态和暂停标记。部署前核对环境、设备隔离、调度状态和输入路径。
- 生成及校验工具依赖 Linux、各模块的 Python 环境、外部 SDK 和独立数据目录。模型权重、场景资产、原始视频、雷达包、审批记录、批次计划、训练清单、运行日志及发送回执在仓库外维护。部分历史链接和验证命令需要原批次资料。
- 使用共享盘的脚本以 `mq.internal` 表示部署环境的 NFS 主机，执行前按实际挂载配置。旧版通知脚本使用 `VDGS_FEISHU_USER_ID` 和 `VDGS_FEISHU_CHAT_ID`，不要将实际收件人或凭据提交到代码库。含文件指纹的批次在部署时需依据实际版本重新核验清单。
- 本仓库从当前工作树建立独立历史。旧版文档中的提交号和路径对应历史工作区。

## 本地部署配置

已有部署可能在脚本里直接使用本机通知目标和文件服务器地址。迁移工作区通过仅限本地的 Git 属性在入库时转换为环境变量和主机别名，原脚本留在本机。新克隆只包含可移植版本。部署时请勿沿用旧环境的文件摘要作为新版本的验收依据。
