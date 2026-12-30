# VDGS 工程约定

## Calibration 执行位置

- Calibration 的标定计算、测试与验证全部在 wellocean 的 `~/mingqi_workspace/VDGS/Calibration/src` 执行。本机同路径是代码和 Git 主工作区，负责编辑、提交与推送。同步和远端测试方式见 `Calibration/src/AGENTS.md`。开发验证与 `Calibration/current` 正式发布版隔离。

## 机场与数据根目录

- 新建靠泊场景或生成数据包时使用 `$vdgs-docking`。必须明确机场，未指定时先询问。包数默认 1，机型可选。仅在用户要求生成时启动仿真。
- 总索引 `~/MQ/VDGS/index.md` 和 `index.html` 负责机场导航。北京首都机场为 `ZBAA`，鄂州花湖机场为 `ZHEC`。每个机场独立维护 `~/MQ/VDGS/<ICAO>/{Cal,Reg,GT}` 及机场索引。以下批次、机位库、校验清单和相对路径均以所属机场目录为基准。旧 PEK 数据全部属于 ZBAA。禁止跨机场替用场景、机位或标线。
- 由执行智能体自行核验各类首例的双路视频、遮挡、安装和停位，通过后自行放行。失败时保留原种子及阈值，先排查再复验。旧批次固定脚本仅用于复现与查验。

## 工程和交付

- ZBAA 入口为 05_Models/PEK_Fleet_81.blend，保持同级相对链接 //PEK_332_Cycles.blend。
- 保护两个原工程及 03_Reference 下的 CAD ZIP。编辑另存副本，保留机位与原网格。
- 在工程根目录执行 ./06_Scripts/verify_scene.sh。日志与清单在 07_QA/Ubuntu，试渲染在 08_Exports/Ubuntu。
- 旧空场点云不适用于当前机队的扫描验证。

- 动态靠泊任务遵循 00_Inbox/VDGS_Docking_Prompt.md。所有视频和点云数据（含对照视频、PCAP 及含这些文件的压缩包）只通过共享盘交付，不通过飞书或其他消息渠道发送。跳过旧脚本的相关发送和回执检查步骤，保留文件生成、验收、归档及索引更新。
- 查找已有靠泊数据、标定样本和验收记录时，先查共享盘 `~/MQ/VDGS/index.md` 或可搜索的 `index.html`，按机场、批次和编号关联 `Cal`、`Reg`、`GT`。路径和盲测隔离规则见 `00_Inbox/VDGS_Docking_Prompt.md`。
- 全部靠泊批次、试验样本和相关验收数据直接写入 MQ 挂载盘 `~/MQ/VDGS/<ICAO>/`。Blender 场景渲染和仿真计算优先使用 wellocean 的 GPU。Blender 工程、模型、贴图、几何缓存和临时渲染帧可存放在 wellocean 本地。交付成果直接写入 MQ，不在 wellocean 本地暂存或保留副本。启动前确认挂载可写，必要时通过本机流式直写 MQ，无法写入时暂停并报告。视频放 `Cal`，PCAP 和其他数据放 `Reg`，Ground Truth 独立放 `GT`。保持批次及编号一致，更新根目录 `index.html` 和 `index.md` 并核对校验清单。
- 动态靠泊强制保留完整场景遮挡，执行静态提示词中的 OT128 输出检查和单例验收。不得以旧版简化流程直接批量交付。
