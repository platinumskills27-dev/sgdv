# Calibration 工程规范

业务文件按 [algorithm](algorithm/README.md)、[management](management/README.md)、[tests](tests/README.md) 和 [output](output/README.md) 四个目录存放。测试目录包含[标定验证](tests/validation/README.md)。根目录只保留工程说明、依赖、配置和隐藏的开发环境。标定参数、坐标定义和使用示例见 [README](README.md)。以下约定将 pstack 的只读调查、操作边界和结果验证原则应用到本项目。

## 工作目录与数据目录

- 本机 `~/mingqi_workspace/VDGS/Calibration/src/` 是 Git 主工作区，用于编辑、审查、`git commit` 和 `git push`。保留未提交修改，按用户授权提交和推送。旧版小写 `calibration/` 仅供历史查阅。
- Calibration 的全部计算和验证在 **wellocean** 同路径 `~/mingqi_workspace/VDGS/Calibration/src/` 执行，包括自动和人工求解、点云处理、批量推理、单元测试、回归、独立验收与回放。远端或输入不可用时排查连接与数据访问，不回退到本机执行。
- 修改后在本机执行 `bash tests/wellocean.sh sync` 单向同步代码与配置。`bash tests/wellocean.sh test` 包含同步与远端单元测试。核对重命名和删除项，脚本不清理远端文件。记录实际验证版本，远端不做 Git 提交或推送。开发测试与 `Calibration/current` 发布版隔离，不向正式 Redis 写测试数据。
- 机位线库按机场维护。入口为 [机场选择页](management/airports/index.html)，本机正式库为 `management/airports/<ICAO>/Reg/StandLibrary/stand_library.json`。审核页 stand_library.html、配置页 editor.html 和 annotate.html、presets.js、核对表 audit.csv 与俯视图 StandViews/ 均在该机场库目录。勿将机场库或配置页放回 algorithm/runtime/。
- 共享盘数据在 `~/MQ/VDGS/<ICAO>/`。先查总索引和机场索引，按机场、批次和编号关联 Cal、Reg、GT。MQ 发布目录为 `Reg/StandLibrary/`，北京的 GT/StandViews 仅为历史存档。本机俯视图只保留在 `management/airports/<ICAO>/Reg/StandLibrary/StandViews/`，不创建平行的快捷目录，不把机位库、页面或图片链接到挂载盘。
- 在 management/manual/ 维护通用页面源文件，修改后执行 `.venv/bin/python -B -m management --rebuild` 生成两机场的离线页面。修改库时仅重建对应机场，核对 JSON、核对表和图片，并检查 SHA256SUMS。经授权发布后同步机场索引与 ZIP。标定时优先明确传入机场，省略时按已知的 <ICAO>/Cal/ 输入路径选择，其余路径沿用北京。禁止跨机场借用标线。

## 修改前

- 先确认任务涉及推理、独立验证、报告或交付中的哪一步。检查 Git 差异，保留已有修改。
- 标定算法使用 `python -B -m algorithm auto` 或 `manual`，成功后统一交付 calibration.json。现场人工标定读取实际 PCAP、短焦内参和原图标注。验证入口 `python -B -m tests.validation` 只读已保存的结果，输出到独立新目录。管理工具负责机位库和人工输入。
- 原 RGB 推理引擎只依赖 `algorithm/runtime/` 下的 `calibrate.py`、`vision.py`、`sensors.json`、`fleet30.json` 和所选机场的 `management/airports/<ICAO>/Reg/StandLibrary/stand_library.json` 共五个文件。保持真值、PCAP 和验证结果与推理输入隔离。
- `algorithm.runtime.calibrate.fingerprint(airport)` 读取上述五个文件的原始字节。只调整空白也会改变指纹。记录所用 Git 提交、机场、机位映射和指纹，保留历史验收清单。
- 本地可选用 pstack 的 `$how` 追踪入口和文件读写。项目级技能位于 `.agents/skills/` 时优先使用。没有安装 pstack 时，可直接执行下列检查。

## 运行与交付

1. 在 wellocean 的 `Calibration/src` 运行。使用 Python 3.12 和 [锁定依赖](requirements-lock.txt)。在已激活的环境中执行 `python -B -m unittest discover -s tests -v`。记录通过、失败和跳过数。回归测试默认使用 wellocean 上的 `../08_Exports/Fleet30/` 历史样本，缺少视频时跳过相关用例。可显式设置 `VDGS_VIDEO_FLEET`，建库核对目录可用 `--fleet` 指定。标定和测试不自动访问共享盘。
2. 按 [lint 基线](tests/lint-baseline.md) 运行与改动相关的检查。报告新增和已消除的提示。只读审查时关闭自动修复。
3. 每次批处理都用新的空输出目录，常规结果使用 `output/results/<批次>/`，试验使用 `output/trial/<批次>/`。失败重跑可能留下旧的 `extrinsics.json`。采用结果前核对退出码、`run.json` 中的 `total` 和 `errors`，并逐一核对输入与输出场景编号。
4. 声明推理结果保持一致时，用相同输入和环境逐场景比较输出，记录差异与覆盖范围。点云验收需要额外的 SDK、PCAP 和射线表，单独报告其执行情况。
5. 在 wellocean 的 `Calibration/src`使用 `python -m tests.<模块名>` 运行离线工具。验证结果、归档和消息回执分别写入 `output/results/`、`output/dist/` 和 `output/receipts/`。历史链接统一放在 output/legacy/ 下，仅供查阅。解码器写入 output/bin/，缓存写入 output/cache/。运行通知或远程批处理工具前确认授权、目标路径和接收方。

提交前检查暂存区。排除本地工具、虚拟环境、原始视频、PCAP、回执和生成物。
