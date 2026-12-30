# DataGen 工作约定

沿用 VDGS 根目录的 AGENTS.md 和 00_Inbox/VDGS_Docking_Prompt.md。这里负责靠泊数据生成，使用 vdgs-docking 技能时按实际机场、批次和用户指令选择流程。ZHEC 横移训练计划使用本目录 current 对应的专用控制器，参考 README.md、docs/workflow.md 和 docs/delivery.md。

- 从本机维护当前脚本和静态提示词。保留原路径兼容链接。历史批次与场景源文件保持原样。
- 查看或整理计划时使用 bin/status 和 bin/check。未要求生成时不启动录制、定时器或通知。授权生成后由助手核验首例。
- 正式成果只写 MQ。CONFIG 含目标停位线，和 GT 一起在盲测中隔离。其他项目的标定、识别、调度和评估代码留在原工程区域。
