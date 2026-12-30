# 标定算法

在 wellocean 的 `~/mingqi_workspace/VDGS/Calibration/src` 运行 `python -B -m algorithm auto` 或 `python -B -m algorithm manual`。两种方式共用 [result.py](result.py)。每次使用新目录。安装 Python 3.12 和 [锁定依赖](../requirements-lock.txt) 后可离线工作。下文假定已激活工程虚拟环境。

## Trial29 的 v2 隔离预览

[联调设计与操作记录](../../../Trial29/cal.md)中列出固定输入、帧组、门槛与补救条件。仅支持 ZHEC_TEST10_20261228 的 4096×3000、10 Hz 单回波组合。在 wellocean 开发区执行，不连接生产。例子中的目录由调度端准备。

```bash
cd ~/mingqi_workspace/VDGS/Trial29
./cal.sh /dev/shm/trial29/0001
```

* cal.sh 调用 [trial_v2.py](trial_v2.py)，内部运行 [joint.py](joint.py) 的联合求解和按需触发的 [crossbars.py](crossbars.py) 双侧复核。两次均视觉拒识后才可单独运行 cal_edges.sh。其[原图边缘复核](native_edges.py)使用另三组观测。0007、0009 的独立 [cal_marks.sh](../../../Trial29/cal_marks.sh) 还要求前三次拒识及 [cal_marks.json](../../../Trial29/cal_marks.json) 目视标记，按 [marked_trial.py](marked_trial.py) 做复核。
* 在 D/calibration.json 查找最终 v2 候选。在 extrinsics 中按列向量左乘，S1 原点，X 面向机坪时向右、Y 向机坪、Z 向上。内部拟合保留旧轴，输出按 (−旧 Y，旧 X，旧 Z) 转换。camera 使用原视频内参、畸变和像素中心。stand_line.stops 的编号由 S1 递增，observed_y_m 为纵向实测，template_y_m 为模板值。线长只用于模板绘制，未测端点填空值。
* 校验 evidence_ref 所指向的最终证据和同级 run.json。D/calibration_run 下的先前拒识仍然保留。仅在 Redis 回环 16379 的回放域保存候选与事件。结果一律未经批准，禁止用于现场生效。联调环境还需同一虚拟环境的 node 用于 JSON 规范化。只读审查见 [测试说明](../tests/README.md)。
* 该版本限于离线试验。旧版 auto、manual、publish、upgrade 的参数与字段另见下文。

## 原有 v1 统一接口

| 输出 | 含义 |
|---|---|
| `run.json` | 当前组的状态、退出码、来源和文件哈希。批次根目录给出每组的 `codes` 与失败表。 |
| `calibration.json` | 成功时下游使用的唯一综合配置，协议为 `vdgs.calibration.v1`。 |
| `extrinsics.json` | 兼容旧流程的位姿与求解细节。 |
| `match_failed.json` | 条数不符或无法可靠提取标线时保留诊断，不产生综合配置与正式外参。 |
| 证据文件 | 自动分支保存 `frame.png`、`review.png`。人工分支保存 `ground.json` 和 `review/` 中的原图、原始标注、内参、人工候选及点云。 |

矩阵使用齐次列向量、行存储，平移单位米。`T_A_from_B` 左乘 B 系点得到 A 系点。机位系原点为靠航站楼的 T 形交点，X 远离航站楼，Y 为面向正 X 的左侧，Z 向上。综合配置中包含下列信息。

- `T_stand_from_lidar`、`T_stand_from_camera`、`T_camera_from_lidar` 及各自逆变换。设备系基准为 OT128，`T_lidar_from_lidar` 是单位矩阵。
- `camera` 含原图 K、分辨率和 OpenCV 畸变系数。`rectified_camera` 保持 K 与尺寸，畸变为零。统一用左上角像素中心为 (0, 0)。自动分支将 Blender 像素边缘主点换算为像素中心，主点各减 0.5 px。现场配置已经是像素中心约定。
- `blender.T_stand_from_blender_camera` 可在世界系与机位系一致时直接用作相机 matrix_world，已转换局部轴向。
- `stand_line.template_stops` 保存所选库内模板，`stand_line.observed_x_m` 是按机位 X 排列的实测横线位置，二者独立。`match` 只对比条数。
- `ground` 表示自动分支的标称安装约束或人工分支的实测地面。`approved` 保持 false，`algorithm_sha256` 标识求解器。文件哈希用来查混用和损坏，不能替代签名或外部真值。

## S 系停位线属性

`stand_line.stops` 为从靠楼端沿 +X 依次排列的停位线。保留原有 `template_stops` 和 `observed_x_m`。`frame_id=S` 与 `stand` 同系，`frame_ref` 绑定机位、模板版本、原点及轴向。停止线 ID、机型和几何来自模板。`observed_center_s_m` 是检测到的停位线与中线的交点。人工解算保留首个视觉峰值相对 O 的偏移。条数匹配后只按顺序生成候选，机型空串视为未知。

在 wellocean 上执行 `python -B -m algorithm upgrade --run <旧结果> --output <新目录>` 可离线补充属性，随后以 `python -B -m tests.validation --run <新目录> --output <核对目录>` 检查。旧结果、审核状态和原始观测保持不变，升级不自动写 Redis。详见[接口说明](redis-interface.md)。

## 单机位 Redis 输出

配置 `VDGS_REDIS_URL` 后，自动和人工单组求解完成时发布完整的 `calibration.json`，随后退出。用 `--no-redis` 可仅保存文件。批量求解不发布。若需补发，运行 `python -B -m algorithm publish --run <成功目录>`。进程退出码 4 表示发布未确认或连接配置有误，5 表示版本或有效期冲突。保留原始求解清单，禁止自动覆盖不同结果。

以 `HGET vdgs:calibration:ZHEC:346 calibration.json` 读取花湖机场 346 机位。详见 [接口文档](redis-interface.md)。

## 自动标定

```bash
python -B -m algorithm auto --airport ZBAA --stand G336 --video 01/rgb.mp4 --output output/results/auto01
python -B -m algorithm auto --airport ZBAA --fleet Fleet30 --stand-map stands.json --output output/results/batch
```

只读取 RGB 和选定机场的先验配置，使用原五文件引擎，适用固定的 1280 × 720 仿真相机与标称安装约束。每个批次目录独立处理。映射文件为编号到机位号的 JSON 对象。批次含拒绝时返回 3，含输入错误返回 2。成功状态为 `estimated`。

## 真实机场离线人工标定

标定无需联网、MQ、Blender、GPU 或仿真真值。

### 现场操作

1. 准备同一固定设备的短焦视频、原生 OT128 采集目录、相机内参和相机与雷达的相对外参。相对外参从 [sensors.json](runtime/sensors.json) 读取，单位米，方向为雷达到相机。默认[短焦配置](cameras/README.md)为现场试用估计，限未裁切、未经去畸变的 4096 × 3000 原图。更换设备后用 `--profile` 指定经复核的同格式配置。用设备专属修正表时同时传 `--angles` 和 `--firetimes`。
2. 选择停止区无遮挡的原始帧。下面的 `1393` 仅为本次样本的零起始帧号。命令生成无任何校正的 PNG。若已有原图和对应标注，直接使用原文件。重新编码会改变文件哈希。

```bash
python -B -m management.frame --video short/sample.mp4 --frame-index 1393 --output output/trial/frame.png
```

3. 在[机场选择页](../management/airports/index.html)进入对应机场的关键帧标注页，载入 `output/trial/frame.png`，指定机位并确认模板。先点近航站楼一端的 T 形交点 O，再点沿中心线远离航站楼的 X，尽量相距较远。A 和 B 是画面左、右横线端点。端点遮挡时选择遮挡，系统仍可生成 O、X 人工解算供复核。保存标注 JSON。现场只接受原尺寸静帧标注，以免混用仿真页面的 10 Hz 视频帧号和现场视频的真实帧率。
4. 使用实测数据解算。下例中 `capture` 是含有 `acquisition.json` 和分段 PCAP 的目录，`output/results/346` 必须是一个新目录。用实际标注文件名替换示例。每次运行独立写入。

```bash
python -B -m algorithm manual \
  --airport ZHEC --stand 346 --capture capture --start 60 --end 180 \
  --image output/trial/frame.png --annotation ZHEC_346_image_manual.json \
  --video short/sample.mp4 --frame-index 1393 --export-clouds --output output/results/346
```

- 时间按采集开始后秒数截取，左闭右开。每 100 ms 一帧，最少 5 帧。单个 PCAP 默认以首包为零。对已截取的 PCAP，可传入原始 `--epoch-utc` 及原时间范围，复现原始分箱。
- `--video` 和 `--frame-index` 同时使用时，检查原图与解码像素一致，并根据同目录 `frames.jsonl` 的主机时间关联雷达。采集目录还要核对启动标识。只提供图片和标注时可省略这两个参数，此时需人工确认采集配对，程序不会叠加不同步的点云。
- 默认只导出首、中、末和已关联图像时刻的点云。指定 `--export-clouds` 才保留全部点云，需为临时点云与导出点云预留空间。本次两分钟样本峰值约 2.4 GB，不含源数据。
- 自制模板先在对应机场的编辑页配置并核对实测尺寸，再在标注页关联机位，导出已绑定的机位库副本，用 `--library` 显式传入副本。原库保持不变。程序先核对机场、机位、模板编号和标注快照的文件一致性。图像匹配只使用模板的停止线条数。固定扫描区向远端延伸 16 m，更大的停止区可事先用 `--scan-depth` 指定 16 至 60 m 的范围。该值与查看的模板无关。

### 如何判断结果

以 `run.json` 和进程退出码为准。所有现场输出均带有人工复核属性，不自动下发设备。

| 退出码 | 状态 | 文件与用途 |
|---|---|---|
| 0 | manual_review | O、X 解算成功，图像检出条数与模板相同，写出 calibration.json 和 extrinsics.json。仍需复核相机、设备和现场精度。 |
| 3 | match_failed | 人工求解有效，图像条数与模板不符或扫描区域不可用。根目录仅写拒绝记录 match_failed.json，不发布 extrinsics.json。review/manual_pose.json 和点云只用于排查。 |
| 2 | error | 输入、时钟、点云或几何条件不满足。检查错误消息。中断产生的 incomplete 目录不可用。 |

- 运行 `python -B -m tests.validation --run output/results/346 --output output/results/check` 后打开 `output/results/check/index.html` 比较原图、去畸变图和套绘结果。“实测交点”中的绿色圆圈标出图像实测峰，浅青色为人工输入，浅粉点为同步回投。“库内参考图”单独显示黄色模板投影。标注页也可打开 `output/results/346/review/frame.png` 或原始图片，再载入 `output/results/check/projection.json`。现场投影使用原始畸变像素。更换点位、模板或机位会清除旧投影，编辑后应重新求解。
- `ground.json` 包含独立主测和复查窗口的高度、法向及残差。`review/clouds/frames.csv` 记录各帧 UTC 微秒时间范围。每个 NPY 文件是 N×4 float32 数组，列为机位系 X、Y、Z（米）与原始反射强度，含近场返回。用 `numpy.load(path, allow_pickle=False)` 读取。
- 可选回放需要 wellocean 上的 FFmpeg（libx264）和中文字体，需先指定同步视频并导出所有点云。回放脚本仅显示已求解的点位，拒绝状态贯穿整段视频。可用 `--ffmpeg` 和 `--font` 指定本地路径。

```bash
python -B -m tests.validation --run output/results/346 --video short/sample.mp4 --output output/results/check-video
```

### 算法与边界

1. [解码器](lidar.py) 支持实测 OT128 UDP 1.4、双回波 0x39、运行模式 0、约 600 rpm、0.1° 方位步进、4 mm 测距单位。输入为微秒小端经典 PCAP，Ethernet、IPv4、UDP 固定头，861 字节载荷。按接收时间分箱。检查包头、长度、方位、回波模式、序号和时间连续性。去掉零距离和相同距离的重复回波，保留不同距离的两次回波。按实际转速修正通道发射时刻。未验证载荷 CRC 和设备时钟精度。内置[修正表](ot128/)来自 Hesai SDK 2.0 OT128 示例，附[许可](ot128/LICENSE.txt)，采用通用表时结果仅作估计。仿真解码器继续独立运行。
2. [地面模块](ground.py) 和 Fleet30 验证器共用确定性三点抽样、35 mm 垂向内点阈值和三轮最小二乘。以雷达原点为参考，在前方 10–40 m、左右各 18 m、低于传感器的范围内寻找地面。无需安装高度。最多 9 个时间窗做主测、8 个交错时间窗复查。高度差限制 0.10 m，法向差限制 0.30°，仅用于稳定性筛查。高度为雷达原点到拟合平面的垂直距离，机坪坡度、非平面和回波修正误差会影响结果。
3. [位姿模块](pose.py) 将人工像素点和图像分别按同一 K 和畸变系数校正一次。相机光心和射线转换到雷达系后与地面相交。O 为原点，OX 的单位向量为正 X，地面朝上法向为正 Z，Z 叉乘 X 得正 Y。OX 地面跨度至少 3 m。结果按齐次列向量表示，`T_stand_from_lidar` 左乘雷达点，末列是雷达在机位系中的位置。`T_stand_from_camera` 等于该矩阵乘相机相对外参的逆。世界坐标误差未经独立真值核验。
4. A、B 和停止线模板不参与 O、X 拟合。端点可以标记为遮挡。图像中从 O 前 0.85 m 扫描到设置的远端，按局部黄色色度或亮度找横线峰值，同一位置的左右臂合并为一条。无图像证据时不从模板补线。程序读取模板总条数，只有实测数量相同才匹配，不核验长度、间距、端点偏差和机型。保留标注格式、文件绑定、相机模型和地面稳定性检查。
   `run.json` 给出 `match_scope = stop_count_only`、`observed_count`、`expected_count` 和 `scan_depth_m`。`review/manual_pose.json` 中 `match.visual.observations[].x_m` 是实测交点相对 O 的纵向坐标。过近、遮挡和低对比度可能导致漏检，其他标线可能造成多检。条数相同也可能存在错误对应，不能据此确认外参精度，所有现场输出仍需人工复核。
5. 在源码根目录运行 `python -B -m tests.package --field` 生成可移植的离线源码包，排除样本、既往结果、通知工具和虚拟环境。源代码包不包含 Python 依赖、FFmpeg 或机场图库照片。部署机需预装依赖。
