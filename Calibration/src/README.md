# VDGS 标定

## 工程目录

| 目录 | 职责 | 常用入口 |
|---|---|---|
| [algorithm](algorithm/README.md) | 自动识别、人工解算、相机内参、雷达解码和外参输出 | `python -B -m algorithm auto` 或 `python -B -m algorithm manual` |
| [management](management/README.md) | 机场机位库、模板编辑、关键帧提取与人工标注 | [离线机场选择页](management/airports/index.html) 或 `python -B -m management` |
| [tests](tests/README.md) | 单元测试、独立验证、三维点云回放及报告工具 | `python -B -m tests.validation` |
| [output](output/README.md) | 保存结果、验收报告、试验记录、缓存和离线包 | `output/results/`、`output/trial/`、`output/dist/` |

下游读取 `calibration.json`。单机位也可通过 [Redis 输出接口](algorithm/redis-interface.md) 读取相同内容。使用本地文件时先检查同目录 `run.json` 的 `exit_code`，只有 0 表示生成成功。条数匹配和文件一致性不能证明现场绝对精度。自动与人工结果均保留 `approved: false`，未自动批准上线。验证不回写标定数据。

## 本地代码与远端执行

本机 `~/mingqi_workspace/VDGS/Calibration/src` 保留 Git 工作区，负责编辑、审查、提交和推送。在本机工程根目录执行 `bash tests/wellocean.sh sync` 同步代码与配置，或执行 `bash tests/wellocean.sh test` 同步并在 wellocean 跑单元测试。同步包含新增的非忽略源码文件，不清理远端旧文件。删除或重命名源码时要核对远端残留。

标定计算、测试、验证和回放都在 wellocean 的 `~/mingqi_workspace/VDGS/Calibration/src` 运行。使用该目录的独立虚拟环境，测试时取消 `VDGS_REDIS_URL`。`Calibration/current` 指向正式发布版，代码同步不会切换版本。

以下计算命令在 wellocean 的源码根目录运行。示例使用远端历史样本。输出目录需要新建，命令会拒绝复用。

```bash
.venv/bin/python -B -m management --airport ZHEC --stand 346
.venv/bin/python -B -m algorithm auto --airport ZBAA --stand G336 --video ../08_Exports/Fleet30/01/rgb.mp4 --output output/trial/example01
.venv/bin/python -B -m tests.validation --run output/trial/example01 --output output/trial/example01-check
```

真实机场的操作与配置见[现场标定流程](algorithm/README.md)。`algorithm/runtime/` 保留独立部署的五文件 RGB 引擎，下文的旧入口仍输出原格式。合并解算与验证的旧入口现为 `python -B -m tests.field.calibrate`。统一结果请用上表的算法入口。传感器配置保存在 `algorithm/cameras/` 和 `algorithm/runtime/sensors.json`，机位库和发布页保存在 `management/airports/`。执行 `python -B -m tests.package --field` 生成 `output/dist/VDGS-field-calibration.zip`。

### 已有脚本迁移

外部脚本中的 `runtime`、`cameras`、`validation`、`field` 包名依次更新为 `algorithm.runtime`、`algorithm.cameras`、`tests.validation`、`tests.field`。视觉入口按新相对路径读取同一份机场库，源码指纹随之改变。保留原始封存记录和原指纹。旧试验文件移至 `output/trial/`，其中记录的历史绝对路径保持原样。

## Fleet30 固定相机视觉自标定

[运行入口](algorithm/runtime/calibrate.py) 从固定相机的 RGB 靠泊视频估计 OT128 在机位坐标系中的位姿。每段视频独立求解。所有场景共用同一份代码、相机配置和检测参数。用机场和机位号查询 `stand_library.json` 中的标线模板。自动识别与现场人工标定都只核对实测停止线条数。完整的模板仍用于标注、显示与机型查询。

## 目录与部署

源码与图册的本地目录为 `~/mingqi_workspace/VDGS/Calibration/src/`。打开[机场选择页](management/airports/index.html)进入各机场的图册、模板编辑页、关键帧标注页和机位线库。共享盘按 `~/MQ/VDGS/<ICAO>/` 区分机场。

| 目录 | 内容 | 使用方式 |
|---|---|---|
| [algorithm/runtime/](algorithm/runtime/) | `calibrate.py`、`vision.py`、`fleet30.json`、`sensors.json` | 共用视觉算法与传感器配置，依赖 NumPy 和 OpenCV，输出审核图另需 Pillow。 |
| [management/airports/](management/airports/index.html) | `<ICAO>/Reg/StandLibrary/` | 每个机场独立保存一份 JSON、配置页、审核图册、核对表和图片。推理仅读该机场的 JSON。 |
| [tests/](tests/) | 单元测试、Fleet30 编号映射、仿真解码、批次验收、报告和打包工具 | 从仓库根目录用 `python -m tests.<模块名>` 运行。验证产物写入 `output/results/`，解码缓存位于 `output/cache/`。 |

下文相对路径从仓库根目录起算。独立部署请保留相对目录，复制 algorithm/runtime/ 中的四个文件和选定机场的 stand_library.json。可用 `algorithm.runtime.calibrate.deployment_files("ZHEC")` 列出五个绝对路径。使用 `python algorithm/runtime/calibrate.py` 或 `from algorithm.runtime.calibrate import estimate`。算法指纹包含本次所选机位库，切换机场或修改入口代码会改变指纹。历史验收保持原版封存。

按机场传入 `--airport ZBAA` 或 `--airport ZHEC`，省略时按已知的 `<ICAO>/Cal/` 输入路径识别机场，其余路径兼容北京旧命令。路径机场与参数冲突时拒绝运行。单独调用 `lookup` 时默认北京。Python 也可调用 `lookup("105", airport="ZHEC")` 或 `estimate(video, stand="216L", airport="ZHEC")`。每批限一个机场。查不到机场或机位时直接报错。花湖编号保留原样，纯数字 105 在北京对应 G105，在花湖对应 105。切换机位库不会改变相机内参、雷达安装约束和识别阈值。花湖查库通过不代表已验证外参精度。

## 适用条件和输出

适用于 Fleet30 的 1280×720、10 Hz、零畸变、固定广角相机、水平安装雷达和同一款黄色机位标线。雷达标称离机坪 6 m，标线平面高于机坪 0.02 m。视频估计纵向位置、横向位置和航向角。雷达相对标线平面的高度为 5.98 m，横滚、俯仰按水平安装约束处理。输出完整的 4×4 刚体变换，其中有三个自由度由安装条件确定。若设备高度或水平状态未知，仅凭这套算法不能完成六个自由度的独立估计。

机位坐标系是右手系，原点 O 位于靠航站楼一侧的机位中心线端点。+X 沿中心线远离航站楼，+Y 为面向 +X 时的左侧，+Z 向上。坐标与平移单位为米，角度单位为度。

- `T_stand_from_lidar` 将 OT128 的齐次列向量变换到机位系。前三行末列是雷达位置，左上角三阶矩阵的列向量是雷达各轴在机位系中的方向。
- `T_lidar_from_stand` 是上述变换的逆。`T_stand_from_camera` 是相机位姿。`T_camera_from_lidar` 来自用户提供的广角相机外参图，方向为雷达到相机。
- `yaw_deg` 由雷达局部 +X 轴相对于机位 +X 轴的平面夹角定义，正值为从上向下看逆时针。OT128 在该项目中朝局部 −Y 方向看向机位，故雷达 +X 轴的航向通常接近 90°。
- `markings` 中 0 为视觉识别的机位中心线，1 至 N 为按机位号选出的 N 条停止线（1 ≤ N ≤ 6）。横向长度取自机位模板，仅供绘图。纵向位置取自实测峰值，按远离航站楼的方向排序。检出条数与声明条数不符时拒绝匹配。`centerline_uv` 是输入图像内中心线端点坐标。
- `algorithm_sha256` 标识同一组推理代码和配置。`frames` 使用零起算的帧号。`frame_sha256` 标识解码后的原始 BGR 图像。

## 机位模板库与图册

[北京首都 ZBAA](management/airports/ZBAA/Reg/StandLibrary/stand_library.html) 和 [鄂州花湖 ZHEC](management/airports/ZHEC/Reg/StandLibrary/stand_library.html) 的文件结构相同。每个机场目录内含以下内容。

```text
management/airports/<ICAO>/Reg/StandLibrary/
├── stand_library.json   正式库，采用 v2 米制格式
├── stand_library.html   机位线图册
├── editor.html          模板编辑
├── annotate.html        关键帧标注
├── presets.js           本机场离线配置快照
├── StandViews/          按机位号命名的 PNG
├── audit.csv            逐机位核对表
├── SHA256SUMS           整库校验清单
├── README.md
└── CREDITS.txt
```

已发布的 MQ 副本在 `~/MQ/VDGS/<ICAO>/Reg/StandLibrary/`，完整包为同级 `<ICAO>_StandLibrary_v2.zip`。机位库、图册和手动配置可离线使用。每个机场仅保留一份本地俯视图，直接从机场选择页打开“俯视图目录”。PNG 不进 Git，独立获取时可从本机场完整包恢复。花湖库含 151 个机位、20 种模板、523 条停止线，包含 19 对左右分位，详见[花湖说明](management/airports/ZHEC/Reg/StandLibrary/README.md)。

### 北京首都机位线库

[stand_library.json](management/airports/ZBAA/Reg/StandLibrary/stand_library.json) 按地面机位编号建立索引。用 `stands[机位号].layout_id` 找到 `layouts` 中的局部几何和机型标注。按停止线条数区分 6 种几何，进一步按逐线机型标注区分 11 种样式。397 个机位中，1 至 6 条停止线分别对应 85、117、28、12、1、154 个机位。库中不含设备位姿、世界坐标、航迹或逐场景结果。

### 按机位号核对 Blender 俯视图

1. 打开本机[机位线图册](management/airports/ZBAA/Reg/StandLibrary/stand_library.html)。双击时载入该机场的离线快照，通过 HTTP 时读取同目录的 JSON。也可以选择或拖入本机场的 JSON。
2. 默认加载同级 StandViews/ 中的图片。也可点击“选择俯视图目录”打开本机场的文件夹，核对是否匹配 397 个机位。
3. 在“逐类审核”或“全部样式”中点击机位号。可按机位号、机型、停止线条数或编号依据筛选。左右箭头在当前筛选的同类机位间切换。点击图片放大，按 Esc 关闭。
4. 上方是机位全景，左下是停止区，右下是地面编号。编号只含数字时文件名加 G，如地面 513 对应 `G513.png`。W113 等字母编号原样保留。页面按机位号匹配文件名，缺图或重名时给出提示。图形、尺寸、机型和机位对应关系来自当前 JSON。

每张图为 854 × 480 像素。Blender Cycles 从原场景的 GE01 至 GE07 读取地面网格和原始贴图。为方便看清标线，单独渲染道面，省略飞机、建筑、廊桥和磨损叠层。取景由网格上的停止区、引导线和地面编号确定。渲染不叠画模板。图像与库来自同一场景，编号关联共用了建库逻辑，因此仍需根据全景人工核对机位归属，尤其是“平面图判读”和“编号冲突”项。

- 第一条贯通线为 S1，其与中心线的交点为原点。图中显示停止区，中心线的延伸段仅作方向示意。机型标注为空表示此处有横线但没有独立的机型文字。G360 的两条横线分别标有 A300 等和 A320 等机型。G336 与 G358 都有六条，S2 的标注不同。
- 编号来自机场场景的地面文字。279 处两侧编号一致，96 处沿引导线追踪到编号，22 处根据平面图判读，标为 `review` 供复核。飞机对象名 G464、G240 分别对应地面 G406、G239，采用地面编号。可用图册的“编号冲突”筛选查看这两组所涉的四个机位。
- 推理时用 `--stand G336` 或 `--stand 336` 选择单个机位。批量运行用 `--stand-map tests/fleet30_stands.json` 传入编号映射。多样式库要求指定机位号，未知机位号会报错。所有机位均要求完整检出，首条贯通线须有双侧证据。
- Fleet30 的 30 组覆盖 16 个机位，全部采用相同的六线样式。旧的 `management.build_library` 仅汇总逐场景 GT，无法还原全场。现有回归测试用合成图像检查 11 种布局，Fleet30 的视频对照只能验证其中一种。

历史对照（严格匹配改动前）使用 Git 基线 `3a61fc8`，机位映射为 `tests/fleet30_stands.json`。按同一映射对共享盘 Fleet30 的 30 段 RGB 视频分别运行两版主测，除 `algorithm_sha256` 外逐字段一致。该次对照未重跑 PCAP 验收。

| 推理版本 | 五文件 SHA-256 |
|---|---|
| 原始库 | `d9774dc257ce15481ac5fc8cc62d8408c4aef8ec2724d247a37a9c6f253be04d` |
| 场景库 v2 | `14b75209a86a7f25be8896d0bb10b82f038bcc86ac94ffde3a60b1fda5c7fb3f` |

### 从场景重建

离线提取脚本读取链接场景的 GE05 标线、GE06 编号和原始贴图。生成器按每个网格实际使用的贴图范围计数，逐线关联 1,260 处机型标注，再按局部几何和标注去重。库中保留项目名义尺寸，与场景测得的纵向间距最大差为 7.1 mm。该差值只度量模板几何。场景版本、贴图或面索引变化后需重查对应关系。最后用 wellocean 上的 Fleet30 历史真值复核机位和布局，也可用 `--fleet` 显式指定参考目录。运行推理及浏览图册无需 GT 或 Blender。

在 wellocean 源码根目录运行以下命令，将重建结果放入本仓库的独立试验目录，与运行库逐字节核对。

```bash
mkdir -p output/trial
D=$(mktemp -d "$PWD/output/trial/vdgs-stands.XXXXXX")
../../02_Tools/blender-4.5.18-linux-x64/blender -t 4 -b --factory-startup --disable-autoexec \
  ../../05_Models/PEK_Fleet_81.blend --python-exit-code 1 -P management/extract_markings.py -- "$D"
.venv/bin/python -B -m management.build_scene_library "$D" --output "$D/stand_library.json"
cmp management/airports/ZBAA/Reg/StandLibrary/stand_library.json "$D/stand_library.json"
```

### 复现俯视图和图像检查

在同一终端使用上一步提取的 `$D`。以下命令在内存中的新目录渲染，检查停止区的黄色横线数量、相对首线的距离和编号近景的字形。运行环境需 Blender 4.5 和本仓库的 Python 依赖。没有 CUDA 时可省略 `--gpu CUDA` 使用 CPU。

```bash
V=$(mktemp -d /dev/shm/vdgs-views.XXXXXX)
.venv/bin/python -B -m management.stand_views "$D" "$V/framing.json"
../../02_Tools/blender-4.5.18-linux-x64/blender -t 6 -b --factory-startup --disable-autoexec \
  ../../05_Models/PEK_Fleet_81.blend --python-exit-code 1 -P management/render_stand_views.py \
  -- "$V/framing.json" "$V/images" --gpu CUDA --samples 16
.venv/bin/python -B -m management.check_stand_views "$D" "$V/framing.json" "$V/images" "$V/audit.json"
```

本机 [audit.csv](management/airports/ZBAA/Reg/StandLibrary/audit.csv) 记录逐机位检查结果。在机位库目录内执行 `sha256sum -c SHA256SUMS` 可复核全部文件。机位线库及图片检查不能证明传感器外参精度。北京原 GT/StandViews 仅保留作历史档案。

## 人工配置与拒绝复核

打开[机场选择页](management/airports/index.html)，进入对应机场的模板编辑或关键帧标注页。两个页面离线运行，不上传视频、图片与标注。机位号、模板缓存和导出文件都按机场区分。请保留本机场目录中的 presets.js。

### 制作模板

1. 按机位号查找已有样式或点击“新建”。S1 为双侧贯通线，T 形交点固定在 0 m。点击样图或列表选择要编辑的横线。
2. 点击“增加停止线”，填写从 T 形交点沿中心线量取的距离和单侧长度。左右方向按人站在原点、面朝机坪来定义。选择适用机型，可多选、补充新机型或留空。按距离自动编号，重复位置不能保存。
3. “保存模板 JSON”下载独立的 v2 模板，`layouts` 里有一个模板，`stands` 为空。模板名称和几何、机型共同决定 `manual_` 编号。浏览器支持本地缓存时也会记住模板，跨浏览器使用请保留 JSON。“导出样图”下载带距离、方向和机型明细的 [二维 PNG 样例](management/manual/manual-example.png)。
4. 点击“用于关键帧标注”在新标签页使用当前模板。也可以在标注页导入已保存的模板或完整库。单独保存模板不会改变任何机位的归属。

### 在视频中标记 T 形终点

1. 打开原始 `rgb.mp4` 或单张关键帧。项目视频按 10 Hz、从第 0 帧起定位，可选预设帧、拖动时间轴、逐帧前后移动或输入帧号。其他帧率建议先取单张原尺寸图片。选择能看清最终横线和中心线的画面。
2. 如需追溯自动拒绝原因，点击“载入标注、现场投影或拒绝记录”选择该场景的 `match_failed.json`。打开配套 `frame.png` 时，页面会核对新版拒绝记录中的原图文件哈希。直接打开视频或使用旧记录时，需人工确认机位和视频对应。页面保留拒绝信息，换文件后解除关联。
3. 点击“放大停止区”。依次标记 **O**（T 形交点）、**X**（沿中心线远离航站楼的方向点）、**A** 和 **B**（画面左、右横线端点）。端点不可见时选“遮挡”，该点保存为 `null`。O 和 X 必须可见。拖动点位或用方向键微调。画面右侧的点位列表可以切换当前编辑点。
4. 输入机位号，按库查找或明确选择其他模板。青色代表人工观测，黄色虚线是依据 O 和 X 计算的模板投影。A 和 B 仅用于显示所选模板的端点偏差。投影采用与 `algorithm.runtime.vision.plane` 一致的地面模型，要求原始 1280 × 720、同一相机、零畸变、水平安装和 5.98 m 标线平面相对高度。尺寸不符或投影退化时仅保存像素信息。人工点位和投影都没有经过独立真值验收。
5. “保存标注 JSON”生成 `vdgs.manual-annotation.v1`，状态为 `manual_review`。包括机位号、所选模板快照、文件 SHA-256、帧号或图片来源、原图像素坐标、遮挡状态、可选拒绝记录与预览数据。左上角像素中心为 (0, 0)。换帧清空旧点。恢复时先打开同一原文件，再载入标注，校验文件内容并重新计算投影。
6. “导出已绑定的机位库副本”只在导出文件中更新该机位的关联。原库和自动推理结果保持不变。可以用图册打开副本复核。人工标注不会自动产生通过判定或外参，导出的库也不会自动部署。自定义长度、间距和方向在用于自动检测前需要单独验证。

### 维护和验证

每个机场目录下的 `presets.js` 是运行库、相机和雷达配置的离线快照。修改 JSON 或 management/manual/ 页面源文件后，在仓库根目录执行 `.venv/bin/python -B -m management.manual_presets` 重新生成页面与快照。可加 `--airport ZHEC` 只生成花湖页面。存在 StandViews/ 时还会核对文件名与审计表，重建校验清单。`tests/test_manual.py` 检查快照一致性，安装 Node.js 时还对照 Python 地面投影。另可在已安装 Playwright 和 Chromium 的测试环境运行 `python -B -m tests.manual_browser`，使用 Fleet30 第 01、05 组 RGB 检查两页交互和文件往返。浏览器测试使用示例点击位置，不作为外参精度验证。

## 使用

在仓库根目录准备 Python 3.12 环境。锁定依赖包含推理所需的 NumPy、OpenCV 以及审核图和验收绘图所需的 Pillow。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
```

单个视频的文件名可以任意指定。批量输入的每个子目录对应一组场景，其中必须有 rgb.mp4。每次重跑应使用新的空输出目录，避免误读上次成功的旧结果。没有 Fleet30 视频时，单元测试会跳过依赖真实样片的用例。

```bash
.venv/bin/python algorithm/runtime/calibrate.py --video ../08_Exports/Fleet30/01/rgb.mp4 --stand G336 --output output/trial/one.json
.venv/bin/python algorithm/runtime/calibrate.py --fleet ../08_Exports/Fleet30 --stand-map tests/fleet30_stands.json --output output/trial/fleet
.venv/bin/python -m unittest discover -s tests -v
```

### 关键帧审核图与手动标注原帧

识别完成后，命令行保存同一帧的两张 PNG，匹配失败时也保留。手动标记请打开 **`frame.png`**，可直接拖入[标注页](management/airports/ZBAA/Reg/StandLibrary/annotate.html)。

| 用途 | 单视频 `--output output/trial/one.json` | 批量 `--output output/trial/fleet` |
|---|---|---|
| 原始解码帧，1280 × 720，无标记、无裁剪、无缩放 | `output/trial/one.frame.png` | `output/trial/fleet/<场景>/frame.png` |
| 带识别叠加和局部放大的审核图，1920 × 1320 | `output/trial/one.review.png` | `output/trial/fleet/<场景>/review.png` |

原帧直接从选中的 BGR 解码缓冲区无损编码。结果 JSON 和拒绝 JSON 的 `review.original_file` 记录原帧文件名，`review.original_png_sha256` 对应 PNG 文件字节，`review.frame_sha256` 对应解码后 BGR 像素。两张图必须写入新路径。

机位号无效、视频打不开、关键帧不完整等输入错误没有可审核的完整帧组，不生成图片。请使用空输出目录，避免把旧图配给新结果。

- 左上保留完整的 1280 × 720 视频帧，叠加中心线、停止线和放大区域。右侧列出模板距离、实测峰值相对第一条线的位置和输出值，后两者相同。机型文字和横向长度均来自模板，没有通过图像识别机型。
- 下方从左到右为同帧原始局部、原始峰值、拟合后位置。白色虚线为中心线，青色为原始峰值对应的横线，红色为额外候选，黄色为最终拟合线。点标出横线范围，细灰线只用于连接编号。检查实际涂装与测得的纵向位置，绘制的横向长度仅供参考。
- 失败时没有拟合线和位姿。未检出横线留空，缺失和额外的编号仅为复核提示，第三幅改为原帧环境。若连中心线也未找到，显示原图与失败原因，不绘制模板猜测。中文标注使用 Noto Sans CJK SC，未安装时使用英文。
- 先按原有流程对 7 帧时间中值做一次识别，再在这 7 张真实原帧中选取审核底图。优先选择标线周围黄色局部对比度高、边缘清晰、相对中值变化小的帧，三个分量权重为 45%、20%、35%。无几何证据时改用整个识别区域。并列取输入顺序中第一张。该排序不更改识别结果，不保证所有停止线在一张图上都清晰可见。
- 结果或拒绝 JSON 的 `review` 包含零起算的 `frame_index`、解码后原帧 BGR 哈希、候选分数、裁剪框、原图像素坐标及 PNG 哈希。`crop_xyxy` 的右下角不包含在裁剪框内。可在人工标注页打开同一视频，输入该帧号复核。图中的观测来自多帧，审核帧只提供比对底图。

Python 接口默认不写文件。传入 `estimate(video, stand="G336", review_path=Path("output/trial/check.png"))` 可同时生成 `output/trial/check.png` 和 `output/trial/check.frame.png`。匹配失败时可从 `exc.review` 读取审核信息。图片和 JSON 都不使用 GT 或点云。

2026-12-23 的 30 组原帧及审核图位于 `~/MQ/VDGS/ZBAA/Reg/Calibration/Keyframe_20261223_1900/index.html`。新增原帧与各自视频解码帧逐像素相同，审核图与前版逐字节相同。

前版 30 组审核图位于 `~/MQ/VDGS/ZBAA/Reg/Calibration/Keyframe_20261223_1849/index.html`。指纹 `2c258be97be8f0c6df8553a92cd4afc261fbdccf05be616734601b07bf63a85d`。逐组对照严格匹配版封存的 Fleet30 主测，26 组输出矩阵逐元素相同，05、11、21、24 仍拒绝，诊断字段一致。核对了每张底图的解码哈希和未叠线局部像素。本次未重新进行 GT 或 PCAP 验收。

### 匹配失败与输出

- 匹配成功时读取 `match.status = matched` 和 `T_stand_from_lidar`。`match.scope = stop_count_only` 只涉及停止线条数。`stand_identity_verified = false` 表示机位号仍需外部确认。条数相同的机位无法仅靠条数核对区分。
- 视觉证据不合格时，Python 抛出 `algorithm.runtime.vision.MatchFailure`（继承 `ValueError`），`exc.diagnostics` 提供原因和可用证据。单视频示例失败时写 `output/trial/one.match_failed.json`、`output/trial/one.frame.png` 和 `output/trial/one.review.png`，返回非零退出码。失败文件不含位姿矩阵。搜索早期失败时分数为 0，可能没有逐线数据。
- 批量运行只为匹配成功的场景写 `<场景>/extrinsics.json`，视觉拒绝写 `<场景>/match_failed.json`。输入错误也会报错。检查退出码及 `run.json` 中的 `total` 和 `errors`，任一失败会返回非零状态。已有结果文件或非空批量目录不可复用。不得通过更换机位或补入真值来消除失败。

在 Python 中直接转换一帧 N×3 雷达坐标点。

```python
from pathlib import Path

import numpy as np
from algorithm.runtime.calibrate import estimate

pose = estimate(Path("../08_Exports/Fleet30/01/rgb.mp4"), stand="G336")
T = np.asarray(pose["T_stand_from_lidar"])

def lidar_to_stand(points):
    return np.asarray(points) @ T[:3, :3].T + T[:3, 3]
```

## 算法

1. 按机位号固定唯一模板。抽取 0、75、150、225、300、375、450 帧，取中心区域的时间中值。只进行一次拟合尝试。`image_aggregation` 为 `median`，`alternatives` 为空。使用固定标定内参和像素中心约定。
2. 利用用户提供的相机与雷达外参、标称安装条件及地面平面，将相机画面逆透视采样到水平鸟瞰网格。网格坐标沿设备向前和向左方向展开，此时未知机位原点和航向。
3. 用黄色色度和横向亮度对比构造候选图。用 OpenCV 概率霍夫直线变换提取长线，再用 Welsch 稳健直线拟合和亚像素脊线定位估计中心线方向和侧偏。
4. 沿中心线用强度阶跃滤波定位标线起点，结合固定的两侧采样带估计第一条停止线的搜索起点。扫描时不读取模板里各横线的位置、间距、长度、左右分布和条数。只在完成观测后对比数量。自动求解要求首条检测线靠近图像中定位到的起点，中心线可见且有足够支持。现场人工分支由 O、X 定位，图像计数不会回调人工位姿。
   `stop_lines[].measured_x_m` 与 `x_m` 都是实测峰值相对首条观测的位置。`template_x_m` 仅供对照。逐线 `score` 是图像响应，`positive_fraction` 是采样中有正响应的比例。机型标签按顺序从库中附加，未通过图像识别机型。
5. 将近端移至原点并将中心线对齐 +X，得到相机在机位坐标系中的位姿。使用 `T_stand_from_lidar = T_stand_from_camera @ T_camera_from_lidar` 输出 OT128 位姿。相机安装约束与相对外参共同参与逆透视。相机位姿和雷达位姿由同一次拟合得到。

### 仅按条数匹配

1. 以标线起点为参考，从近端前 0.85 m 至远端 16 m 连续查找横线。两侧各有固定采样带。优先使用局部黄色色度差，在地面采样分辨率低时结合多尺度亮度脊线和双线性采样复核。扫描区出界时无法确认条数。
2. 合并同一纵向位置的左右臂和重复峰。合并半径按当地 0.85 像素对应的地面长度估计，限制在 0.30 至 0.85 m。单侧横线也可以独立计一条。检测太近的两条线可能被合并，遮挡和低对比度可能造成漏检，其他黄色地面标记可能造成多检。
3. 只比较 `match.observed_count` 和 `match.expected_count`。条数不符时，`missing_ids` 和 `extra_stops` 仅用于辅助显示，多余或缺失横线的身份未经验证。保留兼容字段 `match.score`，条数相同为 100，其他情况为 0。它不表示识别置信度。原始图像证据在 `match.observations` 中，`x_m` 相对于扫描起点。条数一致不能证明位置、尺寸、机位号、机型或外参准确。漏检和误检可能相互抵消。
4. 独立 GT 验收沿用各批次的精度检查。此前的几何匹配报告只对应封存版本。

复用了 [OpenCV 概率霍夫变换](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/hough.cpp)、[直线拟合](https://github.com/opencv/opencv/blob/5.1.0/modules/geometry/src/linefit.cpp)、[图像重映射](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/imgwarp.cpp)和[模板匹配](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/templmatch.cpp)。鸟瞰映射参考 [InversePerspectiveMapping](https://github.com/GerHobbelt/InversePerspectiveMapping)。本项目的适配工作包括取帧、颜色和形状筛选、贯通横线定位、坐标约定、回归与验证。

## 历史几何匹配验证记录

2026-12-23 在 MQ 上锁定 Fleet50_20261223 的 01–20 和开发集 Fleet30 的 01–30。使用 v2 作为对照。新版五文件 SHA-256 为 `52a1619d07143fe856fe60178031ef227334dd57c753c9972d7a86c44462ea89`。同一机位号主测和复测均通过位姿及六线端点检查的有 39/50 组。11 组至少一次拒绝，正确机位号下已输出的 79 次全部达标。共同输出的矩阵与 v2 逐元素相同。

- 不同条数错号仍误接受 1/250 次。Fleet50_20261223 第 17 组实际为 G335，漏检 S6 后错填 G105 能通过。相同几何错号仍接受 39/50 次。不能把匹配分数用作机位号认证。
- 两批正样本仅覆盖同一六线样式，且 16 个机位重合。其他布局只有合成图单元测试。本次只验证 RGB 与 GT，不包含 PCAP 验收。
- 在 `~/MQ/VDGS/ZBAA/Reg/Calibration/StrictMatch_20261223_1732/` 查看 `VDGS-strict-validation.pdf`、`results.csv` 和 `decisions.csv`。锁定清单、逐组预测、逐线误差及 SHA-256 清单保存在同一目录。回放脚本的封存版保留于本机 `output/trial/strict_20261223/strict_replay_frozen.py`。验证后仅将回放工具的帧缓存闭包提取为独立函数，未改动五个推理文件或重跑验证。

## 独立验证

只有离线工具使用真值和点云。现行数据入口为 `~/MQ/VDGS/ZBAA/index.md`，按批次编号分别查找 Cal、Reg、GT。日常回归测试默认读取 wellocean 的 `../08_Exports/Fleet30/` 历史样本。可显式设置 `VDGS_VIDEO_FLEET` 指定其他测试目录。此设置不参与正式推理的输入选择。以下命令针对旧版 Fleet30 验收器，仍需完整的验证工作区。

- `../08_Exports/Fleet30/<编号>/` 提供视频、PCAP、设备角度表、发射时序和场景资料。`../07_QA/Fleet30/<编号>/` 提供射线表。
- C++17 编译器默认使用 `g++`，可用 `CXX` 指定。Hesai SDK 2.0.12 默认在 `../02_Tools/hesai`，可用 `HESAI_SDK_DIR` 指定 SDK 根目录。
- 验证视频使用 `../02_Tools/vdpk/imageio_ffmpeg/binaries/` 下的 FFmpeg 及中文字体。报告和通知工具仅在显式运行时生成文件或外发。
- 旧版结果和新版源码指纹不同。请保留旧验收目录，在新的验证目录中重跑。

```bash
bash tests/build.sh  # 生成 output/bin/decode
export OPENBLAS_NUM_THREADS=1
seq -w 1 30 | xargs -n1 -P4 .venv/bin/python -m tests.run_case
.venv/bin/python -m tests.replay
```

- `stability.py` 另用 37、112、187、262、337、412、487 帧独立估计，记录两组结果的位置差与旋转角差。这是同一场景的重复性测试。
- `tests/validation/evaluate.py` 从真值中心线两端和第一条横线建立独立参考系，避免将仿真中随机型变化的目标停位线误当作固定原点。检查平移、旋转、40 m 处横向偏差及原点重投影。
- `decode.cpp` 复用工程中基于 [Hesai SDK 2.0](https://github.com/HesaiTechnology/HesaiLidar_SDK_2.0) 的解码方式。逐包检查长度、协议、时间、序号、方位、CRC 和解码距离。只针对本项目 OT128 数据格式。所有回波均解码，缓存中保留时间变化回波和 1/16 的静态抽样。正式 PCAP 存放在 `~/MQ/VDGS/ZBAA/Reg/Fleet30/`。
- `tests/validation/validate.py` 在独立射线表中筛选预期和首个实际命中物均为目标飞机的射线，以原始距离、角度、发射时序复算点位，与 Blender 对照点比较。动态区域误差比较同一点经估计变换与真值变换后的距离。另用静态返回拟合地面，检查水平安装条件。平面和真值结果不参与估计。
- `limits.json` 保存这批仿真数据的工程验收阈值。主帧和复测帧都需通过位姿核验，还需通过帧数、数据包、地面和飞机对照点等检查。新增停止线检查要求两组帧均检出 6 条，且所有拟合端点误差不超过 0.20 m。该阈值是本次工程检查的取值。结果只说明对这 30 组仿真输入的适配性，不能直接推断真实机场精度。
- `replay.py` 将 30 段视频随机改名放入独立目录，同时复制五个推理文件并提供改名后的机位号映射，按打乱的顺序重新估计并比较矩阵。
- `tests/validation/proof.py` 使用固定视角绘制验证附件。动画按 PCAP 时间戳播放，不补全遮挡。蓝色点是运动回波，可能含其他变化点。青色实线为视觉和模板联合拟合的标线，橙色虚线为同帧坐标系下的真值线。底部坐标轴分别显示相机和雷达的方向。

## 验证产物

每组位于 `output/results/<编号>/`。主文件是 `extrinsics.json`，主测原帧为 `frame.png`，审核图为 `review.png`。`validation.json` 含误差和验收结论，`repeatability.json` 含复测结果，`stop_lines.csv` 保留两组帧中每条停止线的响应、机型、峰值与拟合误差，`aircraft_controls.csv` 与 `sweeps.csv` 分别记录机身对照点与每圈统计。视频和封面保留在工作区，算法包不含视频、PCAP 或原始场景。

## 汇总与复测

`output/results/Fleet30.json` 便于程序批量读取矩阵，`output/results/Fleet30.csv` 包含姿态与误差指标，`output/results/Stops.csv` 每条停止线有主测和复测两行。`output/results/Fleet30-report.pdf` 是阅读版报告。`output/results/Fleet30-design.pdf` 详述算法、公式、局限、开源依赖与项目自研部分。可在第 6 页点击上游链接，结合 `output/results/method_trace.json` 查看场景 01、13、24、28 实际执行的函数与调用次数。

以下命令在 30 组场景已完成 `run_case.py` 和 `replay.py` 后运行。汇总程序会核对视频、版本和矩阵校验值，因此需在有全部验证视频的工作区运行。

```bash
.venv/bin/python -m tests.aggregate
.venv/bin/python -m tests.trace_methods
uv pip install --python .venv/bin/python weasyprint
.venv/bin/python -m tests.report
.venv/bin/python -m tests.design
.venv/bin/python -m tests.package
```

生成的归档位于 `output/dist/Fleet30-calibration.zip`，保留四个业务目录的相对路径。生成 PDF 需要 WeasyPrint、Pango 和 Noto Sans CJK SC 字体。以上报告依赖可另装在独立环境，不参与标定。
