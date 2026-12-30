# VDGS `Calibration` 模块设计与对外接口文档

> **集成评审稿 · PRD V1.1.5**　依据接口缺口清单与架构图修订，产品规则按《VDGS 引导屏及控制面板》V1.1.5 第 3～6 章核对。新增键、版本号与接口为设计提案。三篇采用同一组合示例，ZHEC/346、几何、编号与误差数值仅作联调，不能用作现场配置或验收凭证。

**Calibration · 外参协议 v2**　Calibration 负责求解和补救，审核人逐线复核，Load Scene 发起并提交外参切换，独立验证方提交整机报告。本文描述重构目标，现有独立脚本是方法来源。重点见 §3.3～3.5、§5.1 与 §6.3。

**接口修订 2 · 2026-12-29**　本文定义模块行为与对外报文。键名、访问权限、原子写入、查询及保留策略见 [Redis 数据库设计 V1.1](vdgs_redis.md)。以下为联调设计，尚需对端实现与验证。

本次修订明确候选的不可变版本、审核记录与生效副本的边界。求解失败、审批拒绝和整机验证失败分别记录，禁止用一次成功解算替代后两步。

* **模块名称**：`Calibration`
* **运行形态**：**按需启动的任务型进程**（建站、维护或测试触发 -> 读取配置与数据 -> 标定解算 -> 落盘本地证据 + 写入 Redis + 发送 MQ 通知 -> 优雅退出）
* **开发语言与环境**　Linux、Python 3.12、NumPy、OpenCV、Pillow。点云接入支持 Hesai SDK 2.0 C++ 绑定。离线 OT-128 文件按其回波模式选用对应解码器，SHM 输入直接消费 Load Scene 已解码的点云。
* **核心目标**　结合 Load Scene 的机位、停位线、机型和传感器配置，求解扫描单元（OT-128 和相机）相对机位 S 系的外参。将候选、观测和证据交给审核端，由授权审核人批准、Load Scene 提交切换后向 Recognize 与 Integration 提供统一空间基准。

---

## 1. 模块定位与总体架构

### 1.1 职责边界

* **负责**：
  * 建立机位 **S 系 3D 坐标系**，解算并输出 VDGS 识别组件（Lidar / Camera）到 S 系坐标原点的 $4 \times 4$ 刚体变换外参。
  * 提供自动标定（`auto`）、人工辅助标定（`manual`）与拒识补救（`recover`）。管理工具负责机位库、模板编辑、关键帧提取和标注。
  * 保存不可变求解证据，写入 `calib:candidate:{calib_version}` 并更新 `calib:latest`，发送完成或拒识事件。Load Scene 独占 `calib:active`、整包切换及验证凭证的写权限。
* **不负责**：
  * 实时流常驻采集与共享内存分发（由 `Load Scene` 负责）。
  * 飞机目标检测、鼻轮识别、航向角推理（由 `Recognize` 负责）。
  * 引导屏显控与泊位状态机（由 `Integration` 负责）。
  * 未经人工复核的现场外参自动上线（所有自动与人工解算默认 `approved: false`）。

### 1.2 逻辑架构与上下游数据流

```text
Management ── 模板、初始参数 ──→ Load Scene ── 静态配置 / 可选 SHM ──┐
离线文件 ── 视频、原图、PCAP、人工标注 ─────────────────────────────┤
                                                                  ↓
                                    Calibration  auto / manual / recover
                                         ├─ 拒识 → 证据 + calib_failed
                                         └─ 成功 → 冻结候选 + latest + calib_completed
                                                                  ↓
审核端 ── 逐线审核、确认候选版本及摘要 ──────────────→ Load Scene 接收审批意图
                                                                  ↓
                                 Load Scene 发起唯一切换事务，成功后通知下游
                                calib:active + 新整包 + PENDING + 新 scene_version
                                                                  ↓
独立验证方 ── 整机报告 ──→ Load Scene 核验登记 ──→ Recognize 复核整包后使用
```

### 1.3 任务型进程生命周期

| 阶段 | 行为描述 | 失败处理 |
| :--- | :--- | :--- |
| `1. INIT & LOAD` | 校验 CLI 与新建输出目录。按调度授权读取本域冻结输入。仅显式离线文件模式可指定本地机位库与传感器清单 | 模式、授权或输入有误时返回 2，禁止跨域回退 |
| `2. DATA_ACQUIRE` | 读取输入数据：支持离线文件（`rgb.mp4`、`frame.png`、OT-128 PCAP 目录）或从 `Load Scene` SPMC 共享内存按帧号/时长抓取同步帧快照。 | 读流/解码失败 -> 写 `run.json`（`exit_code=2`）并退出。 |
| `3. SOLVE & ALIGN` | 按冻结方案执行主测或独立补救，统一转换到新 S 系。保留主测和每次补救的记录。 | 视觉拒识写 `match_failed.json` 与审核图并返回 3。输入或地面无效返回 2。两者均不得写候选。 |
| `4. PERSIST` | 先写本地文件。发布模式下按 §5.1 冻结成功候选，更新最新候选并记录事件。两份候选均为 `approved=false` | 未确认写入返回 4，版本冲突返回 5。不得改写旧候选或回退最新版本 |
| `5. NOTIFY & EXIT` | 确认存储后派发 `evt.calib_completed`，审批无需进程驻留 | 通知失败由可靠派发端按原消息号重试。已确认的求解和存储结果保持不变，单列通知状态 |

同一调度任务只接受一个最终候选。拒识发送 `evt.calib_failed`，记录该次尝试的编号和原因。拒识证据保留在独立目录，补救成功后用 `parent_run_id` 关联。审核人确认后由 Load Scene 发起事务，详见 [Load Scene §3.5](vdgs_load_scene.md)。

---

## 2. S 系 3D 坐标系标准与兼容转换

全系统（`Load Scene`、`Calibration`、`Recognize`、`Integration`）统一采用新版 **S 系 3D 坐标系**。

### 2.1 S 系定义（右手笛卡尔坐标系）

* **原点** $O$：机位中心线与**第一条（靠航站楼/VDGS 侧）停位线**的交点（兼容十字交叉、等长 T 形、首线加长 T 形三种道面标线形态）。
* $+Y$ **轴**：沿机位中心线**远离航站楼（指向机坪/来机方向）**。
* $+X$ **轴**：位于机坪平面内，站在原点面向 $+Y$ 时的**右侧**（与第一条停位线平行）。
* $+Z$ **轴**：垂直于机坪拟合地面**向上**，严格满足右手定则 $\hat{x} \times \hat{y} = \hat{z}$。
* **单位约定**：坐标与平移单位为**米（m）**，角度单位为**度（deg）**。
* $Z = 0$ **平面基准**：以雷达实测拟合的机坪局部地面（或自动模式的标称标线平面）作为 $Z = 0$ 基准面，模板按 $Z=0$ 定义。保留真实接地点相对基准平面的高差与残差，禁止强制清零。

### 2.2 下游引导语义约定（面向 `Recognize` 与 `Integration`）

首条停位线 `origin_stop_id=S1` 确定坐标原点，任务选择的 `active_stop_line_id` 确定目标点。切换任务线不得平移 S 系。模板 `template_y_m` 与实测 `observed_y_m` 分列，后者供复测，禁止在运行中自动改写目标。

| 量 | 计算与约定 |
|---|---|
| 鼻轮接地点 `g` | Recognize 输出双胎轮轴中点沿道面法向的投影，单位 m。整机框中心与机鼻锚点不可填补缺测 |
| 引导参考点 `p` | 若机型批准使用 `NLG_CONTACT`，取 `p=g`。否则取 `p=g+Rz(heading_s_deg)·offset_body_m`，机体系三轴依次向前、向左、向上。仅适用于经验证的平面航向换算。偏移非零时须有有效航向，缺换算或需未支持的姿态补偿则拒用 |
| 纵向距离 | 在本直线机位，Integration 按同基准目标点计算 `distance_raw_m = p.y − y_stop`，线前正、到线零、越线负。`over_m=max(0,−distance_raw_m)`。过线后仍须结合停稳和门槛 T 判定 |
| 横偏与航向 | `lateral_pilot = −p.x`，飞行员左负右正。`rel_heading_deg = wrap180(heading_s_deg + 90.0)`，即对正时为零，环绕至 [−180°,180°)。箭头指修正方向 |

**几何复核样例**　若 S2 的批准目标为 [0,12.5,0]，`p=[0.11,16.02,0.01]`，航向 −89.8°，则距离 3.52 m、横偏 −0.11 m、相对航向 +0.2°。机位原点仍为 S1。

### 2.3 与旧版内部算法坐标系的转换规范

现有 `Calibration` 底层代码（`algorithm/runtime`、`pose.py`）内部使用旧机位系（`+X` 沿中心线远离航站楼、`+Y` 向左、`+Z` 向上）。为避免破坏历史回归基线，算法内核可保持原计算逻辑，仅对旧机位系结果在统一输出层（`result.py`）执行下列刚体旋转，对外一律输出新 S 系。

$$
\begin{bmatrix} x_S \\ y_S \\ z_S \\ 1 \end{bmatrix} = T_{S\_\text{from}\_\text{old}} \begin{bmatrix} x_{\text{old}} \\ y_{\text{old}} \\ z_{\text{old}} \\ 1 \end{bmatrix}, \qquad T_{S\_\text{from}\_\text{old}} = \begin{bmatrix} 0 & -1 & 0 & 0 \\ 1 & 0 & 0 & 0 \\ 0 & 0 & 1 & 0 \\ 0 & 0 & 0 & 1 \end{bmatrix}
$$

* 对外外参矩阵计算：
  * $T_{S\_\text{from}\_\text{lidar}} = T_{S\_\text{from}\_\text{old}} \cdot T_{\text{old}\_\text{from}\_\text{lidar}}$
  * $T_{S\_\text{from}\_\text{camera}} = T_{S\_\text{from}\_\text{old}} \cdot T_{\text{old}\_\text{from}\_\text{camera}}$
* 停位线纵向 `observed_x_m` / `template_x_m` 映射为 `observed_y_m` / `template_y_m`。中线交点按 `[0, y_m, 0]` 记录，端点按 `[-y_old, x_old, z_old]` 转换。按新系横坐标从小到大确定左右。传感器间相对外参保持原值。
* 每条求解路径声明原生坐标系。旧内核只在输出边界转换一次，直接按新轴构造的位姿不再旋转。反向矩阵、点云、标注与审核图使用同一变换链。

---

## 3. 标定算法设计

`algorithm/result.py` 统一封装候选。自动和人工是两类求解方式，`recover` 负责按预定规则调度补救。§3.5 的方法从 Dispatch 迁入 Calibration 的设计范围。独立验证只检查已冻结的结果。全部矩阵按行存储，使用齐次列向量左乘 $p_A = T_{A\_\text{from}\_B}p_B$。

### 3.1 自动标定（`algorithm auto`）

自动方式包括固定安装视觉标定和 §3.5 的实测地面联合标定。`rgb_fixed_mount` 适用于固定广角相机（如 Fleet30 的 $1280 \times 720$、零畸变）、已知标称安装高度（雷达离机坪 $6.0\text{ m}$，相对标线平面 $5.98\text{ m}$）及水平安装约束的场景。

1. **多帧时间中值合成**：按机位号锁定唯一模板；从视频或 SHM 快照抽取 7 帧（如 0、75、150、225、300、375、450 帧），计算中心区域时间中值图以减轻短时运动遮挡。
2. **逆透视鸟瞰映射（IPM）**：利用相机内参 $K$、相机-雷达相对外参 $T_{\text{camera}\_\text{from}\_\text{lidar}}$ 及标称地面高度，将图像重映射至水平鸟瞰网格。
3. **中心线提取**：基于黄色色度与横向亮度对比构造候选图，采用 OpenCV 概率霍夫变换提取长线，再通过 Welsch 稳健直线拟合与亚像素脊线定位求取中心线方向与侧偏。
4. **停位线扫描与条数核对**：
   * 沿中心线用强度阶跃滤波定位首线起点，从近端前 $0.85\text{ m}$ 至远端 $16\text{ m}$（可配置 `--scan-depth`）连续扫描横线，合并同一纵向位置的左右臂（合并半径 $0.30 \sim 0.85\text{ m}$）。
   * **仅核对条数（`match_scope = stop_count_only`）**：比较 `observed_count` 与模板 `expected_count`。条数不符时直接拒识（抛出 `MatchFailure`，不输出外参）。
5. **位姿解算与 S 系转换**：以首线交点为原点、中心线对齐 $+Y$，求解 $T_{S\_\text{from}\_\text{camera}}$，进而得到 $T_{S\_\text{from}\_\text{lidar}} = T_{S\_\text{from}\_\text{camera}} \cdot T_{\text{camera}\_\text{from}\_\text{lidar}}$（其中 3 个自由度由水平安装与标称高度约束确定）。

### 3.2 现场人工辅助标定（`algorithm manual`）

适用于真实机场建站，**无需已知设备安装高度或水平安装假设**，直接利用 OT-128 实测点云拟合地面，结合人工关键帧标注完成 6 自由度外参解算。

1. **OT-128 点云解码与分箱**：
   * 支持实测 OT-128 UDP 1.4（双回波 `0x39`、运行模式 0、约 600 rpm、$0.1^\circ$ 方位步进、$4\text{ mm}$ 测距单位），按 $100\text{ ms}$ 一帧分箱（最少 5 帧），去重零距离与相同距离回波，按实际转速与角度修正表补偿发射时刻。
   * 支持从离线 PCAP 目录或 `Load Scene` SHM 点云环抓取窗口帧。
2. **多时间窗地面平面拟合（`ground.py`）**：
   * 在雷达前方 $10 \sim 40\text{ m}$、左右各 $18\text{ m}$、低于传感器的区域内，采用确定性三点抽样 + $35\text{ mm}$ 垂向内点阈值 + 三轮最小二乘拟合地面法向与高度。
   * 使用最多 9 个主测时间窗与 8 个交错复查时间窗做稳定性筛查：要求主/复查高度差 $\le 0.10\text{ m}$ 且法向夹角 $\le 0.30^\circ$，超限则报错退出。
3. **人工标注射线交地解算（`pose.py`）**：
* 在未裁剪原图上标注 **O**（S1 与中线交点）和 **D**（沿中线远离航站楼的方向点）。两点投到地面后的间距至少 3 m。A、B 是首线在 S 系中的左、右端点，可标记遮挡，只作核对。
   * 用同一内参 $K$ 与畸变系数 $D_\mathrm{lens}$ 校正像素。将相机光心与 O、D 的射线变换到雷达系，求与实测地面的正向交点。拒绝射线平行、交点在相机后方、方向反向或跨度不足的输入。
   * 以 O 为原点，$\hat y=\vec{OD}/\|\vec{OD}\|$，$\hat z$ 取向上的地面法向，$\hat x=\hat y\times\hat z$。按新轴直接构造 $T_{S\_\text{from}\_\text{lidar}}$，再由相对外参求相机位姿。
4. **视觉条数复核**：沿中心线自动扫描横线并与模板条数比对；条数不符时写入 `match_failed.json` 并将人工候选位姿保存在 `review/manual_pose.json` 供排查，不发布正式外参。

### 3.3 已知边界与安全红线

* 条数一致（`stop_count_only`）不能证明绝对精度、机型或机位号无误，相同条数机位无法仅靠条数区分。
* 主测与补救的自动、人工结果均强制标记 `approved: false`，必须经人工查看审核图/独立验证报告后，完成外参审批和整机验证后方可供生产环境 `Recognize` 使用。

### 3.4 从候选解到可用外参

1. **冻结输入**　读取 [Load Scene](vdgs_load_scene.md) 的 `static:base.frame_ref, static:stop_lines, static:aircraft_map, static:calibration, static:manifest`，记录设备序列号、分辨率、裁剪/缩放、内参版本、修正文件摘要、采集模式及输入摘要。SHM v2 的扫末、帧号与时钟状态按采集协议读取。人工分支的 100 ms 是离线拟合分箱，不能用作实时位置采样时间。
2. **逐线核对**　求解阶段只比条数。审核端依据 §5.1 的逐线记录核对线号、原点、顺序、间距、端点、方向、适配机型和目标参考点。将实测中心与模板残差分列。缺中线报 E102，停位参数缺失报 E103，安装偏移、复测失败或超标报 E104。未解决的遮挡、错配或超限阻止审批。
3. **复核变换链**　对旋转检查正交性和行列式 +1，核对逆矩阵及 `T_S_from_camera × T_camera_from_lidar = T_S_from_lidar`。核验相机与现场流的分辨率、像素坐标约定和畸变参数。检查可见控制点在相机系的深度大于零且投影位于有效画幅。主测与复查相近只能说明重复性，不能替代独立控制点验证。
   346 联调采用 §5.1 中的同一组 `T_camera_from_lidar`。冻结输入、求解所用值与待批准副本逐项比对。固定组件相对外参变化时重新核验实物和原始证据，登记初值、重估值和变化原因，更新冻结输入及版本后重新求解。禁止把不相容矩阵拼接到同一整包。
4. **分离误差来源**　`geometry_quality` 存标定残差和核准限值。整机 `error_profile_id` 另绑定标定版本、设备、机型、参考点、距离段、算法和测试条件。独立验证应覆盖外参、停位线测量、接地点估计、时间对齐、偏移与航向传播，给出分轴上界及静止纵向上界。不得直接使用拟合残差、标准差、5 cm 目标或端点 0.20 m 回归指标充当整机上界。

### 3.5 求解分流与拒识补救

**选择顺序**　先按传感器、相机配置、安装条件、时间基准和采集模式锁定主测方法及允许的补救路径。先后顺序、算法版本、帧集合、参数、适用范围都写入 `run.json`。同一输入、方法和配置最多执行一次，禁止按通过率试参数、挑帧、跨机位套用外参或用模板反推观测。任何通过结果立即停止后续尝试。原始数据损坏、配置错配或地面不稳定不进入视觉补救。

| 求解方法 `solver_method` | 触发条件 | 使用观测与处理结果 |
|---|---|---|
| `rgb_fixed_mount` | 已知安装高度、水平约束和相机配置 | 按 §3.1 用固定七帧主测。视觉拒识才可进入预先允许的复核。 |
| `rgb_ot128_ground` | 有经核对的内参、畸变、相对外参、可配对的 RGB 和 OT-128 | 自动联合求解。实测地面决定高度与倾斜，图像决定中线、首线和航向。作为独立输入方案，不借用标称高度兜底。 |
| `rgb_three_groups` | 固定相机主测已拒识且无成功结果 | 三组错帧各执行一次完整拟合，全部通过后比较三对几何量。 |
| `rgb_full_bilateral` | 原拒因为扫描区超出裁剪边界，上一行复核仍拒识，有相同摘要的完整原视频 | 仅恢复原始像素。双侧横线提供唯一首线候选，沿用原拟合、原检测门槛和三组比较。 |
| `manual_od_ground` | 现场人工路径或自动拒识后新增人工证据 | 按 §3.2 使用 O、D 和实测平面。引用原拒识记录，单独保存人工输入。 |
| `manual_multiframe` | 人工位姿有效，单帧横线计数有歧义，且完整横线和人工交点可核验 | 固定多帧逐线确认。无独立图像支持、存在额外横线或发生遮挡时保留拒识。 |

**联合自动标定**　先按采集协议解码，按 §3.2 分离拟合与复查时间窗。以实测地面法向和高度建平面，在该平面上构造正交基。按原始内参去畸变并修正裁剪主点，在固定帧中值图上完成逆透视、中线精拟合、首线定位和独立数峰。中线有效支持点至少 115 个、跨度至少 15 m。复核正深度、首线定位、条数与矩阵链，任一失败即拒绝。记录 `ground.source`、`input_height_used=false` 和修正表摘要。原 `Dispatch/cal_camera.py` 的 4096×3000、10 Hz 示例固定取 0、60、120、180、240 帧，距粗定位向近端预留 4 m。此配置限定于相应采集规格。单回波仿真与双回波现场分开解码、验收，禁止共用未验证的参数。

**三组一致性**　固定广角配置用基准帧 `[0,75,150,225,300,375,450]` 分别加 `18、37、56`，得到三组互不重叠的七帧中值图，与主测也不重叠。每组均须通过完整原求解、条数、支持度和投影检查。对每一对结果，使用同一机位、坐标定义、线序和模板版本。

| 两两比较量 | 上限 |
|---|---:|
| 雷达位置的三维欧氏距离 | 0.10 m |
| 相对旋转角 | 0.10° |
| 对应各停止线实测纵向坐标差的最大绝对值（新系 Y） | 0.15 m |
| 新 S 系中线点 `[0,60,0]` 分别反变换到雷达坐标后的距离 | 0.15 m |

三组、三对全部通过，固定采用 `+18` 结果。任一失败均不选优、不平均、不补帧。帧不足或 SHM 历史窗口不全应报告缺失。三组一致性仅用于重复性筛查。若进入全幅双侧补救，使用同一组预定帧，不能把两种方法算成六组独立证据。

**全幅双侧定位**　恢复完整 1280×720 画面，保持原相机模型与像素尺度。禁止补边、插值填洞或缩小停止区。先拟合中线，再执行下列唯一候选规则。

1. 沿前向 `[20,95) m` 每 0.025 m 取样。左右各取距中线 0.40～1.40 m 的带状区域，横向间隔 0.05 m。黄色分量取 `(R+G)/2−B`，以纵向前后各 0.45 m 的均值为背景。
2. 分别取两侧色度差中位数，以较弱侧为分数。只取全局最大值，同一局部峰并列取最靠近设备的采样点。两侧黄色中位数均须大于 6、对比度均须大于 10，且主峰须大于 0.85 m 邻域外最高响应的 1.5 倍。边缘峰、像素越界或歧义均拒绝。
3. 候选只替代粗定位距离，后续峰值搜索、横线检测、完整扫描区和原门槛保持不变。拟合首线与候选差不得超过 0.85 m。每组保存两侧响应、次峰、像素坐标和拟合差。再执行上述三组一致性检查。

**人工多帧确认**　保留首次人工拒识和 O、D 解算，逐线增加独立手标交点。原 `Dispatch/cal_recovery.py` 的 307 试验方案用上述七个基准帧，按原像素行在纵向 −2～17.5 m、两侧距中线 0.20～0.60 m 的区域扫描。以相邻两行的均值为背景，分侧计算亮度差绝对值的中位数。任一侧达到 10 时纳入扫描，连续行合并成候选。每帧候选与手标逐一对应，不得有多余横线。要求两侧最大响应均至少 10、响应宽度不超过 4 像素行，候选与手标行差不超过 1.5 像素。每个手标点在原检测峰中 ±1.5 行范围内须有唯一匹配。逐线跨帧纵向极差不超过 0.10 m。使用七帧对应实测峰的中值并复查条数，保留原始所有峰及排除理由。该组参数只供原采集规格回归，推广前须单独验收。

**来源与隔离**　上述方法分别对应 `Dispatch/cal_camera.py`、`recover.py`、`roi_bilateral/anchor.py` 和 `cal_recovery.py` 的设计迁移。实现时纳入 Calibration 自有求解模块，不依赖 Dispatch 代写结果。每次尝试记录 `run_id`、`parent_run_id`、`source_mode`、`solver_method`、`policy_id`、`policy_digest`、`input_digest`、`frame_indices`、`attempt_status`、`reason` 和 `evidence_digest`。主测的 `parent_run_id=null`，补救引用上一次拒识的 `run_id`。补救与主测使用不同目录，保留拒识输入及输出摘要。所有成功路径只生成待审核候选。验证工具不得重求解、补写或替换外参。

---

## 4. 管理平面设计（离线建库与人工标注）

管理平面位于 `management/`，负责机场机位先验数据生产与人工复核，**完全支持离线浏览器运行**，不直接签发外参。

### 4.1 职责与核心工具

| 功能模块 | 入口 | 核心职责 |
| :--- | :--- | :--- |
| **机场选择页与图册** | `management/airports/index.html` | 按 ICAO 编码（如 `ZBAA`、`ZHEC`）隔离机位库，支持按机位号、机型、条数筛选并对照俯视图核对。 |
| **模板编辑页** | `editor.html` | 新建或编辑停止线几何模板（S1 固定在原点 `0 m`，支持增删停止线、设置左右单侧长度与适配机型），导出 v2 模板 JSON。 |
| **关键帧提取** | `python -B -m management.frame` | 从现场视频按零起始帧号无损提取原尺寸 `frame.png`（不裁剪、不去畸变），保证与标注文件哈希严格绑定。 |
| **关键帧标注页** | `annotate.html` | 载入原图、视频或拒识记录，定位原始帧，标记 O、D、A、B，导出 `vdgs.manual-annotation.v2`。 |
| **离线快照重建** | `python -B -m management --rebuild` | 修改机位库或页面源码后，重新生成各机场 `presets.js` 与 `SHA256SUMS` 校验清单。 |

**方向点与兼容导入**　`points_px.O` 为首线与中线的交点，`points_px.D` 为向机坪方向的中线点。A、B 以面朝机坪时 S 系左右为准，单侧遮挡用 `null` 并在 `occluded` 中列出。O、D 必填。使用原图像素中心，绑定原图摘要、分辨率、帧号和设备。仅导入 `vdgs.manual-annotation.v1` 时把旧 `points_px.X` 映射到 D，保留输入原件及导入记录。旧标注左右端点按投影复核，方向不明、X/D 同时存在或源图不匹配均拒绝。新标注不再写 X。

### 4.2 与 `Load Scene` 的配置衔接

* `management` 产出的标准机位库（`stand_library.json`）与组件初始外参（`sensors.json`、`cameras/`）作为**静态数据源**交付给 `Load Scene` 的本地数据目录。
* 联机运行仅从调度授权的机位配置和冻结证据取数。显式文件模式把本地机位库、设备和输入摘要写入证据清单，不因 Redis 暂不可用自动改用旧文件。

---

## 5. 对外接口文档

### 5.1 Redis 接口规范

生产前缀为 `vdgs:scene:{airport_code}:{stand_id}:`，示例 `vdgs:scene:ZHEC:346:`。表中 `ctx` 为机场与机位，花括号为变量占位。测试所有键均改用 `vdgs:test:replay-001:scene:ZHEC:346:`，消息使用 `vdgs.test.replay-001.346.`。回放编号来自调度授权。缺失时中止，禁止查生产发现键。旧版 Hash 只供独立离线读取。

#### 1) Redis Key 总览表

| Redis Key | 类型 | 读写方 | 说明 |
| :--- | :--- | :--- | :--- |
| `vdgs:scene:{ctx}:static:*` | String / Hash | Load Scene 写，Calibration 读 | 机位号、机位线、机型映射及初始传感器参数 |
| `vdgs:scene:{ctx}:runtime:shm_meta` | String (JSON) | Load Scene 写，Calibration 读 | 可选 SHM 抓帧布局 |
| `vdgs:scene:{ctx}:calib:candidate:{calib_version}` | String (JSON) | 仅 Calibration 写 | 成功求解的不可变版本。按机位、版本和摘要审批，拒识不分配成功记录 |
| `vdgs:scene:{ctx}:calib:latest` | String (JSON) | Calibration 写，审核端与 Load Scene 读 | 最近一次成功候选。`approved=false`，拒识不覆盖已有候选。按版本和摘要审查，禁止只按“最新”审批。 |
| `vdgs:scene:{ctx}:calib:review:{review_id}` | String (JSON) | 仅 Load Scene 写 | 逐线报告引用、摘要、结论和审核人，原报告由审核端单独归档 |
| `vdgs:scene:{ctx}:calib:active` | String (JSON) | **仅 Load Scene 写**，Recognize 读 | 人工审批后由 Load Scene 原子切换。使用前还须核验整机凭证。 |
| `vdgs:scene:{ctx}:validation:current` | String (JSON) | **仅 Load Scene 写** | 绑定当前整包的独立验证凭证。切换时与 active 一起失效旧凭证。 |
| `vdgs:scene:{ctx}:config:activation:{activation_id}` | String (JSON) | 仅 Load Scene 写 | 审核引用、批准回执及激活批次，可反查整包与候选 |
| `vdgs:scene:{ctx}:validation:report:{activation_id}:{report_id}` | String (JSON) | 仅 Load Scene 写 | 独立整机验证记录，与外参批准分开 |
| `vdgs:scene:{ctx}:events:calibration` | Stream | 仅 Calibration 生产 | `json` 字段存统一信封，由派发端补发和确认 |
| `vdgs:calibration:{ICAO}:{stand}` | Hash | 历史只读 | 旧版 `calibration.json`、`stand_line.json` 仅离线查阅。生产端禁止回退读取。 |

Calibration 对 active、整包清单、场景代和验证凭证均无写权限。候选证据按版本独立归档。审核端在独立目录保存逐线记录，Load Scene 校验其摘要并把引用写入 active。

**发布与重试**

1. 输出目录以求解 `run_id` 分开，索引将它称为 `solve_id`。按机位登记单调递增的 `calib_version`。调度已重试的同一次尝试使用原求解号、版本与消息号。输入摘要和原始证据需在发布前复算。
2. 先检查候选键、最新成功版本和事件流类型。一次提交写不可变候选、相同内容的 `calib:latest` 与 `evt.calib_completed` 事件。已有同版时比较完整冻结内容。相同返回原结果，不同返回 5。迟到旧版不得覆盖新 latest。响应丢失先按版本和事件号对账，不能仅凭最新指针判断成功。
3. 拒识仅保存失败证据及失败事件，原候选和 active 均不变。审核人按被选中的版本、输入摘要、候选摘要与逐线报告复核。审核期间若 latest 已指向其他版本，不得将原审批自动转给新版本。若请求依赖或预期批次已变化，退回重新确认。
4. `calib:active` 由 Load Scene 复制已批准候选并补审批信息。候选的 `scene_version` 固定为取数代。批准副本的 `scene_version` 记录批准时的提交代。后续任务切换按 `activation_id` 追溯原审批，不重写两个历史值。

#### 2) 核心输出 Schema（`vdgs.calibration.v2`，冻结候选、最新副本与批准副本）

下面是待审核的人工求解候选。346 联调示例的点云来自 Load Scene 已解码的 SHM 窗口，按实际扫末和帧号接收。离线双回波 PCAP 分箱参数不适用于这一示例。`scene_version=10` 表示取数时的场景代，`config_version=cfg-12` 对应拟切换的整包。审批后 Load Scene 保留候选内容，给 active 副本填入审批信息、审核引用和提交后的场景代 11。独立验证通过后，任务激活时场景代为 12，`activation_id=cfg-activation-12` 保持不变。`source_mode` 取 `auto` 或 `manual`，`solver_method` 区分 §3.5 的具体路径。

```json
{
  "schema": "vdgs.calibration.v2",
  "airport_code": "ZHEC",
  "stand_id": "346",
  "calib_version": 3,
  "source_mode": "manual",
  "solver_method": "manual_od_ground",
  "run_id": "demo-run-346-03",
  "parent_run_id": null,
  "policy_id": "manual-od-346-v2",
  "policy_digest": "demo-policy-3",
  "algorithm_sha256": "52a1619d07143fe856fe60178031ef227334dd57c753c9972d7a86c44462ea89",
  "evidence_digest": "demo-evidence-3",
  "input_digest": "demo-input-3",
  "evidence_ref": "calibration/346/demo-run-346-03/evidence.json",
  "calib_digest": "demo-extrinsics-3",
  "approved": false,
  "approved_by": null,
  "approved_at_ms": null,
  "review_ref": null,
  "frame_ref": {
    "frame_id": "S",
    "origin": "intersection_of_centerline_and_first_stop_line",
    "origin_stop_id": "S1",
    "line_id": "CL346",
    "line_version": "v2",
    "axes": {
      "x": "right_when_facing_apron",
      "y": "along_centerline_away_from_terminal",
      "z": "upward_normal_to_apron"
    },
    "handedness": "right",
    "library_sha256": "14b75209a86a7f25be8896d0bb10b82f038bcc86ac94ffde3a60b1fda5c7fb3f"
  },
  "extrinsics": {
    "T_S_from_lidar": [
      [-1.0, 0.0, 0.0, 0.02],
      [0.0, -1.0, 0.0, -12.45],
      [0.0, 0.0, 1.0, 5.98],
      [0.0, 0.0, 0.0, 1.0]
    ],
    "T_lidar_from_S": [
      [-1.0, 0.0, 0.0, 0.02],
      [0.0, -1.0, 0.0, -12.45],
      [0.0, 0.0, 1.0, -5.98],
      [0.0, 0.0, 0.0, 1.0]
    ],
    "T_S_from_camera": [
      [1, 0, 0, 0.07],
      [0, -0.28, 0.96, -12.33],
      [0, -0.96, -0.28, 5.8],
      [0, 0, 0, 1]
    ],
    "T_camera_from_lidar": [
      [-1, 0, 0, -0.05],
      [0, 0.28, -0.96, -0.1392],
      [0, -0.96, -0.28, -0.1656],
      [0, 0, 0, 1]
    ]
  },
  "camera": {
    "resolution": [1920, 1080],
    "pixel_convention": "pixel_center_0_0",
    "intrinsic_k": [[1420.5, 0, 960], [0, 1420.5, 540], [0, 0, 1]],
    "distortion_d": [-0.12, 0.04, 0.0001, -0.0002, 0.0],
    "distortion_model": "plumb_bob",
    "optical_axes": "x_right_y_down_z_forward"
  },
  "ground": {
    "source": "lidar_ransac_plane",
    "lidar_height_m": 5.98,
    "normal_in_lidar": [0, 0, 1],
    "primary_vs_check_height_diff_m": 0.014,
    "primary_vs_check_angle_diff_deg": 0.08
  },
  "stand_line": {
    "layout_id": "L_2_STOPS",
    "match_scope": "stop_count_only",
    "observed_count": 2,
    "expected_count": 2,
    "review_scope": "per_line",
    "stops": [
      {
        "stop_line_id": "S1",
        "template_y_m": 0,
        "observed_y_m": 0,
        "observed_center_s_m": [0, 0, 0],
        "residual_y_m": 0,
        "adapted_aircrafts": ["B777-300ER"],
        "center_source": "visual_peak",
        "template_bar_s_m": [[-3, 0, 0], [3, 0, 0]],
        "observed_bar_s_m": [null, null],
        "endpoint_source": ["unmeasured", "unmeasured"]
      },
      {
        "stop_line_id": "S2",
        "template_y_m": 12.5,
        "observed_y_m": 12.51,
        "observed_center_s_m": [0, 12.51, 0],
        "residual_y_m": 0.01,
        "adapted_aircrafts": ["A320neo"],
        "center_source": "visual_peak",
        "template_bar_s_m": [[-3, 12.5, 0], [3, 12.5, 0]],
        "observed_bar_s_m": [null, null],
        "endpoint_source": ["unmeasured", "unmeasured"]
      }
    ]
  },
  "geometry_quality": {
    "control_report_id": "demo-geo3",
    "max_abs_xy_m": [0.012, 0.018],
    "allowed_abs_xy_m": [0.02, 0.03],
    "reference_check": "PASS"
  },
  "created_at_ms": 1798438000000,
  "config_version": "cfg-12",
  "models_version": "models-25-v1",
  "taxonomy": "pl-1.0",
  "bundle_id": "avf-002",
  "scene_version": 10
}
```

**346 联调示意图 · 从 S 系重投影到原始图像**

```text
原图像素坐标，u 向右，v 向下，示意不按比例
v ≈ 463       ───────────── S2 ─────────────   模板第二线
                            │
v ≈ 572                     D                  中线方向点
                            │
v ≈ 763       A ─────────── O ─────────── B    S1，O 为原点
```

下表按同一组矩阵、内参和畸变系数计算，展示模板在 1920×1080 原始像素平面的位置，不作为现场测量。相机中心为 `[0.07,−12.33,5.80] m`，光轴在 S 系为 `[0,0.96,−0.28]`，朝机坪并向下。以图像左上角像素中心为 `(0,0)`，相机局部轴依次为右、下、前。先用 `inverse(T_S_from_camera)` 将 S 系点变到相机系，检查正深度，再施加透视除法、畸变与内参。联调时用下表做正向投影和反向射线交地测试，图中 D 是标注方向点，与 S2 的任务目标独立。

| 点 | S 系坐标 / m | 原图 (u, v) / px | 相机深度 / m |
|---|---|---|---:|
| A · S1 左端 | [−3, 0, 0] | (638.87, 761.29) | 13.4608 |
| O · S1 原点 | [0, 0, 0] | (952.63, 762.61) | 13.4608 |
| B · S1 右端 | [3, 0, 0] | (1266.55, 761.37) | 13.4608 |
| D · 中线方向点 | [0, 6, 0] | (954.83, 572.19) | 19.2208 |
| S2 · 模板交点 | [0, 12.5, 0] | (956.10, 462.79) | 25.4608 |

本例 `S2.observed_y_m=12.51` 是模拟视觉观测，图中模板位置仍取 `12.50`。原点 O 即使由人工指定，也要保留首个视觉峰相对 O 的实际偏移，不强制归零。

**与识别模块的投影回归**　沿用 [AVFusion §5.4](vdgs_avfusion_recognize.md) 的鼻轮框，按长、宽、高各取正负半尺寸，绕 +Z 旋转 −89.8° 后平移到 S 系中心。按上式投影 8 个角点，再取图像坐标的最小值与最大值。原图无裁剪、缩放。下列数值是几何回归样例，精度不代表现场误差。

| 时刻 | xyxy 外包框 / px | 接地点 / px |
|---|---|---|
| 扫末静态复算 | [926.92, 563.74, 1000.29, 645.76] | [963.37, 634.48] |
| 曝光早 5 ms，平移补偿后 | [926.93, 563.59, 1000.27, 645.57] | [963.37, 634.29] |

第二行假设短时间内角速度和垂直速度为零，按 [0.003, −1.251, 0] m/s 从扫末回推 0.005 s。平移量为 [−0.000015, 0.006255, 0] m。两种投影分别留档，不能修改原始检测证据。

#### 3) 逐线审核记录与缺失证据

**两份独立记录**　求解器把模板、实测中心和确实测得的端点写到 `stand_line.stops[]`，冻结后不可修改。`template_bar_s_m` 和 `observed_bar_s_m` 以 S 系左右顺序保存。没有端点测量就写 `null`，不得用模板端点、模板线长或绘图坐标填补。中心来自视觉峰，不能据此反推实测线长。条数相符只允许进入复核。

审核端生成 `line_review.json`，与候选分开归档，允许追加独立测量。以 `calib_digest` 绑定候选，每条 `stop_line_id` 必须唯一并与冻结的停位线集合完全一致。每个审核版本不可覆盖。`origin_check` 检查该线与固定 S1 原点的一致性。`order_check` 核对线号及按 +Y 排列的顺序。下面的数值和人员均为联调示例。

```json
{
  "schema": "vdgs.line-review.v1",
  "airport_code": "ZHEC",
  "stand_id": "346",
  "calib_version": 3,
  "calib_digest": "demo-extrinsics-3",
  "input_digest": "demo-input-3",
  "line_version": "v2",
  "review_id": "demo-review-3",
  "limits_id": "demo-limits-346",
  "limits": {
    "max_abs_center_y_m": 0.03,
    "max_abs_endpoint_xy_m": [0.02, 0.03],
    "max_abs_spacing_m": 0.03,
    "max_abs_direction_deg": 0.3
  },
  "decision": "PASS",
  "stops": [
    {
      "stop_line_id": "S1",
      "status": "PASS",
      "reason_codes": [],
      "template_y_m": 0,
      "observed_y_m": 0,
      "residual_y_m": 0,
      "template_bar_s_m": [[-3, 0, 0], [3, 0, 0]],
      "endpoints": [
        {
          "side": "left",
          "visibility": "visible",
          "source": "independent_survey",
          "observed_s_m": [-3, 0, 0],
          "residual_xy_m": [0, 0],
          "evidence_ref": "survey-346#S1-left"
        },
        {
          "side": "right",
          "visibility": "visible",
          "source": "independent_survey",
          "observed_s_m": [3, 0, 0],
          "residual_xy_m": [0, 0],
          "evidence_ref": "survey-346#S1-right"
        }
      ],
      "origin_check": "PASS",
      "order_check": "PASS",
      "direction_error_deg": 0.0,
      "spacing_residual_m": null,
      "adapted_aircrafts": ["B777-300ER"],
      "reference_id": "NLG_CONTACT",
      "target_s_m": [0, 0, 0],
      "aircraft_map_check": "PASS",
      "reference_check": "PASS",
      "control_report_id": "demo-geo3",
      "reviewer": "demo-reviewer",
      "reviewed_at_ms": 1798438400000,
      "evidence_ref": "review-346#S1"
    },
    {
      "stop_line_id": "S2",
      "status": "PASS",
      "reason_codes": [],
      "template_y_m": 12.5,
      "observed_y_m": 12.51,
      "residual_y_m": 0.01,
      "template_bar_s_m": [[-3, 12.5, 0], [3, 12.5, 0]],
      "endpoints": [
        {
          "side": "left",
          "visibility": "visible",
          "source": "independent_survey",
          "observed_s_m": [-3, 12.51, 0],
          "residual_xy_m": [0, 0.01],
          "evidence_ref": "survey-346#S2-left"
        },
        {
          "side": "right",
          "visibility": "visible",
          "source": "independent_survey",
          "observed_s_m": [3, 12.51, 0],
          "residual_xy_m": [0, 0.01],
          "evidence_ref": "survey-346#S2-right"
        }
      ],
      "origin_check": "PASS",
      "order_check": "PASS",
      "direction_error_deg": 0.0,
      "spacing_residual_m": 0.01,
      "adapted_aircrafts": ["A320neo"],
      "reference_id": "NLG_CONTACT",
      "target_s_m": [0, 12.5, 0],
      "aircraft_map_check": "PASS",
      "reference_check": "PASS",
      "control_report_id": "demo-geo3",
      "reviewer": "demo-reviewer",
      "reviewed_at_ms": 1798438400000,
      "evidence_ref": "review-346#S2"
    }
  ]
}
```

| 核对项 | 记录与判定 |
|---|---|
| 几何 | `residual_y_m = observed_y_m − template_y_m`。端点残差为实测减模板的有符号 [X,Y]。间距残差为相邻两线实际间距减模板间距，S1 无前线，写 `null`。方向差按左端至右端与模板方向的有符号夹角归一到 [−180°,180°)。按现场批准的分项限值核验，示例数值不得用作默认值。 |
| 证据 | 每个端点独立记录 `visibility=visible / occluded / out_of_view / unknown`、来源、实测值、残差和证据引用。来源取 `image_measurement / human_annotation / independent_survey / unmeasured`。遮挡与测量来源分列，独立测量可核对被遮挡端点，必须保留原遮挡状态。缺测写 `null`，不得写零。 |
| 业务 | 按冻结的机位库和映射核对原点、顺序、方向、机型与批准的目标参考点。目标坐标来自 Load Scene。模板长度不进入视觉匹配，逐线复核独立于求解。 |
| 结论 | 缺证据或缺核准限值为 `PENDING`，错配、超限或冲突为 `FAIL`，逐项核准才为 `PASS`。每条记录审核人、时间、原因码与证据引用。整份报告仅在所有线通过且独立控制点合格时为 `PASS`。审核端记录的结论须由 Load Scene 在切换时依照冻结数据复核。 |

例如左端被遮挡且无独立测量时，该端写 `{"side":"left","visibility":"occluded","source":"unmeasured","observed_s_m":null,"residual_xy_m":null,"evidence_ref":"frame-346#S2-left"}`。方向无法测量时写 `null`，该线保持 `PENDING`，记录 `ENDPOINT_UNOBSERVED`，不得切换。若有其他已知超限，`FAIL` 优先。

`review_digest` 是完整审核记录按 Load Scene §3.5 计算的规范化摘要，外置于报告。Load Scene 将 `review_ref` 写进已批准副本，包含 `review_id` 和 `review_digest`，并把审核摘要和生效批次 `activation_id` 绑定到 `config:active` 与审批回执。按 Load Scene §3.5.1，整包 `config_hash` 仍使用固定字段集合，审核记录另行核对。候选的 `review_ref=null`，审批不反向改变 `calib_digest`。新增测量只能补充审核证据。任何修正外参或原始视觉测量的操作都需重新求解并生成新候选。

#### 4) 外参审批与整机验证的状态转换

`calib_digest` 按 [Load Scene §3.5](vdgs_load_scene.md) 的规范化规则计算，对象包含 `schema, airport_code, stand_id, calib_version, source_mode, solver_method, policy_id, policy_digest, input_digest, evidence_digest, algorithm_sha256, frame_ref, extrinsics, camera, ground, stand_line, geometry_quality`。`input_digest` 仅包含求解依赖。`evidence_digest` 覆盖原始采集、标注与求解尝试的证据清单，排除结果文件自身、逐线报告及审批字段，防止循环引用。`demo-*` 仅是摘要占位符。

`evidence_ref` 是不可变证据清单的相对标识。读取时复算 `evidence_digest`，引用路径不参与外参摘要。审批审核的是冻结候选本身，报告摘要与授权回执单独存储。

| 步骤 | 持久化与并发控制 | 对生产的影响 |
|---|---|---|
| 解算完成 | 冻结证据与 `calib:candidate:{calib_version}`，更新 `calib:latest`，`approved=false` | 不改现有外参。若发现现场安装已失效须独立报告 E104 |
| 审批切换 | 审核端提交人工确认意图。**Load Scene 独立发起并提交唯一切换事务**，取得 Integration 的一次性切换许可并核验候选与逐线报告，写 active、更新整包、失效旧凭证并递增场景代。提交后由 Load Scene 发布 `evt.config_changed` 与 `evt.calib_approved`，两条消息指向同一场景代。 | 进入 `PENDING`。旧轨迹、旧测量及旧验证记录均不可复用 |
| 整机验证 | 独立验证方提交报告。Load Scene 复核版本与实物摘要后写 `validation:current`，发布 `evt.config_validated` | 状态可为 PENDING / VERIFIED / FAILED / EXPIRED。仅 VERIFIED 可继续检查启动条件 |
| 修改及回滚 | 机位线、设备、内外参变化重新核查解算依赖。仅业务阈值变化可复用未变的外参，但须重验受影响项 | 任一依赖失配先阻断。回滚也按当前整包重验，禁止复制旧 approved 位绕过验证 |

下例为完成审批后独立保存的整机凭证片段。前例是待审核外参，二者处在不同阶段。

```json
{
  "airport_code":"ZHEC", "stand_id":"346", "activation_id":"cfg-activation-12",
  "validation_status":"VERIFIED", "config_version":"cfg-12",
  "models_version":"models-25-v1", "calib_version":3,
  "calib_digest":"demo-extrinsics-3", "verified_config_hash":"demo-h12",
  "error_profile_id":"demo-ep3", "report_id":"demo-validation-12",
  "verified_by":"reviewer-02", "verified_at_ms":1798521600000,
  "valid_until_ms":1798608000000
}
```

生产放行须同时满足 `calib:active.approved=true`、`validation:current.validation_status=VERIFIED`、`verified_config_hash=config_hash`、活动指针、整机凭证与当前任务的 `activation_id` 相同、审批回执与审核摘要相符，且当前机位、版本、文件摘要和有效期逐项匹配。读取前后复核 `scene_version`，只接受同一代。缺记录、过期或不匹配按 E112 阻断，外参本身异常另报 E104。测试前缀与生产隔离。 配置切换或服务重启后重读权威键，MQ 到达顺序不决定生效顺序。

**旧版导入**　`vdgs.calibration.v1` 中的外参可作为复核候选。缺少输入摘要、逐线复核和整机凭证时，即使旧记录已批准也不得直接迁入生产。旧键与新键内容冲突时阻止自动使用并留存差异。

### 5.2 共享内存（SHM）接入规范（可选输入源）

当 `Calibration` 以 `--input-source shm` 启动时，作为**只读消费者**挂载 `Load Scene` 分配的 POSIX 共享内存（通过 Redis `runtime:shm_meta` 获取 SHM 名称与布局）：

* 严格遵循 Load Scene 的 SPMC Seqlock 协议，读取前后序列号相同且为偶数。核对有效位、帧号、扫末、时钟、设备、配置和场景代。抓取期间换代或丢失指定帧就终止该次求解。
* 取数前后核对 `runtime:shm_meta`、`scene:epoch:{scene_version}` 和输入清单，按 `writer_id + scene_version + lidar_scan_id` 去重，在证据中保存原始扫首、扫末、曝光纳秒、视频号和同步索引号。离线文件以文件摘要和原始帧偏移定位，不虚构采集实例。
* 视觉主测按冻结方案取帧。固定广角主测取七帧，三组补救需有完整错帧集合。联合方案再取相应的实测地面时间窗，遵循各自的采集规格。
* 人工模式抓取待标注的原始帧及同步点云窗口，保存原帧摘要和采集索引。解码后的 24 B 点记录直接用于地面拟合，禁止套用不同工作模式的离线解码参数。
* 抓帧完成后立即 `close()` 解除映射，不阻塞 `Load Scene` 写端。

### 5.3 MQ 控制与通知规范

使用 Load Scene 的统一消息信封（`msg_id, msg_type, airport_code, stand_id, timestamp_ms, payload`）。Calibration 只发求解类通知与诊断。人工确认送至 Load Scene，后者负责切换和发送审批生效事件。离线运行可用 `--no-mq` 关闭求解通知，不改变任何生产状态。

测试信封顶层 `run_id` 等于调度端 `replay_id`。求解事件 `payload.run_id` 及 v2 候选 `run_id` 仅指求解尝试。按 [Load Scene §5.6](vdgs_load_scene.md) 使用独立 SHM、消息域、凭据与虚拟时钟。

#### 1) Topic / Routing Key 清单

| 方向 | Topic / Routing Key | 生产方 -> 消费方 | 语义说明 |
| :---: | :--- | :--- | :--- |
| **出站** | `vdgs.{stand_id}.evt.calib_completed` | `Calibration` -> 运维/审核平台 | 已冻结版本并更新 `calib:latest`（`approved=false`），提示人工复核 |
| Load Scene 入站 | `vdgs.{stand_id}.cmd.calib_approve` | 授权审核端 → Load Scene | 提交人工确认意图与候选、逐线报告引用。仅 Load Scene 可发起切换。 |
| Load Scene 出站 | `vdgs.{stand_id}.evt.calib_approved` | Load Scene → Recognize / Integration / 审核端 | 提交后通知撤销旧缓存，重新读取权威状态，等待新版整机验证。 |
| **出站** | `vdgs.{stand_id}.evt.calib_failed` | `Calibration` -> 运维/告警 | 标定拒识（`match_failed`）或地面拟合超差告警 |
| **出站** | `vdgs.{stand_id}.evt.diagnostic` | Calibration → Integration | 诊断、解除及原始原因，与审批回执分列 |

#### 2) 跨模块事件示例

**求解成功事件**　审核端按 `evt.calib_completed` 中的版本和摘要打开已冻结候选。

```json
{
  "run_id":"demo-run-346-03","parent_run_id":null,"calib_version":3,
  "candidate_key":"vdgs:scene:ZHEC:346:calib:candidate:3","approved":false,
  "input_digest":"demo-input-3","calib_digest":"demo-extrinsics-3",
  "evidence_digest":"demo-evidence-3","scene_version":10
}
```

**人工审批请求**　授权审核端向 Load Scene 提交 `cmd.calib_approve`。下面为 ZHEC/346 的 payload，判定依据来自独立归档的逐线审核报告。身份以已认证的调用方为准。`expected_*` 描述切换前状态，`config_version` 指向待生效的冻结整包。

```json
{
  "source":"review-console","request_id":"demo-approve-3",
  "expected_stream":"ipc-boot7","expected_rev":39,
  "expected_activation_id":"cfg-activation-11","expected_scene_version":10,
  "config_version":"cfg-12","config_hash":"demo-h12",
  "calib_version":3,"calib_digest":"demo-extrinsics-3","input_digest":"demo-input-3",
  "review_ref":{"review_id":"demo-review-3","review_digest":"demo-review-digest-3"},
  "decision":"PASS","approved_by":"ops_engineer_01","approved_at_ms":1798438500000,
  "expires_ms":1798438560000
}
```

Load Scene 按 `source + request_id` 返回同一结果。同号异参、超时、依赖变化、无授权或非全线 PASS 一律不切换。首次装机允许 `expected_activation_id=null`，同时要求确无旧指针。批准回执 `approval_receipt_id=approval-12` 绑定请求、审核人、报告摘要、候选摘要与新批次。拒绝时保留原因，禁止复用旧许可。

* **Load Scene 提交后发送 `evt.calib_approved`**。审批请求与并发控制见 [Load Scene §3.5](vdgs_load_scene.md)。以下只展示 payload。
```json
{
  "calib_version": 3,
  "approved": true,
  "approved_by": "ops_engineer_01",
  "redis_active_key": "vdgs:scene:ZHEC:346:calib:active",
  "algorithm_sha256": "52a1619d07143fe856fe60178031ef227334dd57c753c9972d7a86c44462ea89",
  "reload_required": true,
  "approved_at_ms":1798438500000, "approval_receipt_id":"approval-12",
  "review_id":"demo-review-3",
  "config_version": "cfg-12", "models_version": "models-25-v1",
  "scene_version": 11, "activation_id": "cfg-activation-12", "config_hash": "demo-h12",
  "request_id": "demo-approve-3", "review_digest": "demo-review-digest-3",
  "validation_status": "PENDING", "verified_config_hash": null,
  "calib_digest": "demo-extrinsics-3"
}
```

* **`evt.calib_failed`** 的独立拒识示例
```json
{
  "source_mode": "manual",
  "exit_code": 3,
  "run_id": "demo-refused-346-02",
  "solver_method": "manual_od_ground",
  "reason": "STOP_COUNT_MISMATCH",
  "observed_count": 1,
  "expected_count": 2,
  "review_dir": "output/results/demo-refused-346-02/review"
}
```

每条 `evt.diagnostic` 使用统一 MQ 信封。`payload` 必含 `event_id, module, component_id, code, raw_diag, recoverable, active, occurred_at_ms, cleared_at_ms, scene_version, config_version, calib_version`。未关联的版本与解除时间允许 null。`recoverable` 为 true / false / null（未知），保留原始诊断、判定来源、事件代与任务关联。解除事件引用原事件号，不自动恢复引导。编码见 [Load Scene 第 5.5 节](vdgs_load_scene.md)。 生产环境即使 MQ 失败也不得恢复旧凭证。记录待补发事件，重试按原事件号去重。

### 5.4 本地输出产物与进程退出码

每次运行须指定新的 `--output` 目录。以下返回码仅描述 Calibration 任务。Load Scene 的审批提交状态独立记录，不能根据解算退出码判断是否已生效。

| 退出码 | 状态 (`run.json`) | 产出文件与说明 |
| :---: | :--- | :--- |
| `0` | `estimated` / `manual_review` | 保存候选 `calibration.json`、`extrinsics.json`、`run.json` 及 `review/`。实测地面路径另存 `ground.json` 和点云证据。补救目录保存分组结果和两两比较。审核端另存 `line_review.json`。 |
| `2` | `error` | 输入文件缺失、时钟不同步、地面拟合超差或几何条件不满足。 |
| `3` | `match_failed` | 条数不符、扫描不可用、候选歧义或组间超差。写拒识原因与审核证据，分组候选仅供排查，不产生该次正式结果，不发布。 |
| `4` | `redis_error` | Redis 连接异常或写入未确认。 |
| `5` | `version_conflict` | Redis 版本号或有效期冲突，拒绝自动覆盖不同结果。 |

---

## 6. 测试与独立验证设计

验证与测试逻辑完全独立于标定解算代码，**验证不回写标定解算值，单独提交验证报告**，真值（GT）仅用于离线验证，生产推理不得读取验收真值。

### 6.1 四层测试体系

1. **单元测试与回归检查（`tests/`）**：
   * 覆盖 11 种北京机位布局与花湖多模板的合成图识别回归、新旧 S 系 $R_z(+90^\circ)$ 变换互逆校验、Redis/MQ 接口序列化校验。
   * 执行 `tests/test_manual.py` 校验 `presets.js` 快照一致性与浏览器地面投影一致性；可选运行 `tests.manual_browser`（Playwright）验证编辑页与标注页交互往返。
2. **重复性与打乱回放测试（`stability.py` & `replay.py`）**：
   * `stability.py` 另取错位 7 帧（37、112、187、262、337、412、487）独立求解，检查同一场景主测与复测的平移差与旋转角差。
   * `replay.py` 将测试视频随机改名打乱顺序重跑，验证输出外参矩阵逐元素一致，排除隐藏状态泄漏。
3. **仿真真值与点云独立验收（`tests/validation/`）**：
   * 基于 `limits.json` 工程验收阈值，核验平移误差、旋转误差、$40\text{ m}$ 处横向偏差、原点重投影误差及所有拟合停止线端点误差（$\le 0.20\text{ m}$）。
   * 利用 OT-128 解码点云与独立射线表（`validate.py`），对比动态机身点经估计外参与真值外参变换后的空间误差，并拟合静态地面复核水平安装假设。
4. **现场无真值人工复核（`python -B -m tests.validation --run <dir>`）**：
   * 生成 `index.html` 复核报告，对比原图、去畸变图、实测交点与库内模板投影，输出 `projection.json` 供标注页回载排查。
   * 支持生成带同步点云叠加的 3D 回放视频（`proof.py`），直观检查飞机运动回波与标定标线的贴合度。

### 6.2 与 `Load Scene` Test Mode 的端到端联调流程

1. 启动 `Load Scene`（`mode=test`），加载目标机位静态配置至 Redis，并按原帧率回放离线视频与 OT-128 点云至 SHM。
2. Calibration 从指定窗口抓帧。冻结候选到测试机位下的 `calib:candidate:3`，更新 `calib:latest` 并发布 `evt.calib_completed`。窗口求解进程完成取数即解除映射，不登记为全程回放消费者。
3. 审核端复核逐线报告与独立证据，在隔离域提交审批。Load Scene 取得模拟许可后切换测试包、批准副本和验证状态，同一代只变更一次。
4. Recognize 在测试域先发布能力，再等待本域模拟整机验证。正式评测从独立回放起点读取已冻结的测试快照，按新回放号重新绑定资源。禁止继承生产批准或向生产回写。

### 6.3 跨模块验收与拒绝路径

| 用例 | 核验结果 |
|---|---|
| S1 与 S2 切换、同条数错间距 | 切换只改变目标点。条数相同可形成候选，错误间距超限时逐线审核失败，禁止替换 active。 |
| 补救成功、失败和证据隔离 | 主测拒识不可覆盖，三组均通过但任一对超差也拒识。双侧多峰、帧不足、人工证据不全或地面不稳都不得补线。独立验证前后候选摘要相同。 |
| 新旧标注与复核记录 | 旧 X 只映射到 D 一次。交换方向、摘要错配、端点缺证、审核缺线、重复线号和伪造零残差均不得批准。 |
| 示例重投影 | 核对 S1、S2 及左右端点的正深度和图内投影。仅对示例数值回归要求与表列像素偏差不超过 0.01 px。 |
| 矩阵链、轴向和单位 | 传感器原点与基向量经两条路径结果一致。正对进位 −90° 映射 0°，正 X 映射飞行员左偏 |
| 外参已批准但整机哈希不同、旧报告迟到、验证过期 | 维持 E112，禁止生产启用。新报告必须与实际整包匹配 |
| 缺少整机静止误差上界、分轴限值或偏移换算 | 禁止以几何回归阈值补值。报告 E103，运行中必要位置依据失效触发 G215 |
| 运行中提交候选、审批竞争、MQ 丢失 | 生产任务不热换。并发旧版本报冲突，重启后以权威记录恢复 |
| 版本 3 审核中出现版本 4，随后重试 3 | 最新指针保持 4。审批请求不得改指 4，按原请求、版本和摘要对账 |
| 审核人已批准，整包切换后任务代从 11 变为 12 | 候选仍是 10，批准副本仍是 11。按批次及整机凭证核对许可 |
| 346 鼻轮框按扫末或提前 5 ms 的曝光重投影 | 分别匹配 §5.1 两行数值，接地点位于对应框内。实测框保留原值 |

### 6.4 Trial29 隔离联调的实现范围（2026-12-29）

本节补充 §3.5 和 §5.4。联调前的文档快照保留在 Trial29/design。独立复核的固定配置、适用条件和实跑记录见 [Trial29/cal.md](../Trial29/cal.md)。实现位于 [Calibration/src/algorithm](../Calibration/src/algorithm/README.md)，运行环境为 wellocean 开发区。

* 仅接收 ZHEC_TEST10_20261228 的 4096×3000 原始畸变图与 10 Hz 单回波 OT128。无需安装高度，不使用飞行计划、机型、目标线或真值。主测以九圈拟合和另八圈复查地面，固定五帧求视觉位姿。机位模板只核对停止线条数，模板长度不参与判定。
* cal.sh 首次运行联合主测，视觉拒识后允许一次双黑边逐臂复核。仍拒识时可调用 cal_edges.sh 用独立原图梯度复核。两者分别使用三组互斥帧，组内全区计数后验条数，组间沿用 §3.5 四项一致性上限，固定输出第一组。三次视觉拒识后，0007 和 0009 的 cal_marks.sh 以独立标记的 O/D 和逐线交点复核。标记由助手目视原图选取，保留来源，不能当作人工批准。各方法的样本均不用于标称外参或控制点真值。
* 每例 D 下的 calibration_run/ 保留每次求解及早期拒识。以 D/calibration.json 的 evidence_ref 指向的最终候选目录为准。原图、回绘和点云证据保留在对应 review/，原始地面和点云共用主测归档。候选和最新副本经隔离 Redis 同一事务写入且回读确认后，才交付 D/calibration.json。退出码遵循 §5.4。试验内部状态使用 solved、match_failed 和 input_failed。异常发生在求解之前时可只有退出码和标准错误。
* 预览身份由各 replay_id 隔离。scene_version 和 calib_version 均从 1 开始，approved=false、preview_only=true、reference_check=NOT_VERIFIED。候选、审核、生效、整机凭证分离。旧版发布入口不负责 v2 审批。此次覆盖离线候选、证据与隔离接口，未实施生产切换。
* 只读验证命令为在 Calibration/src 执行 .venv/bin/python -B -m tests.validation.trial29 D。0001 和 0003 的 S1 附近画面中线相对投影仍有约 +12.9、+14.1 像素横差，按各自候选地面反投影约 +6.0、+6.5 厘米。0007 和 0009 依赖目视标记。多帧一致性不能证明绝对精度。
