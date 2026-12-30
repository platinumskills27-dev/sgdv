# 标定验证

验证只读已有输入，结果写入另一个新目录。验证程序不会重新拟合外参或自动批准部署。以下命令从 wellocean 上的 `~/mingqi_workspace/VDGS/Calibration/src` 执行。

```bash
python -B -m tests.validation --calibration output/results/346/calibration.json --output output/results/check-json
python -B -m tests.validation --run output/results/346 --output output/results/check
python -B -m tests.validation --run output/results/346 --video short/sample.mp4 --output output/results/check-video
```

- 升级结果目录的 `run.json` 为 `vdgs.stand-line-upgrade.v1` 时，`--run` 核对新清单、摘要和 S 系属性，报告 `scope=upgraded_product`，不提供回放。原始图像和点云仍需在原完整目录中核对。
- 单文件模式检查坐标约定、矩阵旋转、正反变换、传感器变换链、相机参数、数量和原点可投影性。只需 `calibration.json`，可用于数据生成前核对。
- 目录模式接收[算法](../../algorithm/README.md)产生的单组目录，例如批次中的 `output/results/batch/01`。先核对保存时的文件哈希，再检查原始外参、综合配置和图像原点投影。自动组展示原图及识别图。现场组检查点云帧索引、点数、数值有效性，有同步采集时还检查同步帧原始点变换与保存点云是否一致。
- 输入 `--video` 时需要现场标定时已指定同一视频、原始时间索引与 `--export-clouds`。额外安装 FFmpeg 和中文字体，可用 `--ffmpeg`、`--font` 指定。回放用主机时间关联，曝光时刻未经独立核验。

查看 `validation.json`。返回 0 和 `consistent` 表示通过已执行的一致性检查。返回 3 表示标定已拒绝，页面可显示已有的排查证据。返回 2 表示输入损坏、文件混用、计算或渲染失败。三者均不代表通过现场精度验收。此前仿真专用 GT 校验保留在 `tests.validation.validate`、`tests.validation.evaluate`、`tests.validation.proof`，依赖完整仓库的 Fleet30 资料与解码工具。

完整目录模式可打开 `index.html`。现场页中绿色圆圈为图像检出位置，青色为人工标记，库内参考图单独绘制。三维点云预览在 `mapping.png`，可选视频在 `review.mp4`。需要编辑时在对应机场的标注页面打开原图，再载入本目录的 `projection.json`，重新求解时使用新的输出目录。
