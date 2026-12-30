# VDGS `AVFusion (Recognize)` 模块设计与对外接口文档

> **集成评审稿 · PRD V1.1.5**　依据接口缺口清单与架构图修订，产品规则按《VDGS 引导屏及控制面板》V1.1.5 第 3～6 章核对。新增键、版本号与接口为设计提案。三篇采用同一组合示例，ZHEC/346、几何、编号与误差数值仅作联调，不能用作现场配置或验收凭证。

**AVFusion V1.5 · 结果协议 3.0**　保留整机、鼻轮、航向、机型四类结果。新增可独立失效的位置、运动和安全观测，供 Integration 按任务裁决。重点见 §3.1、§4.3～4.6、§5.4～5.6、§6.4。

**接口修订 2 · 2026-12-29**　本文定义模块行为与对外报文。键名、访问权限、原子写入、查询及保留策略见 [Redis 数据库设计 V1.1](vdgs_redis.md)。以下为联调设计，尚需对端实现与验证。

本次修订在 3.0 提案中补齐采集与识别实例、激活批次、原始时刻和证据来源。联调双方应同时更新字段校验。缺少这些字段的旧样例仅供离线复核。

* **模块名称**：`AVFusion`（系统架构对应 `Recognize` 模块）
* **运行形态**：
  * **推理模式（常驻服务）**：以 **20 Hz（50 ms/周期）** 固定节拍运行，统一通过 `Load Scene` SPMC 共享内存读取视频与 OT-128 点云，向 `Integration` 输出新 S 系下的识别结果。
  * **训练与评测模式（离线任务）**：在 wellocean 上按四项独立任务训练与导出 `ModelResult`；系统级评测统一经由 `Load Scene` Test Mode 回放至 SHM，复用在线数据格式和推理逻辑，隔离测试输出。
* **开发语言与环境**：Linux + Python 3.12（非 ROS；拟评估 TensorRT FP16 / ONNX Runtime 加速，须验证精度和时延）
* **核心目标**：每 50 ms 在统一 **S 系 3D 坐标系**下回答四个核心问题——**飞机在 S 系的哪里、鼻轮在哪里（$\le 5\text{ cm}$ 精度目标）、航向角怎样、以及飞机是不是目标飞机（含基于激光轮廓的提前排除判断）**。

---

## 评审修订说明 · 2026-12-29

**版本边界**　本文描述 AVFusion V1.5 的目标行为，保留结果协议 3.0 提案。现有 V1.3 工程采用 5 Hz、旧 S 系及结果协议 1.2。§5.4 为构造的联调样例。当前模型名、历史回放或 Redis 写入测试都不能证明新版通过验收。

| 审查项 | 本次明确的约束 | 章节 |
|---|---|---|
| 实时性 | 按真实依赖计算串并行耗时，检查最终消费时间 | §3.1、§6.3 |
| 数据频率 | 分开统计发布、独立扫描与有效位置，按扫末配对 | §3.1、§5.2 |
| 机型覆盖 | 区分厂家库、视觉权重、已验证能力及机位许可 | §4.2、§5.1 |
| 轮廓排除 | 必须保留可复算的排除证据 | §4.3 |
| 定位精度 | 单周期双轴 5 cm 与整机核准误差分别验收 | §4.5、§6.3 |
| 独立安全观测 | 明确数据提供方、未知值、冲突及到期处理 | §4.6、§6.4 |

## 1. 模块定位与总体架构

### 1.1 职责边界

* **负责**：
  * 读取 Load Scene 发布的场景、任务、批准外参 `calib:active` 与整机凭证。Calibration 产出求解候选，审核人负责批准。AVFusion 不读候选作在线推理依据。
  * 通过 SPMC 共享内存（Seqlock 无锁协议）读取已提交的同步索引与原始帧。按 20 Hz 发布结果或缺测状态。
  * 运行 `AVFusion` 多模态识别引擎：全场 CenterPoint（整机框、机鼻锚点、有向航向）+ 局部高分辨率 CenterPoint（鼻轮组）+ 局部道面与轮轴拟合（接地点）+ PlaneLib 多帧激光轮廓筛选与 YOLO26 受限视觉分类。
  * 在**不污染感知链路**的前提下，于输出层执行**后置只读目标机型核验（`target_check`）**，支持基于已确认机型或激光轮廓区间提前判定是否“不是目标飞机”。
  * 将 20 Hz 结果通过 Redis 事务写入 `latest` 与 `results` Stream，并同批维护 `cursor` 供 `Integration` 消费，并通过 MQ 响应上游控制事件与上报模块健康状态。
* **不负责**：
  * 传感器采集解码、原帧率回放与 SHM 写入（由 `Load Scene` 负责）。
  * 机位外参标定与 S 系建系（由 `Calibration` 负责）。
  * 停位线选择、剩余停靠距离计算、引导屏显控与安全放行（由 `Integration` 负责）。

### 1.2 逻辑架构与上下游数据流

```text
  [ Load Scene ] ── SHM v2 视频、点云、同步索引 ──┐
         ├── Redis 场景、任务、已批准外参及验证状态 ─┤    ┌─────────────────────────────┐
         ├── 场景切换、配置变更、外参批准、验证通知 ─┼──→ │    AVFusion (Recognize)     │
         └── 回放结束 ← 处理完成回执 ────────────────┤    │  ┌───────────────────────┐  │
  [ 进程监管端 ] ── 当前识别实例授权 ────────────────┘    │  │ 边界层 S 系转换适配器  │  │
                                                       │  │ (新 S 系 <-> 内核旧系) │  │
                                                       │  └───────────┬───────────┘  │
                                                      │              ▼              │
  [ ModelResult ] ──(bundle_id 只读装载)─────────────> │  CenterPoint(整机+鼻轮)     │
  [ PlaneLib    ] ──(pl-1.0 厂家尺寸库)──────────────> │  + YOLO26 + 激光轮廓判断    │
                                                      │  + 轨迹跟踪 + 轮轴接地拟合   │
                                                      │              │              │
                                                      │              ▼              │
                                                      │  后置只读核验 (target_check) │
                                                      └──────┬───────────────┬──────┘
                                                             │               │
                                (20 Hz 高频结果: 流、快照、游标)  ▼               ▼ (低频控制/告警)
                                                         [ Redis ]      [ MQ Broker ]
                                              R + results / latest / cursor   evt.recognize_ready /
                                                             │               evt.recognize_health
                                                             ▼
                                                      [ Integration ]
```

### 1.3 运行状态机

| 状态 | 触发条件 | 核心行为 | 下一状态 |
| :--- | :--- | :--- | :--- |
| `INIT` | 进程启动 | 装载并校验 `bundle_id` 模型组合与 `PlaneLib`；连接 Redis 与 MQ | `WAITING_DEPS` |
| `WAITING_DEPS` | 初始装载或重新装载 | 依据授权和配置摘要发布能力清单，再等 Load Scene 的场景、批准外参和整机凭证。所有依赖一致后才启动有效推理 | `READY` / `ERROR` |
| `READY` | 依赖齐全 | 只读挂载 SHM 通道，发送 MQ `evt.recognize_ready`，启动 20 Hz 调度时钟 | `RUNNING` |
| `RUNNING` | 调度运行 | 按完整新扫描触发推理，按 §3.1 每 50 ms 提交一条结果或无效状态 | `RELOADING` / `RESETTING` / `DRAINING` / `STOPPED` |
| `RESETTING` | 已提交的任务目标发生变化 | 重读场景上下文，按场景代只清理一次旧目标和未提交结果。仅阶段或核验修订变化时保留同轨滤波 | `RUNNING` / `WAITING_DEPS` |
| `RELOADING` | 配置、外参、写端或 IPC 启动代变化或凭证失效 | 停用旧测量并取消旧代在途结果。按场景代重挂 SHM，重读活动批次。相同代的重复通知不重复复位。凭证失效不等新代 | `WAITING_DEPS` |
| `DRAINING` | 收到本次回放的 `evt.playback_finished` | 复核末索引，排空窗口、落盘、核对缺口，发送 `evt.playback_drained` | `STOPPED` |
| `STOPPED` | 已回报收尾或终止信号 | 停止发布，解除 SHM 映射，撤销实例授权。意外退出不可标为完整 | 退出 |
| `ERROR` | 依赖冲突、授权失败或结果一致性不明 | 停止输出可用测量，保留诊断，对账后重新装载 | `INIT` / `STOPPED` |

---

## 2. 新 S 系 3D 坐标系与边界层兼容转换

### 2.1 新 S 系定义（全系统统一标准）

对外接口升级为 `schema_version="3.0"`，严格遵循全系统统一的 **新 S 系右手笛卡尔坐标系**（与 `Load Scene`、`Calibration` 完全一致）：

* **原点** $O$：机位中心线与**第一条（靠航站楼/VDGS 侧）停位线**在道面上的交点。
* $+Y$ **轴**：沿机位中心线**远离航站楼（指向机坪/来机方向）**。正常对正进位时 $y_S$ 递减。
* $+X$ **轴**：位于机坪平面内，站在原点面向 $+Y$ 时的**右侧**（与第一条停位线平行）。
* $+Z$ **轴**：垂直于机坪拟合地面**向上**，满足 $\hat{x} \times \hat{y} = \hat{z}$。
* **航向角 `heading_deg`**：机尾指向机头的机身纵轴在 S 系 $XY$ 平面内相对 $+X$ 轴的有向角，从 $+X$ 逆时针转向 $+Y$ 为正，范围 $[-180^\circ, 180^\circ)$。**飞机正对进位（朝 $-Y$ 方向行驶）时，`heading_deg = -90.0°`**。

### 2.2 边界层兼容转换（保护已有训练权重与标注）

现有已训练的 CenterPoint 权重与历史 V1.3 内部算法内核基于旧机位系（`+X` 朝机位外、`+Y` 朝左、`+Z` 向上）。为避免推翻已有权重与标注资产，在 `算法/src/识别/预处理/` 与 `算法/src/接口/输出/` 之间引入**边界层刚体转换**：

1. **输入侧（新 S 系 $\to$ 内核旧系）**：将从 `Load Scene` SHM 读取的雷达点云经 `Calibration` 的 $T_{S\_\text{from}\_\text{lidar}}$ 变换到新 S 系后，若进入旧权重内核，左乘 $T_{\text{old}\_\text{from}\_S} = R_z(-90^\circ)$：
   $$
   T_{\text{old}\_\text{from}\_S} = \begin{bmatrix} 0 & 1 & 0 & 0 \\ -1 & 0 & 0 & 0 \\ 0 & 0 & 1 & 0 \\ 0 & 0 & 0 & 1 \end{bmatrix}
   $$
2. **输出侧（内核旧系 $\to$ 新 S 系）**：将内核输出的 3D 框中心、机鼻锚点、鼻轮接地点及航向角统一转换回新 S 系再发布：
   $$
   \begin{bmatrix} x_S \\ y_S \\ z_S \end{bmatrix} = \begin{bmatrix} -y_{\text{old}} \\ x_{\text{old}} \\ z_{\text{old}} \end{bmatrix}, \qquad \psi_S = \text{wrap180}(\psi_{\text{old}} + 90^\circ)
   $$
   * 协方差/不确定度同步交换：$\sigma_{x,S} = \sigma_{y,\text{old}},\ \sigma_{y,S} = \sigma_{x,\text{old}},\ \sigma_{z,S} = \sigma_{z,\text{old}}$。
   * 3D 框尺寸 `size_lwh_m` 沿机体轴定义，保持不变。

**兼容性检查**　旧内核使用的相机和雷达外参都要转换到同一个旧系。若投影在旧内核内完成，使用 `T_cam_from_old = inverse(T_old_from_S · T_S_from_camera)`。雷达到相机的相对变换和原图像素坐标不变。输出框偏航与航向采用同一角度变换，速度按 `[−vy_old, vx_old]` 旋转。完整协方差按 `R Σ Rᵀ` 变换，仅有分轴标准差时才直接交换。跨版本先校验原点、轴向、角度和版本，禁止仅改协议号或重复旋转。原点不同的历史样本须先完成各自的平移配准。

---

## 3. 20 Hz 时序调度与多目标关联

### 3.1 20 Hz（50 ms）固定节拍与 SHM 取数

#### 3.1.1 发布周期与独立量测

每机位每 50 ms 分配一个结果序号。周期按调度时钟的左闭右开区间划分，恰在右边界提交的新扫描归入下一周期。新完整扫描提交后立即触发计算，每个周期最多提交一条结果。周期内已有结果时不得再补状态包。为事务提交预留时间，在本周期的输入或计算等待截止点仍未取得可用输入时发布 `INPUT_INVALID`，原因区分 `NO_NEW_SCAN`、`SCAN_INCOMPLETE` 和 `CLOCK_INVALID`。已启动推理但错过截止点时发布 `TIMEOUT`，迟到结果不得回写轨迹、刷新证据或补发成下一周期量测。发布失败记录序号缺口。

* **扫描去重**　按场景代、雷达采集实例和 `lidar_scan_id` 识别独立扫描。重复同步索引、重复视频帧和重复读槽均不增加扫描计数。当周期积压时选最新已完整提交且尚未处理的合格扫描，逐项记录跳过、覆盖和迟到数量。采集实例重启或时间回退时清空旧关联并重新验证时钟。
* **帧身份**　读取前后核对 `activation_id, scene_version, writer_id` 和 `stream, rev`。结果顶层原样携带这些字段。物理扫描与推理周期分别按 `writer_id + scene_version + lidar_scan_id` 和 `run_id + seq` 去重。若提交前上下文已改变，拒绝迟到结果并记录缺口，不得改贴新 rev。
* **读槽与配对**　遵循 [Load Scene §2、§4](vdgs_load_scene.md)。读取 SHM v2 同代同步索引和槽，复核 Seqlock、有效位、帧号、完整性、时钟与 `scene_version`。槽头 `timestamp_ns` 为扫首，偏移 56 的 `scan_end_ns` 为 ROI 过滤前的完整扫末。以扫末为基准，取触发时已提交且绝对时间差最小的图像，等距优先较早曝光。按原始时间精度检查 `|scan_end_ns − exposure_ns| ≤ 35 000 000`，通过后再换算毫秒。若上游配置更严格，执行更小门限。`pair_skew_ms` 为扫末减曝光时刻，图像较早时为正。不得等待未提交的未来帧。
* **失配处理**　未配对时清空视频 ID、曝光时间、图像尺寸及配对差，撤销当帧二维检测与视觉分类证据。仅经独立验证的单雷达模式可继续发布有效位置，其他情况置 `position_valid=false`。若没有新扫描，雷达及配对字段置空，无效包按 §5.4 清空量测。无新扫描不进入三帧统计。真实丢帧、换轨、时钟失锁或超出允许间隔时重建稳定窗口。
* **运动补偿**　用逐点 `time_offset_us` 和同轨迹运动估计将目标点补偿至扫末，道面保持静止。扫末可证、时钟同步、补偿与误差预算有效时，取 `position_at_ms=floor(scan_end_ns/10⁶)`。扫末不可信、采样在未来或时钟失锁时位置无效。推理开始、预测、发布和快照刷新时间均不得替代采样时间。

**旧数据回放**　历史 10 Hz 视频和 10 Hz 雷达样本必须从原始帧重新配对。旧版以扫描中点得到的 50 ms 偏差不能直接套用新规则。例如扫末在 100 ms，若只有 0 ms 图像已提交，差 100 ms，应判失配。若 100 ms 图像也已提交且其他校验通过，偏差为 0 ms。测试以虚拟时钟推进，暂停期间不积累停稳时长，禁止预读未来帧参与配对。

#### 3.1.2 关键路径、截止与降级

**两个独立检查**　每周期 50 ms 内完成识别发布。位置从扫末到最终消费的年龄还须按 §5.5 逐次检查。持续显示要求相邻有效采样间隔加上后一帧从扫末到最终消费的延迟及计时误差不超过 100 ms。采样间隔恰为 50 ms 时，其余环节合计最多 50 ms。采样间隔为 100 ms 时已无正处理余量。

| 阶段 | 原试算值 | 需要实测的依赖 |
|---|---:|---|
| SHM 读取、预处理与补偿 | 5 ms | 检查读槽、拷贝完成和时间对齐 |
| 点云路径 P | 28 ms | 整机、主轨迹、局部鼻轮、轮轴拟合及几何候选就绪 |
| 视觉路径 D、C | 合计 20 ms | 通用检测 D 可并行。原图裁剪、分类和受限判定 C 依赖同一目标的投影关联与候选 |
| 后置处理 F | 5 ms | 汇合后完成核验、质量状态和序列化 |
| 提交及余量 R | 12 ms | 事务提交、调度抖动及超时状态发布预留，分别计量 |

按现有串行依赖，保守试算为 `5 + max(P, D) + C + F + R`。代入上表得到 `50 + C` ms。只要 C 有正耗时，原分配就需要调整。若改为提前计算视觉特征，也只能在目标关联通过并取得完整候选后进行正式选择。共享 GPU 时以实际同步点及关键路径为准，独立 CUDA Stream 不保证并发。

**调整后的分配示例（待压测）**　按扫末起算。若下游消费和计时误差合计预留 8 ms，识别端必须在 42 ms 内提交。下表给出一组可检验的分配，未将它写成设备能力或新增验收门限。

| 路径 | 试算耗时 | 相对扫末的最迟完成时刻 |
|---|---:|---:|
| 成帧提交、SHM 取数、排队与预处理 | 4 ms | +4 ms |
| P 与 D 并行 | P 22 ms，D 14 ms | 两路均在 +26 ms 前就绪 |
| 同轨关联、候选内分类 C | 6 ms | +32 ms |
| 后置处理 F | 4 ms | +36 ms |
| 序列化后的 Redis 事务及提交余量 R | 6 ms | +42 ms |
| 下游传输、决策、显示及计时误差 | 8 ms | +50 ms |

按此例，`4 + max(22,14) + 6 + 4 + 6 = 42` ms。若到 +26 ms 仍缺视频分支结果且无法保证后续截止，则跳过 C，保留可用的独立证据。若新扫描间隔增至 55 ms，持续显示留给全链路的时间只剩 45 ms，原试算也必须重新核对。不得放宽位置年龄上限来补足预算。

从扫末开始记录 SHM 提交、排队、推理各分支、汇合、Redis 提交、Integration 处理及最终消费时刻。把识别后的传输、决策、显示及计时误差计入剩余预算。预警和停止等待时点按剩余提交预算倒推，不能统一等到 +45 ms 才降级。视觉超时仅撤销视觉证据，鼻轮超时可保留独立有效的整机结果并置位置无效。整周期超时按 §5.4 处理。未经目标设备、并发机位数及完整链路验证，不宣称满足 20 Hz 连续引导。

### 3.2 多目标跟踪与主飞机选择

* 先在三维空间做全目标跟踪（状态 $[x, y, v_x, v_y, \psi, \omega]$），再结合入口区、进位走廊趋势、机鼻位置与连续观测数锁定本机位主目标 `track_id`。
* 锁定后以轨迹连续性优先，允许转弯、偏线和停稳；**严禁将航向强行吸附为 $-90^\circ$ 或将横向偏移 $x_S$ 强行清零**。
* 多目标无法区分时发布 `status="AMBIGUOUS"`。核实 `evt.aviation_switched` 指向新场景代或建立新轨迹后，清空原轨迹的机型、轮位和滤波历史。同一通知重投不重复复位。

---

## 4. 识别算法与 PlaneLib 轮廓判断

### 4.1 全场 CenterPoint 与机身航向

* 稀疏体素编码 + BEV 特征，保留离地高分层信息，输出四个头：**整机 3D 框**、**固定机鼻锚点**（正面近距机尾不可见时仍可稳定定位前段）、**机身有向航向**（$\sin\psi, \cos\psi$）以及**激光轮廓特征输入**。
* 航向融合网络预测与机身切片边界中点拟合，通过机鼻朝向与历史轨迹消除 $180^\circ$ 翻转；无法确定朝向时置空 `heading_deg` 并标记 `HEADING_AMBIGUOUS`。

### 4.2 PlaneLib 与多帧激光轮廓判断

* **纯感知原则（严禁先验泄漏）**：机场、机位、目标停位线、航班号及 `Load Scene` 下发的 `current_aviation` **均不参与**轮廓候选筛选与分类器决策。
* **PlaneLib (`pl-1.0`)**：维护 10 个系列、34 个型号条目的空客/波音手册标称闭区间（机长 `length`、翼展 `span`、鼻尖至前轮轴距 `nose_to_nlg`、机身外宽 `fuselage_width` 及距鼻尖 1/2/4 m 渐扩曲线 `profile`）。三维资产真值 `mesh_truth.json` 仅用于离线核验，推理期禁止读取。
* **多帧稳定特征与区间筛选**：
  * 同一轨迹连续至少 **3 个有效扫描周期**（按 §3.1 的独立扫描计数，相邻扫描间隔 $\le 0.30\text{ s}$）取稳定特征中位数。
  * **下界安全原则**：可见机长/翼展下界扣除测量预算后仍大于某型号标称上限时，方可排除该型号；**绝不因尾部遮挡缺失而排除长机型**。
* **唯一输出与候选内受限分类**：
  * 激光筛选仅剩 1 个可靠子型号且具备交叉证据（完整翼展或完整机长至少一项，另有一项独立相符量测） $\to$ 直接输出（`source="LIDAR_UNIQUE"`）。
  * 剩多个子型号（同系列亦适用）且权重覆盖全部候选 $\to$ 仅在存活候选集合内使用 YOLO26 子型号分类器（`source="CANDIDATE_CLASSIFIER"`，禁止候选外类别获选）；视觉不可用或类别未覆盖时回退几何模板均方根残差比较（`source="CANDIDATE_TEMPLATE"`）。
  * 同系列难以区分子型号时回退确认机型（`level="MODEL"`）；证据不足时输出 `UNKNOWN`。

**分类能力与候选范围**　`pl-1.0` 收录 34 项，`avf-002` 视觉权重覆盖 13 项。权重覆盖的 13 项与 IPC 目录和厂家库交集的 13 项分别统计，不能根据数量相等认定清单相同。分类前逐个比对规范子型号，禁止先删除未训练的类别再做唯一判断。保留候选内原始分数，不对截取的子集重新归一化。只有权重覆盖全部存活候选、图像关联有效且视觉判据通过时，才可用 `CANDIDATE_CLASSIFIER` 确认。分数不足时回退到有独立依据的系列或 UNKNOWN。

**不完整点云**　现有提取器把可见机长作为下界。单翼不可翻倍，局部遮挡不得作为完整翼展。几何模板只在候选内比较，有效特征及区分度不足时不得强选。图纸估计的机鼻曲线、同系列借用值和鼻尖至轮轴距离仅提供辅助证据。保存量测缺失、遮挡及候选未能细分的原因。

**离线诊断隔离**　旧工程 `visual.jsonl` 绑定原始结果摘要、运行号、序号与当帧关联检测框。候选仅可标注“视觉候选，未核验”，`verified=false`。不写回 `aircraft.type`、`target_check` 或 `verified_model`，不据此选线或产生控制指令。生产协议无需该文件。

### 4.3 后置目标机型核验（`target_check`，含轮廓提前排除）

为满足系统架构图“输出飞机是不是目标飞机”的要求，同时保持 4.2 节算法无先验泄漏，在最终结果序列化层增加**纯后置只读核验模块 `target_check`**。该模块读取 `Load Scene` 的 `dynamic:current.current_aviation`（记为 `expected`），结合 `PlaneLib` 与当前周期的 `aircraft.type` 给出实时核验结论：

| `target_check.status` | 判定条件 | 业务含义（面向 `Integration`） |
| :--- | :--- | :--- |
| `MATCH` | 同一轨迹、证据新鲜、类型 CONFIRMED、级别 SUBTYPE，且规范子型号与预期完全相同 | 仅给出本帧核验结果 |
| `MISMATCH_BY_TYPE` | 独立确认的子型号与预期不同，或确认的系列已排除预期 | 提交 G202 依据 |
| `MISMATCH_BY_CONTOUR` | 预期在库内，可靠多帧特征按第 4.2 节明确排除该型号，留存排除量测和界限 | 提交 G202 依据。候选缺项本身不足以排除 |
| `PENDING` | 同系列或多候选且不能明确排除，或特征不足、证据过期、证据冲突 | 不确认。进入 25 m 仍未确认按 G203 |
| `NO_TARGET_SPECIFIED` | 无激活预期 | 禁止自动核验通过 |
| `TARGET_OUT_OF_LIB` | 预期不存在于当前 PlaneLib | 返回能力缺口，不伪造不符结论 |
| `UNSUPPORTED_SUBTYPE` | 预期在库，但当前组合无经验证的对应识别能力 | 阻止自动激活，`valid=false`。此状态与 Load Scene 的能力检查一致 |

**核验顺序**　先处理无预期、库外及能力不足，再检查任务、轨迹、版本和证据时效。通过上述检查后，再比较独立识别与轮廓证据。有冲突时置 `PENDING`、`valid=false` 并报诊断。其余依次判断独立确认结果、明确的轮廓排除、待定。确认系列与预期同系列时不得给 MATCH。多个候选仍可能可靠排除预期。若已确认系列与轮廓结论不矛盾，可在证据完整时报告该项排除。禁止用人工登记、航班号或计划号补全 `verified_model`，同型号也不能证明航班身份。

**证据有效期**　`target_check` 必带 `evidence_id, evidence_at_ms, valid_until_ms, valid, expected_aviation, status, match_level, contour_excluded, exclusion_evidence, detail`。有效结论仅包括 MATCH 和两种明确不符。`valid_until_ms=evidence_at_ms+type_evidence_ttl_ms` 为排他截止，起点取支持该结论的最新独立观测采样时刻。寿命由核准策略提供，重复发布不延长。证据 ID 在同一运行内唯一，并与任务、轨迹和扫描绑定。缺证据、歧义、过期或轨迹中断时 `valid=false`，不沿用历史 MATCH，缺失的证据字段填 null。G202/G203 锁存归 Integration，见 §5.6。

**分类与核验分开计时**　`aircraft.type` 保留 `evidence_id, evidence_at_ms, evidence_age_ms`。年龄是 `at − evidence_at_ms`，按实际输入独立采样时刻计算，不随刷新清零。`target_check` 使用独立证据编号，类型核验时另带 `classification_evidence_id` 指向采用的分类证据，纯轮廓排除或无分类时为 null。两组证据不得互相延期。缺测项写 null。第 5.4 节中分类由配对图像和扫末几何候选共同形成，两项结论均使用该次扫末作为最新观测时刻，发布时年龄 35 ms。

#### 轮廓提前排除与复核

在独立轮廓比较时，为每个被排除型号保存量测、适用构型和比较过程。后置核验只读取预期型号对应的记录，不把预期送回识别器。至少三个同轨迹、不重复的连续合格扫描支持同一项排除，特征稳定且误差预算适用于当前距离、角度和可见性时，才允许据此报告 `MISMATCH_BY_CONTOUR`。所有可适用构型都须被排除。任一构型仍相容、证据有冲突或预算未核准时均不得据此判不符。

| 量测类型 | 排除条件（米） | 保留候选的边界 |
|---|---|---|
| 完整尺寸，标称区间 [L,U]，量测 m，误差上界 e | `m + e < L` 或 `m − e > U` | 区间相交或刚好接触 |
| 可见下界 b | 仅当 `b − e > U` | 下界较短、相等或不可靠 |
| 辅助特征、视觉缺类、无有效轮廓 | 不允许单独排除 | 记录证据不足原因 |

`contour_excluded=true` 必须同时给出 `exclusion_evidence`，否则为 false 且对象为 null。排除记录与外层 `run_id, track_id, scene_version, versions, target_check.evidence_id` 一起归档。`exclusion_evidence` 按下例记录一项可独立复算的充分依据，其他排除量测按同一证据 ID 在评估日志中留存。下例只演示判别运算，使用 B757-200F 的标称上限与假设误差，和 §5.4 的 MATCH 场景相互独立。

```json
{
  "excluded_subtype": "B757-200F",
  "library": "pl-1.0",
  "policy": "demo-contour",
  "error_profile_id": "demo-contour-budget",
  "feature": "length_min",
  "measurement_kind": "LOWER_BOUND",
  "scan_ids": [101, 102, 103],
  "scan_end_ms": [5050, 5100, 5150],
  "values_m": [49.0, 49.1, 49.2],
  "median_m": 49.1,
  "nominal_interval_m": [47.32, 47.32],
  "error_upper_m": 1.5,
  "comparison": "LOWER_BOUND_ABOVE_MAX",
  "margin_m": 0.28
}
```

本例三次修正下界均高于 47.32 m，中位数的排除余量为 `49.10 − 1.50 − 47.32 = 0.28 m`。若只有 48.82 m，扣除 1.50 m 后等于上限，不能排除。实验策略 `contour-1.0` 的默认容差未经独立验证，不得作为现场核准的排除上界。

### 4.4 鼻轮局部 CenterPoint 与轮轴接地定位

* 以机鼻锚点向下后方裁剪原始分辨率点云，采用高分辨率局部 CenterPoint（$0.02 \sim 0.04\text{ m}$ 网格）检测鼻轮组 3D 框与轮轴候选。
* 在轮框外侧拟合局部道面 $n^\top p + d = 0$（与 `Calibration` 地面模型交叉校验），在框内分离胎面点拟合双胎轮心 $c_i$ 与共同轮轴 $a$，沿法向投影求双胎接地中点 $g = (g_{\text{left}} + g_{\text{right}})/2$。
* **严格有效性门禁**：仅见单胎（`ONE_TIRE_ONLY`）、仅见支柱（`NO_TIRE_SUPPORT`）或道面拟合失效（`GROUND_INVALID`）时，**必须将 `contact.point_s_m` 置为 `null`**，严禁沿用上一帧坐标或用整机框/机型尺寸外推代填。

**二维框来源**　`DETECTED` 保留原始检测框，`PROJECTED` 使用批准的内外参，将三维框的八角点变换到曝光时刻，再投到畸变原图取 xyxy 外包框。缺少配对、外参、正深度或必要的运动依据时不输出该投影。裁剪、缩放须保留到原图的反变换。复核结果与原始观测分开保存，禁止用复算值改写实测框。

### 4.5 位置质量、速度与停稳证据

| 输出 | 生成方法 | 无效处理 |
|---|---|---|
| `reference_point_s_m` | 对同帧 `nose_gear.contact.point_s_m` 按 [Calibration 第 2.2 节](vdgs_calibration.md) 的核准换算求引导参考点。示例为零偏移。`aircraft.heading_deg` 即 `heading_s_deg` | 缺接地证据、所需航向或换算时置 null。不以框中心或预测点替代 |
| `position_valid` | 生产者检查同一计时基准、唯一目标、实测双胎、配置、时效、误差报告适用范围。Integration 按实际距离段再核对分轴限值 | false 时禁止导出距离或延用上次坐标。`contact.state=MEASURED` 仍可能质量不合格 |
| `quality` | `error_bound_xyz_m` 是参考点分轴上界，`static_error_upper_m` 是整机核准的停稳纵向误差上界，均绑定 `error_profile_id`。`sigma_xyz_m` 仅表示经校准的标准差 | 未校准值传 null，`calibrated=false`，标记 `UNCERTAINTY_UNCALIBRATED`，禁止自动判准。运行中必要位置依据失效走 G215 |
| `motion` | 对同一参考点的不同实测扫描按采样时刻估计 `velocity_s_mps=[vx,vy]`。有偏移时计入航向变化。`approach_speed_mps=−vy`，接近为正，远离为负，不取整 | 首帧、跨轨、间隔异常、仅预测或质量无效时速度 null，`approach_speed_valid=false`。不得取绝对值或以地速代替 |
| `motion.stationary` | 按 `stationary_policy` 用平面速率与有效连续样本判定。速率 ≤进入值持续达到 hold_ms 才置 true，≥退出值置 false，滞回区保持已知状态。`stationary_at_ms` 记录本次确认停稳时刻 | 样本间隔超限或身份不明置 null，重置计时，非 true 时停稳时刻为 null。暂停不能算停稳 |

`motion.movement_event` 在同一目标 true → false 时输出 `{event_id,kind:"MOVED_AFTER_STOP",at_ms,prior_stationary_at_ms}`，其余为 null。Integration 消费结果流并按事件号去重。无效断档同样撤销现行停准资格，恢复后重新核实。历史自动结论只追加失效事件。静止、自动停准和人工两次停稳确认分别记录。

#### 定位质量的三层判定

1. **测到了什么**　以双胎接地中点为鼻轮量测。记录可见性、道面拟合、时钟和补偿检查。即使结果存在，未经验证的量测只可供诊断。禁止把预测补点计入有效周期。
2. **能否用作引导位置**　按 [Calibration §2.2](vdgs_calibration.md) 应用批准的换算。非零偏移需有有效航向。误差报告必须覆盖外参、停位线复测、轮轴投影、时间同步、运动补偿、偏移及航向传播，按设备、机型、距离段、标定版本、算法组合与配置摘要核对。报告须写明分轴上界的合成方法及适用条件。标准差、拟合残差、P95 或 5 cm 目标均不能直接充当上界。
3. **能否判定停准**　Integration 再检查位置年龄、距离段限值、静止纵向上界和任务条件。缺少必要上界时禁止自动判准。有效测点超出误差报告适用范围时，保留原接地点用于复核，置 `position_valid=false`，撤销依赖它的速度与停稳结论。配置或报告失效按 §5.1、§5.6 处理。

人工复核中、`approved=false` 或仅完成离线一致性检查的标定，只能用于隔离预览，须标出未核准状态。禁止将其作为 `calib:active` 生效依据或用于证明整机达到 5 cm。

### 4.6 独立占用与路径阻挡

独立检测器或 IPC 可向 Integration 直接发布，也可由 Recognize 将同源观测附在 `safety_observation`。每条观测单独记录 `source, at_ms, expires_ms, evidence_id`，按证据号去重。未接入时输出未知，不宣称现有四项模型已覆盖人车或 FOD。

* `occupancy.occupied` 取 true / false / null。仅覆盖满足要求且独立检测明确清空时可报 false。`occupancy_id` 由 Integration 建立并回传，暂失目标不换号。NO_TARGET、AMBIGUOUS、超时或撤挡均不能证明清空。
* `obstruction` 含 `blocked, zone_id, classes[], safe_to_wait`。类别可为 PERSON / VEHICLE / FOD / PBB / OTHER。排除本机位已关联飞机，保留非目标入侵。覆盖不足、过期或无来源时布尔值为 null。只有有效的等待依据和独立安全条件同时成立，Integration 才能走 G205 WAIT。设备窗口遮挡单独读取 Load Scene 的 `window_blocked`。
* 独立观测即使主轨迹丢失也按各自时间处理。跨源矛盾提交核查，不得用负检测清除其他来源的停止要求。

**来源与失效约定**

| 观测 | 责任方与路径 | 缺失或失效时 |
|---|---|---|
| 机位占用 | 独立占用检测器或 IPC 提供，Integration 建立并维护 `occupancy_id` | `occupied=null`，保留原占用关联等待复核 |
| 路径阻挡 | 已验证的区域检测器或 IPC 提供，按 `zone_id` 及可检测类别声明覆盖 | `blocked=null, safe_to_wait=null`，不以空类别列表证明无阻挡 |
| 设备视窗遮挡 | Load Scene 的 `evt.sensor_health.window_blocked`，单独处理 | 未覆盖或过期为未知，不代替路径观测 |

部署配置列明每个来源、覆盖区域、支持类别、时钟及有效期。直达 Integration 与经 Recognize 转发的同一观测使用原始 ID、采样时刻与截止时间，按来源和证据 ID 去重。转发不续期。无来源时观测值及证据标识、时间填 null。失效和冲突不撤销已产生的独立停止要求。仅在所有必需覆盖均有效且明确清空时，才可报告清空。现有四项权重不承担这些独立检测任务。

---

## 5. 对外接口文档

### 5.1 Redis 接口规范

生产机位前缀 `P=vdgs:scene:ZHEC:346:`，测试机位前缀 `P=vdgs:test:replay-001:scene:ZHEC:346:`。生产识别前缀 `R=P + recognize:`，测试识别前缀 `R=P + recognize:test:replay-001:`。测试的内外两处编号均为调度器授权的 `replay_id`。禁止从消息自报的编号改选实例，禁止回退生产键。表中花括号为替换符，实际键名不带花括号。 全部消息、共享内存和连接凭据按 [Load Scene §5.6](vdgs_load_scene.md) 分域。测试信封 `run_id` 是回放号。结果顶层 `run_id` 始终是推理运行号，回放号单列为 `replay_id`，在线为 null。

#### 1) 上游只读 Key

* `vdgs:scene:active` 仅作单机位发现提示。机位与资源由授权上下文决定。下列机位键均以 P 开头。
* `static:base`、`static:stop_lines`、`static:calibration`：机位基准、停位线与相机内参。
* `dynamic:current`：读取 `scene_version` 与 `current_aviation`（仅供后置 `target_check`）。
* `runtime:shm_meta`：获取 SPMC 共享内存名称与槽位布局。
* `calib:active`：读取经审批生效的 $T_{S\_\text{from}\_\text{lidar}}$、$T_{S\_\text{from}\_\text{camera}}$ 及地面模型。
* `config:active`、`config:activation:{activation_id}` 与 `scene:epoch:{scene_version}` 用于核对生效批次、审核引用、批准回执、整包版本和采集布局。审批代和当前任务代可以不同。按结果的 `stream/rev` 查 `task:revision:{stream}:{rev}`，不可用场景创建时的修订替代。
* `runtime:recognizer` 给出当前授权。`instance_id` 标识监管端授权的识别进程，`run_id` 标识一次推理运行，`writer_id` 标识采集进程。三者不得混用。监管端独占 `runtime:recognizer`，以 `instance_id, run_id, bundle_id, config_hash, heartbeat_at_ms, valid_until_ms` 绑定实例。租约由宿主机实时时钟判断，不受回放暂停影响。能力清单和结果都须与当前授权一致。租约失效、授权缺失或实例更替时先停用旧结果，新实例重新发布能力清单。租约续期不延长量测、核验或整机凭证的有效期。

* `static:manifest, static:aircraft_map, static:policy, validation:current` 提供版本、参考点换算、质量与时序门限。预期机型只在后置核验和测量输出阶段使用，不能影响特征提取。生产放行须同时满足 `calib:active.approved=true`、`validation:current.validation_status=VERIFIED`、`verified_config_hash=config_hash` 及当前机位、版本、文件摘要和有效期逐项匹配。核对授权、审核回执、报告摘要及 `verified_at_ms ≤ now_ms < valid_until_ms`。读取前后复核 `activation_id, writer_id, scene_version, stream, rev` 及凭证，不一致时重读。缺记录、过期或不匹配按 E112 阻断，外参本身异常另报 E104。测试前缀与生产隔离。

**启动时发布识别能力**　先完成模型装载、自检和实例核对，按实际类别、权重及 PlaneLib 版本向 `R + capabilities` 写能力清单，再等待整机验证。新实例、推理运行或配置变化须重发，重载期间旧清单失效。

| 字段 | 内容 |
|---|---|
| `instance_id, run_id` | 已获授权的实例和本次推理运行，必须与监管端一致 |
| `bundle_id, taxonomy, models_version, config_hash` | 模型组合、PlaneLib、IPC 机型目录及整包摘要 |
| `library_subtypes, visual_subtypes` | 机型库规范子型号和分类头可直接评分的子型号，分别列出 |
| `supported_subtypes, validation_ref` | 当前配置下通过独立验证的自动子型号识别范围及依据。无验证依据时清单为空 |
| `unsupported_reasons` | 按型号列出库外、缺类、缺验证或适用范围不符等原因 |

Load Scene 按 IPC 目录、机位许可映射和 `supported_subtypes` 的交集检查自动激活资格，仍须满足整机凭证要求。每次按实际版本重算交集和差集，保留别名解析记录。禁止把 A320neo 自动映射为 A320。几何独立确认能力须单独验证，不能仅凭库中有尺寸就纳入支持清单。激活范围不得反向裁剪感知候选。示例目录的 25 项与厂家库 34 项交集为 13 项，不能据此宣称已有 13 个核准型号。

#### 2) 结果与游标的同批写入

| R 下的键 | 类型 | 内容与保留 |
|---|---|---|
| `capabilities` | String | 绑定当前实例的能力清单，换代重发 |
| `latest` | String | 最新完整 3.0 JSON，每周期覆盖，`PX 200` |
| `results` | Stream | 字段 `payload` 与 latest 字节相同，`MAXLEN ~ 120000`，20 Hz 时名义窗口约 100 分钟 |
| `cursor` | String | 常驻 `instance_id, run_id, seq, payload_digest`。latest 到期不重置游标 |

1. 同一机位只有当前授权实例可发布。周期开始分配递增序号，完整结果序列化一次，按原文字节计算 SHA-256。提交前核对授权、活动批次、当前任务、凭证、SHM 写者与游标。
2. 按 [Redis §6.3](vdgs_redis.md) 一次事务执行 `XADD results`、`SET latest PX 200` 和 `SET cursor`。同号同摘要返回原结果，不追加、不续期。旧实例、乱序、同号异值及跨代写入拒绝并告警。新实例须先取得新授权和新运行号。
3. 逐项检查执行回复。冲突时重读依赖并检查周期截止，禁止把旧量测补发到下一周期。响应丢失或执行部分失败时按实例、运行、序号、摘要、快照及流尾对账，未能确认一致时禁止使用。保留缺口和拒绝原因。
4. Integration 按结果流条目 ID 留存输入引用。一次识别可触发多次复核，按 `decision_id` 区分。若本次判定引起任务修订变化，分别保存 `input_rev, output_rev, causation_event_id`。识别结果保持原修订。

### 5.2 共享内存（SHM）接入规范

无论是 **Run Time 实时模式** 还是 **Test Mode 离线评测模式**，`AVFusion` 均统一作为只读消费者挂载 `Load Scene` 的 POSIX SHM：
* 轮询/监听 `{prefix}_sync` 的 `latest_write_seq`，按预期偶数 Seqlock、场景代和帧号校验 `{prefix}_video` 与 `{prefix}_lidar`。零拷贝时在最后一次读取或异步拷贝完成后复核，槽已覆盖则丢弃，记录原因。
* 若 `SlotHeader.flags` 中 `bit1 (IS_LAST_FRAME)` 置位，标记该通道到尾。按既定回放窗口处理末次可用扫描，不为结束标记额外生成量测。收到 `evt.playback_finished` 后核对最后序号、排空窗口内任务、报告缺口并回传收尾结果，再解除映射。

### 5.3 MQ 控制与通知规范

复用全系统统一信封（`msg_id`, `msg_type`, `airport_code`, `stand_id`, `timestamp_ms`, `payload`）。**20 Hz 高频识别结果不走 MQ**，MQ 仅负责低频控制与健康告警。

下表为生产主题模板。测试收发统一使用 `vdgs.test.{replay_id}.{stand_id}.` 前缀。控制或诊断事件写本端 `events:avfusion` 并按原 `msg_id` 重试。

| 方向 | Topic / Routing Key | 生产方 -> 消费方 | 语义说明 |
| :---: | :--- | :--- | :--- |
| **入站** | `vdgs.{stand_id}.evt.scene_ready` | `Load Scene` -> `AVFusion` | 场景配置与 SHM 就绪，触发挂载 |
| **入站** | `vdgs.{stand_id}.evt.calib_approved` | Load Scene → AVFusion | 复核批准副本和新批次，不依据通知单独放行 |
| **入站** | `vdgs.{stand_id}.evt.config_changed` | Load Scene → AVFusion | 核对写端、配置与场景代。与批准消息按代合并重挂 |
| **入站** | `vdgs.{stand_id}.evt.aviation_switched` | `Load Scene` -> `AVFusion` | 重读权威快照，换代后重置跟踪状态与 `target_check` 预期机型 |
| **入站** | `vdgs.{stand_id}.evt.playback_finished` | Load Scene → AVFusion | 进入 DRAINING，核实末索引 |
| **出站** | `vdgs.{stand_id}.evt.playback_drained` | AVFusion → Load Scene | 仅测试域。回传读取与处理结论及缺失区间 |
| **出站** | `vdgs.{stand_id}.evt.recognize_ready` | `AVFusion` -> `Integration` / 监控 | 模型组合 `bundle_id` 与 PlaneLib 装载完成，20 Hz 推理已启动 |
| **出站** | `vdgs.{stand_id}.evt.recognize_health` | `AVFusion` -> 监控 / 告警 | 连续 `TIMEOUT`（如连续 $\ge 5$ 周期）、`INPUT_INVALID` 或外参失效告警 |
| **入站** | `vdgs.{stand_id}.evt.config_validated` | Load Scene → AVFusion | 复核整包与依赖，不以通知代替校验 |
| **出站** | `vdgs.{stand_id}.evt.diagnostic` | AVFusion → Integration | 机型库、配置、传感器和软件诊断 |

每条 `evt.diagnostic` 使用统一 MQ 信封。`payload` 必含 `event_id, module, component_id, code, raw_diag, recoverable, active, occurred_at_ms, cleared_at_ms, scene_version, config_version, calib_version`。未关联的版本与解除时间允许 null。`recoverable` 为 true / false / null（未知），保留原始诊断、判定来源、事件代与任务关联。解除事件引用原事件号，不自动恢复引导。编码见 [Load Scene 第 5.5 节](vdgs_load_scene.md)。

**测试收尾**　调度端分配 `replay_id`，控制信封的 `run_id` 与它同值。只有登记为全程消费者的进程才承担追至末索引的义务。收到 `evt.playback_finished` 后复核采集实例、最后有效索引和读槽缺口，排空已接收任务并落盘，再发 `evt.playback_drained`。示例为完整 90 秒、20 Hz 主扫的成功回执。

```json
{
  "run_id":"replay-001","writer_id":"w1","consumer_id":"avfusion-01",
  "last_sync_frame_id":1800,"status":"COMPLETE","missing_ranges":[]
}
```

`last_sync_frame_id` 回显本次通知的末索引。缺失区间以闭区间数组表示，如 `[[1798,1799]]`。已知覆盖、处理失败、无有效主扫或未排空用 `INCOMPLETE`。未收到回执由 Load Scene 记为超时。按回放号、采集实例与消费者去重，同号异值须对账。

### 5.4 输出消息示例（`schema_version="3.0"`，新 S 系，20 Hz）

以下为**协议构造样例**。假设同一轨迹已有三次独立稳定扫描，三项候选均在 `avf-002` 视觉标签表内。以 `pl-1.0` 与 `contour-1.0` 复算几何候选，视觉分数、核准能力、误差报告及独立安全来源均为联调假设。示例不表示该模型已获生产核准。机体框为网络估计，`features_m` 来自点云量测，二者独立。此处假设配置已补齐有效策略，不能直接使用 Load Scene §3.4 中含 null 的策略片段。

**样例时序**　与 [Load Scene §3.2](vdgs_load_scene.md) 对应。`ipc-boot7` 的 41 为 CHECK、42 为 CAPTURE、43 为 TRACK，三者共用任务代 12。已在进入 25 m 前核验，后续证据连续有效。本次取第 43 次修订，示例同轨扫描 1598、1599、1600 的扫末依次为 1798521679890、1798521679940、1798521679990 ms。假设本样例核验寿命为 200 ms。

```json
{
  "algorithm": "AVFusion",
  "schema_version": "3.0",
  "airport_id": "ZHEC",
  "stand_id": "346",
  "gate": "346",
  "target": "LED-346",
  "stream": "ipc-boot7",
  "rev": 43,
  "activation_id": "cfg-activation-12",
  "writer_id": "w7",
  "instance_id": "avf-instance-07",
  "replay_id": null,
  "config": "cfg-12",
  "config_version": "cfg-12",
  "models_version": "models-25-v1",
  "scene_version": 12,
  "calib_version": 3,
  "versions": {
    "calibration": "demo-extrinsics-3",
    "models": "avf-002",
    "taxonomy": "pl-1.0",
    "config": "cfg-12",
    "config_hash": "demo-h12"
  },
  "run_id": "prod-20261229-001",
  "mode": "ONLINE",
  "time_base": "UTC_UNIX_MS",
  "turn_id": "T12",
  "arrival_id": "A12",
  "departure_id": null,
  "business_date": "2026-12-29",
  "arrival_flight": "MU8568",
  "outbound_flight": "MU8569",
  "occupancy_id": "O12",
  "active_stop_line_id": "S1",
  "seq": 1600,
  "t_ms": 1798521680025,
  "at": 1798521680025,
  "expires": 1798521680190,
  "processing_ms": 34.2,
  "frame_id": "S",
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
    "handedness": "right"
  },
  "source": {
    "sync_frame_id": 1600,
    "video_frame_id": 2400,
    "video_ms": 1798521679985,
    "lidar_scan_id": 1600,
    "lidar_end_ms": 1798521679990,
    "scan_start_ns": "1798521679940000000",
    "scan_end_ns": "1798521679990000000",
    "exposure_ns": "1798521679985000000",
    "pair_skew_ms": 5,
    "motion_compensated": true,
    "image_wh_px": [
      1920,
      1080
    ],
    "lidar_start_ms": 1798521679940,
    "clock_valid": true
  },
  "status": "OK",
  "reasons": [],
  "track_id": "ac-07",
  "reference_id": "NLG_CONTACT",
  "reference_point_s_m": [
    0.11,
    3.52,
    0.01
  ],
  "position_at_ms": 1798521679990,
  "expires_ms": 1798521680090,
  "position_valid": true,
  "quality": {
    "calibrated": true,
    "error_profile_id": "demo-ep3",
    "error_bound_xyz_m": [
      0.04,
      0.05,
      0.03
    ],
    "static_error_upper_m": 0.1
  },
  "motion": {
    "velocity_s_mps": [
      0.003,
      -1.251
    ],
    "approach_speed_mps": 1.251,
    "approach_speed_valid": true,
    "stationary": false,
    "stationary_at_ms": null,
    "movement_event": null
  },
  "safety_observation": {
    "occupancy": {
      "source": "stand-detector",
      "occupied": true,
      "occupancy_id": "O12",
      "at_ms": 1798521679990,
      "expires_ms": 1798521680090,
      "evidence_id": "occ-8"
    },
    "obstruction": {
      "source": "zone-detector",
      "blocked": false,
      "zone_id": "path-1",
      "classes": [],
      "safe_to_wait": null,
      "at_ms": 1798521679990,
      "expires_ms": 1798521680090,
      "evidence_id": "zone-8"
    }
  },
  "target_check": {
    "expected_aviation": "B777-300ER",
    "status": "MATCH",
    "match_level": "SUBTYPE",
    "contour_excluded": false,
    "evidence_id": "type-ac07-1600",
    "classification_evidence_id": "class-ac07-1600",
    "exclusion_evidence": null,
    "valid": true,
    "evidence_at_ms": 1798521679990,
    "valid_until_ms": 1798521680190,
    "detail": "confirmed subtype"
  },
  "aircraft": {
    "category": "AIRCRAFT",
    "score_3d": 0.98,
    "bbox_3d": {
      "center_s_m": [
        0.002,
        34.56,
        5.9
      ],
      "size_lwh_m": [
        73.86,
        64.8,
        18.5
      ],
      "axes": "BODY",
      "yaw_deg": -89.8
    },
    "bbox_2d_xyxy_px": [
      380,
      320,
      1540,
      890
    ],
    "bbox_2d_source": "DETECTED",
    "nose_anchor_s_m": [
      0.131,
      -2.37,
      3.5
    ],
    "heading_deg": -89.8,
    "heading_state": "MEASURED",
    "heading_sigma_deg": 0.15,
    "type": {
      "label": "B777-300ER",
      "level": "SUBTYPE",
      "subtype": "B777-300ER",
      "family": "B777",
      "state": "CONFIRMED",
      "confidence": null,
      "uncalibrated_score": 0.96,
      "top_k": [
        [
          "B777-300ER",
          0.96
        ],
        [
          "B747-400",
          0.02
        ],
        [
          "A340-600",
          0.02
        ]
      ],
      "evidence_id": "class-ac07-1600",
      "evidence_at_ms": 1798521679990,
      "evidence_age_ms": 35,
      "source": "CANDIDATE_CLASSIFIER",
      "geometry": {
        "library": "pl-1.0",
        "policy": "contour-1.0",
        "features_m": {
          "length_min": 69.5,
          "span": 63.5,
          "nose_to_nlg": 5.89,
          "fuselage_width": 6.4,
          "profile": [
            2.56,
            3.24,
            4.6
          ]
        },
        "candidates": [
          "B777-300ER",
          "A340-600",
          "B747-400"
        ],
        "reason": "MATCH"
      }
    }
  },
  "nose_gear": {
    "category": "NOSE_WHEEL_GROUP",
    "score_3d": 0.96,
    "bbox_3d": {
      "center_s_m": [
        0.11,
        3.52,
        0.39
      ],
      "size_lwh_m": [
        0.76,
        0.84,
        0.76
      ],
      "axes": "BODY",
      "yaw_deg": -89.8
    },
    "bbox_2d_xyxy_px": [926.93, 563.59, 1000.27, 645.57],
    "bbox_2d_source": "PROJECTED",
    "projection": {
      "basis": "RAW_IMAGE_AT_EXPOSURE",
      "dt_ms": -5, "translation_s_m": [-0.000015, 0.006255, 0],
      "yaw_delta_deg": 0, "contact_uv_px": [963.37, 634.29]
    },
    "visibility": "BOTH_TIRES",
    "contact": {
      "state": "MEASURED",
      "definition": "AXLE_MIDPOINT_NORMAL_PROJECTION",
      "point_s_m": [
        0.11,
        3.52,
        0.01
      ],
      "sigma_xyz_m": [
        0.01,
        0.015,
        0.008
      ],
      "ground_source": "LOCAL_FIT",
      "reason": null
    }
  }
}
```

**复算**　原始纳秒用十进制字符串，毫秒由对应原始时刻向下取整。此处 `pair_skew_ms=+5`，从扫末回推至曝光的 `dt_ms=−5`。本例取匀速平移、垂向及角速度为零，原始 1920×1080 画幅无裁剪。按 [Calibration §5.1](vdgs_calibration.md) 复算得上述投影框。若仅核对同一时刻的静态几何，外包框为 [926.92, 563.74, 1000.29, 645.76]，接地点为 [963.37, 634.48]。这两种时刻的结果分列。

* **状态优先级**：`TIMEOUT` > `INPUT_INVALID` > `AMBIGUOUS` > `NO_TARGET` > `PARTIAL` > `OK`。前四种状态下 `track_id`、`aircraft`、`nose_gear` 均置为 `null`。

前四种状态还须清空当前参考点、位置时刻和位置截止，置 `position_valid=false`，速度无效、静止未知，`target_check.valid=false`。独立安全观测保留其自身有效性。`PARTIAL` 按字段有效位处理。算法 `status=OK` 仅描述推理完整性，不构成自动停准。

无新扫描的周期仍携带当前授权实例、写端、场景代、业务修订与 `run_id + seq`。`source` 中的扫描、同步、配对、图像和采样字段置 null，运动补偿标志为 false。无时钟证据时 `clock_valid=false`。不伪造位置、速度或分类。无输入时可查询 `runtime:rejects` 区分拒绝原因，不能将其他扫描的诊断套给本帧。

### 5.5 结果时效与 603 接入映射

| 识别结果 3.0 | Integration / IPC 消费规则 |
|---|---|
| `stream, rev, config, gate, target` | 回显当前 IPC 上下文，stream 为启动代，rev 为正整数状态修订，config 为配置标识，gate 等于 stand_id，target 为 LED-{stand_id}。`run_id + seq` 标识感知源与递增帧。跨配置、旧任务、乱序、同号异值全部拒用 |
| `instance_id, activation_id, writer_id, scene_version, replay_id` | 与监管端、当前批次、采集实例、场景代和运行域交叉验证。缺字段只允许离线诊断，不能从最新指针猜测 |
| `versions` | calibration 对应外参摘要，models 对应算法 bundle_id，taxonomy 对应 PlaneLib，config_hash 对应已验证整包。`models_version` 单列机型目录 |
| `turn_id, arrival_id, departure_id` | 映射至 `task=turnId, arrivalId, dep`。603 缺失编号传空串。自动进港用过站及进港号，撤挡才开离港，纯人工不造进港号 |
| `at=t_ms, expires` | UTC Unix 整数 ms，分别为发布时刻与消息排他截止。`at ≤ now < expires`。PX 200 仅回收缓存。603 的快照另生成 at/expires 并按 contract63 检查，不能延长位置有效期 |
| `position_at_ms, expires_ms` | 原样传 `positionAt`。`expires_ms=position_at_ms+100` 为位置**含端点**截止。同时检查生产、快照组装及消费各时刻距采样均在 [0,100] ms。快照若合并排他截止，整数毫秒下取 `min(快照原截止, expires_ms+1)`，并保留独立位置检查 |
| `position_valid, quality, motion` | 综合复核后给 `positionValid`。603 的 TRACK / SHORT / SLOW 仅接收有限数 `sample=[distance_raw_m,lateral_pilot,approach_speed_mps]`，d>0 且 v≥0，须对应已核验、在位且安全的同一任务。倒退、过期或无效则退出测量态。OVER 单列正数 `over` |

**回放时钟**　上表的 UTC 时标用于在线运行。测试时采样、发布、截止与消费必须使用同一回放时钟，记录时间基准和运行编号。独立计量实际执行耗时，禁止拿宿主机当前时间减历史采样时间。旧协议 `t_ms` 曾表示调度时刻，3.0 的 `at=t_ms` 表示发布时刻。核对 50 ms 周期应使用序号和调度日志，不能要求实际发布时间间隔毫无抖动。

**本例时效复核**　以扫末为 0 ms，识别发布为 +35 ms，快照组装为 +40 ms。位置在 +100 ms 仍有效，+101 ms 起拒用。即使外层消息和核验结果在 +200 ms 才到排他截止，快照也不能继续显示过期位置。下例将快照排他截止收紧到 +101 ms，消费端仍需验算位置年龄。

AVFusion 3.0 不能直接充当 603 主快照。Integration 负责阶段、停因、运行态和整机修订。`adapter-v1` 只读，`allowed=[]`。旧 1.2、2.0 数据缺独立位置龄和核准误差时仅用于离线查看。升级时使用隔离键试读，消费者完成版本校验后再切换生产键。

**适配示例**　下列字段取自第 5.4 节的样本，并假设 IPC 当时已核准同一任务处于距离引导阶段。`sample` 第二项按飞行员视角换算。该片段用于说明映射，其他整机状态必须从 IPC 获取。

该帧没有引起业务修订变化，关联记录使用 `input_rev=output_rev=43`。若在 +101 ms 再次复核，保留同一识别引用，新建无效裁决，不覆盖 +40 ms 的记录。

```json
{
  "version":603, "profile":"adapter-v1", "allowed":[],
  "stream":"ipc-boot7", "gate":"346", "target":"LED-346", "rev":43,
  "config":"cfg-12", "task":"T12", "turnId":"T12", "arrivalId":"A12", "dep":"",
  "phase":"TRACK", "runState":"TRACK", "valid":true,
  "at":1798521680030, "expires":1798521680091,
  "positionAt":1798521679990, "positionValid":true,
  "sample":[3.52,-0.11,1.251], "occupied":true, "verified":true, "safe":true,
  "estop":false, "stopRequired":false, "sensors":false, "remoteUnknown":false,
  "deviceFault":false, "blockedBridge":false, "bridgeUnknown":false
}
```

### 5.6 Integration 的计算与锁存责任

1. **同一有效样本**　`distance_raw_m=p.y−y_stop`，`over_m=max(0,−distance_raw_m)`，`lateral_pilot=−p.x`，`rel_heading_deg=wrap180(aircraft.heading_deg+90.0)`。先按未取整值判定。仅显示时，(0,3] m 以 0.1 m 向上取整，3 m 外以 1 m 向上取整。微偏非零保留方向，箭头与偏离相反，按配置滞回。第 5.4 节示例得到 3.52 m、0 m、−0.11 m 和 +0.2°。
2. **目标锁存**　有效不符立即 G202。距目标 ≤25 m 仍未确认或原核验失效则 G203。记录 `turn_id, arrival_id, track_id, reason, latched_at_ms, evidence_id`。同任务后到 MATCH、重连、轨迹重置或重启均不得解锁。人工核查并终止原任务，再按新任务或人工流程处理。
3. **丢失与时效**　按任务、占用和轨迹保留 `last_valid_distance_m, last_valid_at_ms, in_close_range`。进入最后 2 m 后锁定近距风险，历史值只作保护依据。普通丢失且能独立证明安全距离才允许 G212 WAIT LOST。近距丢失 G213，不可确认安全位置或超龄 G215。横偏超过核准通道或最后 2 m 绝对值 >0.50 m 触发 G214。G205/G216 仅在可安全等待时 WAIT，跟踪恢复须同一目标、核验、位置与安全检查连续正常 1 s，已有锁定保持。
4. **速度与停准**　G206/G207 采用 Load Scene 第 3.4 节参数。未到停准范围提前停住按 G204，保留有效引导。到停止提示位置或到线、越线运动中先 STOP。停稳且核准上界有效时 `T=0.50−static_error_upper_m`。`over_m≥T` 为 G210 TOO FAR。`0<over_m<T` 按 G209 另核停准，只有 `−post_line_m ≤ d ≤ pre_line_m`、`abs(lateral_pilot) ≤ lateral_tol_m`、误差合成合格、当前核验有效、自动任务及安全条件全部满足才可 OK。其他不合格按 G211 或适用停因保持 STOP。停后再动立即撤销当前结论。
5. **独立停止优先**　G201、G213～G215 或其他立即停止要求只显示 STOP，覆盖 ID FAIL、WAIT、SLOW 和停准结果。保留所有停因与解除记录。Integration 在每次消费和到期时主动复查，不能等下一帧才撤下失效信息。

---

### 5.7 Trial29 隔离预览补充约定（2026-12-29）

§5.1 的生产放行条件与 §4.5 的质量要求保持不变。原文未定义未核准候选的离线联调路径，且 10 Hz 完整扫描与 20 Hz 发布节拍不同。本节只适用于本轮 TEST 回放，不能据此激活自动引导。

1. **授权与输入**　仅在 wellocean 上由 `Trial29/infer.sh D` 调用。D 是调度器指定的绝对路径。核对 `case.json`、`load.ready.json`、未批准的标定候选、实例租约和场景代。测试实例限本机 16379、DB 0，P 和 R 按 §5.1 双层回放编号构成。不能回退生产、旧回放文件或真值。识别不读计划文件，任务字段仅作结果关联，不提供给模型。未核准运行不发布自动支持子型号。
2. **逐扫描握手**　Load Scene 冻结 SHM v2 当前槽，通过 P 下的 `trial:frame` 发布同步序号。识别核对同步槽和载荷槽，按扫末的原始纳秒时刻分配 50 ms 时间段。先提交本次扫描前的空周期，再提交扫描所在周期。识别在写入结果并完成本地记录后才回写 `trial:ack`，以同步序号确认。EOF 时补齐回放窗口剩余空周期并对账。重复或跨代扫描不得刷新证据。等待和计算期间回放虚拟时间冻结，耗时另记 `processing_ms`。该测试不证明实时性能。
3. **结果边界**　每条结果均为 3.0 回放包，保留实例、采集写端、场景与任务身份，`preview_only=true`、`approved=false`。保持新 S 系。可报告实测接地点、机型和航向，但缺核准凭证时 `position_valid=false`，正式引导参考点、位置时刻、误差上界、速度及停稳判据为空，`target_check.valid=false`。无独立安全源时保持未知。没有新扫描的 50 ms 周期按 §5.4 填无效状态，不能重用上帧。
4. **运动观测**　附加的 `preview.motion` 只用于工程显示。对同轨迹、同一标定的连续实测双胎接地点按独立扫末时刻估计新 S 系平面速度，接近速度取负 Y 分量。首个点、跨轨、实测中断、时间异常或不充分时置空。10 Hz 输入之间的正常空周期不增加样本。预览量不得作为 603 有效输入或用于判停。未核准外参的试算投影与正式投影分开，保留原图畸变和曝光时间依据。
5. **落盘及失败处理**　按 §5.1 核对测试授权、场景和游标，同批发布 Stream、最新值和游标。D 下的 `results.jsonl` 保存同字节 JSON，每行一个周期。失败不封存为成功，缺帧、租约过期、摘要冲突或槽撕裂均须显式报告。复测使用新的回放上下文。该路径不训练、不签发标定或验证凭证，不产生放行结论。

## 6. 训练管线与验收测试设计

### 6.1 工程目录与模型组合清单

沿用三一级目录结构，本地源码与 wellocean 的工程根目录对应（现有路径为 `/data/AVFusion~/`，末尾波浪号为目录名的一部分，部署时以核准配置为准）：
* `算法/PlaneLib/`：厂家尺寸库 `catalog.json` 与独立资产真值 `mesh_truth.json`。
* `算法/Model/`：四项独立训练工程（`Centerpoint/整机`、`Centerpoint/鼻轮`、`YOLO/飞机检测`、`YOLO/机型分类`）及派生标签。
* `算法/ModelResult/`：版本化导出权重与 `<bundle_id>.json` 组合清单（推理与测试只读）。
* `测试验证/`：用例清单、评估器、冻结验收配置与 `<run_id>` 结果目录。
* `管理/`：离线结果管理与人工复核页。

### 6.2 数据隔离与四项独立训练

* **跨批次训练覆盖**　每轮训练都要尽可能多地使用所有机场、所有生成批次中已验收且未标为测试的可用架次。先读取 MQ 总索引、各机场和批次索引、实时验收记录及项目划分，逐批取并集。单批 train.txt 只约束对应批次，不能据此漏掉北京等其他批次。排除测试、盲测、同源副本和设计明确隔离的数据，跨批次按完整架次查重。旧验证样本转入训练后失去独立验证资格。按任务核验标签，缺一种模态不应丢弃其他可用监督。冻结带摘要的清单，逐批列出总数、入训数、排除数及原因。新增验收数据进入下一版本，禁止静默改动运行中的清单。

* **ZHEC 346 全量隔离红线**：按 `airport_id + stand_id` 联合过滤，ZHEC 346 全部批次、编号及派生数据**严禁**参与训练、预训练、微调、归一化统计、阈值校准或检查点选择，仅用于冻结后的独立验收与展示。
* **Blender 派生标签**：从原始场景独立提取整机框、机鼻锚点、同轴轮胎框、道面法向与轮轴接地投影真值，保存源文件哈希与逐字段有效掩码；推理环境严禁挂载 GT。
* **四项分开训练（适配 wellocean 单卡 RTX 4060 8 GB）**：依次执行整机 CenterPoint、局部鼻轮 CenterPoint（使用跨折预测窗而非真值窗防分布偏移）、YOLO26 飞机检测、YOLO26 机型分类，按 `train_id` 留痕并组合为 `<bundle_id>.json`。

### 6.3 独立验收指标与 `Load Scene` 联调回放

* **统一通过 `Load Scene` 回放**：评测时启动 `Load Scene`（`mode=test`）按原帧率或受控时钟向 SHM 回放离线用例，`AVFusion` 消费 SHM 并按 20 Hz 输出识别结果或无效状态（90 秒完整用例预期 `1,800` 行，步长 `50 ms`），同时落盘 `*_results.jsonl` 与写入测试前缀 Redis。以下统计按运行和机位分开，关联键为 `run_id + seq`。

**计数与时钟**　90 秒回放窗口按 1,800 个连续 50 ms 时段计数，包含无效状态。落在周期边界的扫描按 §3.1.1 归属。每条记录都带有结果序号，未触发新量测的空周期不伪造扫描号。以虚拟时钟检查重放一致性，生产性能另用目标硬件的真实时间测量。

| 计数 | 统计方法 | 90 秒判读 |
|---|---|---|
| 发布周期数 | JSONL、测试 Stream 分别核对序号、缺失、重复、乱序及同序号内容差异 | 期望各 1,800 条，双写按同一条业务结果统计 |
| 独立扫描数 | 分别统计输入和实际使用的不重复完整雷达扫描，列出失锁、丢失和超时 | 完整 10 Hz 录制最多提供 900 次，不能作为 20 Hz 独立量测验收 |
| 有效位置数 | 分开统计 `MEASURED`、`position_valid=true` 和最终消费时仍有效的独立样本数 | 同一扫描最多计一次。分别除以有效回放时长得到 Hz，报告全周期覆盖率与最长断档 |
| 连续可用性 | 对相邻有效样本检查采样间隔、后一帧端到端延迟和时钟不确定度之和 | 每个超限区间均计入断档，另查首帧、末帧和停更后的撤销时刻 |

未达到 20 Hz 的历史样本可用于时序、缺测和降级测试。独立 20 Hz 验收须使用已核实转速和原始时间戳的 20 Hz 扫描。禁止插值、重放同一扫描、复制上一帧或快放 10 Hz 录像代替。记录采集频率、硬件、驱动、推理后端、精度模式、并发机位数、启动预热和运行时长。分开报告首次调用及稳态性能。

* **核心验收红线**：
  * **鼻轮接地点 5 cm 精度**：在统一新 S 系下，对每个可评且正确关联的有效周期，要求 $|\Delta x_S| \le 0.05\text{ m}$ 且 $|\Delta y_S| \le 0.05\text{ m}$；始终使用未取整值，等于 0.05 m 可通过该轴，任一轴超过即记超限。按轴报告最大绝对误差、P95、超限次数与首个超限序号，另报有效率、最长连续无效时长与错锁架次。禁止用均值或 P95 替代逐周期要求。
  * **机型与 `target_check`**：分别统计子型号/机型 Top-1、宏平均 F1、错误确认率、库外拒识率，以及 `MISMATCH_BY_CONTOUR` 提前排除的准确率与误报率。
  * **航向与时序**：环绕角差 $|\text{wrap180}(\psi_{\text{pred}} - \psi_{\text{gt}})|$（验证 $\pm 180^\circ$ 与 $-90^\circ$ 附近无跳变）、20 Hz 端到端延迟 P50/P95/P99、最大值、超时率及超时连续长度。按 §3.1 分段记录，分别验证端到端与识别发布。

**验收前冻结**　按独立架次冻结评价区间、有效率下限、最大连续断档、错误确认和误排上限、时延统计判据及适用范围。先封存预测，评估器再对齐同一时刻、同一参考点、同一 S 系的独立真值。可评周期按真值与评价区间确定，不能因算法未检出、错锁或自报低质量缩小覆盖率分母。所有正确关联的有效接地点均参与 5 cm 复核，不因引导位置无效而跳过已有量测。没有真值的记录只报告可用性与现象。缺少必要门限、独立证据或有效样本时标为未验证，不能判通过。

**分阶段验证**　先复核类别覆盖与缺类拒识，再用不同角度、单翼、缺尾、近距遮挡等条件检查真类保留和误排，最后用未参与调参的多机型架次做端到端回放。按距离段报告首次可靠确认位置、进入 25 m 前确认率、系列回退率及 UNKNOWN 比例。分别统计按帧和按架次的轮廓误排，误排记录必须可由原始量测和版本重算。测试环境只消费隔离前缀，禁止未经核准的场景激活生产。

### 6.4 集成边界回放

下表为预期结果，非实测报告。每条保存输入帧号、时间、配置摘要、轨迹、原值、失效原因和 Integration 判定。

| 输入 | 预期 |
|---|---|
| 旧系点 (3.52, −0.11, 0.01)，航向 −179.8° | 新系点 (0.11, 3.52, 0.01)，航向 −89.8°。往返投影像素一致 |
| 10 Hz 原始扫描，20 Hz 调度，重复读同一槽 | 每个扫描至多量测一次，空周期不给新测点、不增长三帧计数。90 秒发布 1,800 行仍不能判 20 Hz 量测通过 |
| 扫末与曝光差 35.000 / 35.001 ms，配置上限为 35 ms | 前者可配对，后者清空视觉证据。无核准单雷达能力时位置无效 |
| 同步索引已取出，异步拷贝完成前槽被覆盖 | 拒用该槽，不凭单次偶数 Seqlock 放行 |
| 视觉分类分支迟到，或 Redis 提交失败 | 撤销迟到证据，不补发旧量测。记录提交失败及缺口，区分计算超时与未送达 |
| B777-300ER、A350-1000、A340-600 同时存活，使用现有 avf-002 | A350-1000 缺少视觉权重，保留全部候选，禁用候选内视觉确认。模板证据也不足时回退系列或 UNKNOWN |
| 预期库外 / 库内未验证 / 仅确认预期所属系列 | 分别为 TARGET_OUT_OF_LIB / UNSUPPORTED_SUBTYPE / PENDING，均不自动通过 |
| 仅凭候选缺项、遮挡或借用图纸尺寸，或下界减误差恰等于标称上限 | 均不得产生 MISMATCH_BY_CONTOUR。明确超界时检查独立扫描、有效期、预算和证据 ID |
| 分轴绝对误差 0.050 / 0.051 m，或量测存在但误差报告过期 | 前者达到单轴限值，后者超限。报告过期时禁止使用该位置引导 |
| 未接入区域检测器、观测到期、双路转发同一证据或来源冲突 | 未知不作清空，同源证据只计一次，冲突保留停止要求并报告 |
| 位置龄 99 / 100 / 101 ms，重复刷新快照，缓存仍在 | 仅前两项通过龄值检查，101 ms 触发 G215，未来采样也无效 |
| 25.01 m 未确认 → 25.00 m 未确认 → 24.9 m MATCH | 25.00 m 锁存 G203。后到 MATCH 不解锁。另测轮廓明确不符立即 G202 |
| 2.00 m 丢失，或 0.04 m 处横偏 ±0.49 / ±0.50 / ±0.51 m | 丢失 G213。横偏仅最后一档单独触发 G214，速度为零也一样 |
| 10 / 20 / 25 m 分别达到 2 / 3 / 4 m/s，随后等于限值减 0.1 | 达到即 SLOW，等于解除阈值不计时，严格更低才计时，换段重计 |
| 3.001 / 3.000 / 0.004 / 0 m | 显示 4 / 3.0 / 0.1 m，到线退出测量态，不能用取整值判到线 |
| 演示 T=0.40 m，居中且其余条件合格，停稳后越线 0.25 / 0.30 / 0.39 / 0.40 / 0.50 m | 依次为 OK、STOP、STOP、TOO FAR、TOO FAR。运动中越线均 STOP |
| 单胎、静止后再动、仅有系列、误差报告失效、无目标但机位仍占用 | 接地点空、撤销停准、不得 MATCH、禁止使用位置、禁止清空，分别记录证据 |
| 两回放与生产并行，先收到 EOF、后消费末索引 | 独立前缀和授权，排空后回报 drained。缺尾帧报告 INCOMPLETE，禁止跨域读写 |
| 同代批准与配置通知倒序，旧实例仍尝试提交 | 只重挂一次。旧实例无法刷新 latest、追加流或重置游标 |
| 相同运行和序号重试，或提交响应丢失 | 核对游标与原文摘要，最多一条业务结果。冲突拒用，不刷新 TTL |
| 346 样例的发布龄、原图框和修订 | 分类年龄 35 ms，核验引用对应分类证据。曝光补偿后接地点位于框内。识别与 603 均引用 43 |

---

## 7. 管理平面设计（`管理/index.html`）

管理页作为只读复核入口，访问 wellocean 评估结果与获准媒体，不直连生产 Redis、不修改预测或自动评分，人工意见独立保存至 `管理/复核记录/<run_id>/`。

* **运行列表**：按模型组合 `bundle_id`、机场机位、有效率、双轴最大绝对误差与超限次数、接地点 P95、错误确认与总判定筛选对比。
* **同步回放（20 Hz / $\pm 50\text{ ms}$ 单步）**：同屏联动展示原始视频（叠加 2D 框与鼻轮投影）、新 S 系点云俯视图（标出原点 $O$、$+Y$ 朝外轴、$+X$ 向右轴与航向箭头）、鼻轮局部放大、以及 `target_check` 状态与误差曲线（缺测处断开）。
* **版本对比与问题清单**：固定相同输入与标定基准，逐时刻对比基线 A 与候选 B；点击异常事件直接定位峰值帧并归类（算法/真值/输入问题）。
