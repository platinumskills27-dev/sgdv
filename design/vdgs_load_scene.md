# VDGS `Load Scene` 模块设计与对外接口文档

> **集成评审稿 · PRD V1.1.5**　依据接口缺口清单与架构图修订，产品规则按《VDGS 引导屏及控制面板》V1.1.5 第 3～6 章核对。新增键、版本号与接口为设计提案。三篇采用同一组合示例，ZHEC/346、几何、编号与误差数值仅作联调，不能用作现场配置或验收凭证。

**场景接口 2.0**　本文定义目标接口。任务回执、联合提交、识别实例存活校验、SHM v2 索引扩展和隔离命名均为本轮提案，需按 §7.2 与对端共同确认。现有 SHM v1、START/STOP 和场景 1.0 客户端不能直接接入。

**接口修订 2 · 2026-12-29**　本文定义模块行为与对外报文。键名、访问权限、原子写入、查询及保留策略见 [Redis 数据库设计 V1.1](vdgs_redis.md)。以下为联调设计，尚需对端实现与验证。

本次修订统一外参提交入口、任务修订顺序和回放命名。以 §3.5 作为整包切换的唯一入口，以 §5.3 作为业务投影的写入依据。

| 联调问题 | 设计结论 | 对照章节 |
|---|---|---|
| 谁决定任务生效 | Integration 裁决，Load Scene 仅投影已提交快照 | §1.4、§5.3 |
| 哪一套配置可用 | 固定模板和整包版本，外参批准与独立整机验证分离 | §3.3～3.5 |
| 哪次测量可用 | 以完整雷达扫末配对，消费时重新检查位置龄 | §2.3、§4.3～4.5 |
| 回放写到哪里 | 单次运行独立数据域，禁止接入生产执行端 | §5.6 |
| 如何验证 | 逐项记录输入、版本、时间与期望输出 | §7 |

* **模块名称**：`Load Scene`
* **开发语言与环境**：Linux + Python（非 ROS，底层高速采集采用 C++/SDK 绑定 + POSIX SHM）
* **核心目标**：统一接入 VDGS 静态场景配置（机场/机位号、S 系停位线、机型映射、VDGS 识别组件初始内外参）、动态机型指令（对接 AODB/ACDM）与多源传感器数据（30 Hz 视频、禾赛 OT-128 点云，预留红外与毫米波雷达），在模块内完成时间戳同步后通过一写多读（SPMC）共享内存以 `< 10 ms` 延迟分发给下游 `Recognize` 等进程，统一回放与实时读取方式，显式隔离测试数据与生产控制。

## 1. 模块定位与总体架构

### 1.1 职责边界

* **负责**：
  * 静态配置从本地数据目录导入并写入 Redis（本地文件解析逻辑预留抽象接口），向 `Calibration` 提供机位号、机位线、机型及 VDGS 识别组件初始内外参。
  * 复核人工审批、逐线报告和冻结候选，取得 Integration 的一次性许可后独占写入 `calib:active`、配置批次与场景代。登记独立验证方签发的整机凭证，批准外参与整机放行分开。
  * 接入 AODB/ACDM 计划、保障数据与任务请求。仅按 Integration 的已提交事件更新任务投影，拒绝用计划覆盖已激活机型。
  * 支持 **测试模式**（按原帧率回放离线视频/点云文件并写入 SHM，播完结束并通知下游）与 **Run Time 模式**（接入真实视频流与禾赛 OT-128 实时点云流）。
  * 核验采集时基和扫描完整性，发布配对索引及设备事实。无效输入显式标记，禁止补造测量。
  * 通过 SPMC 无锁共享内存向多个下游进程实时分发视频帧、点云帧及同步索引。
* **不负责**：
  * VDGS 扫描单元到 S 系的外参解算由 Calibration 完成。审核人负责逐线复核和批准，Load Scene 不替代审核人判断。
  * TR（真值）比对评估逻辑（由下游评估模块完成）。
  * 目标检测与跟踪由 Recognize 负责。Integration 独占任务裁决、停位线冻结、安全联锁、停准结论和引导屏决策。

### 1.2 统一坐标系基准（S 系 3D 坐标系）

本模块所有静态几何配置均遵循全系统统一的 **S 系右手笛卡尔坐标系**（与 `Calibration`、`Recognize`、`Integration` 保持严格一致）：

* **原点** $O$：机位中心线与**第一条（靠航站楼/VDGS 侧）停位线**的交点。
* $+Y$ **轴**：沿机位中心线**远离航站楼（指向机坪/来机方向）**。
* $+X$ **轴**：位于机坪平面内，站在原点面向 $+Y$ 时的**右侧**（与第一条停位线平行）。
* $+Z$ **轴**：垂直于机坪地面**向上**，满足 $\hat{x} \times \hat{y} = \hat{z}$。
* **单位约定**：长度单位为**米（m）**，角度单位为**度（deg）**。

### 1.3 逻辑架构与数据流

```text
模板、设备 → Load Scene → 冻结输入 → Calibration → 不可变候选
审核端 → cmd.calib_approve → Load Scene ← 一次性许可 ← Integration
独立验证方 → 验证报告 → Load Scene → 生效整包、批准外参、验证状态 → Recognize

AODB / ACDM / 调度台 → Load Scene ── evt.task_requested ──→ Integration
                         ↑                                      │
                         └──────── evt.task_committed ───────────┘
                         └→ Redis 任务投影与待发事件 → 消费者

回放源 / 实时源 → 视频与雷达适配器 → 时间校验与配对 → SHM v2 → 只读消费者
```

Integration 通过 `evt.task_committed` 回传权威任务状态。Load Scene 按机位、已确认的 IPC 启动代 `stream` 和修订 `rev` 排序，按 `turn_id` 核对业务归属。任务 ID 不用于比较先后。`READY` 仅表明配置可读与采集资源可用，业务启动还需整机验证和自检。

### 1.4 运行状态机

| 状态 | 触发条件 | 核心行为 | 下一状态 |
| :--- | :--- | :--- | :--- |
| `INIT` | 进程启动 | 校验启动参数（`mode=test` 或 `mode=runtime`）、连接 Redis/MQ、分配 POSIX SHM | `LOADING_CONFIG` |
| `LOADING_CONFIG` | 初始化完成 | 校验候选包或恢复已有指针，按 §3.5 发布。重启先对账，再更新 SHM 元数据 | `READY` / `ERROR` |
| `READY` | 配置、SHM 与监听入口就绪 | 启动接入器并广播 `evt.scene_ready`，通道健康和引导许可另判 | `RUNNING` |
| `RUNNING` | 传感器首帧到达 | 按模式持续采集/回放、时间同步、写入 SHM。接收已提交的任务变更 | `SWITCHING` / `FINISHED` / `DEGRADED` |
| `SWITCHING` | 已提交的识别上下文改变 | 依 §5.3 更新投影和场景代，保留占用及停因。切换不得清除断流状态 | `RUNNING` / `DEGRADED` |
| `DEGRADED` | 某路传感器断流/超时 | 维持主链路运行，记录断流标记，通过 MQ 上报 `evt.sensor_health` 并后台重连 | `RUNNING` / `ERROR` |
| `FINISHED` | **仅测试模式**文件播完 | 按 §5.6 提交末索引、通知、等待读端收尾再释放资源 | 退出 |

采集状态与业务状态分开维护。`ERROR` 表示资源分配、核心配置解析或一致性恢复失败，停止发布可用测量并留存诊断。依赖尚未验证时，允许离线标定和受隔离的采集检查，禁止自动引导。重启不得直接把旧任务改写为 IDLE，恢复按 §5.3 执行。

## 2. 多源时间同步与低延迟设计（`< 10 ms`）

### 2.1 异频传感器同步策略（30 Hz 视频 vs 禾赛 OT-128）

禾赛 OT-128 为 128 线 360° 机械旋转雷达，标准扫描频率为 **10 Hz 或 20 Hz**（单回波点频 345.6 万点/秒，10 Hz 约 34.56 万点/帧，20 Hz 约 17.28 万点/帧。双回波翻倍），支持 PTP (IEEE 802.1AS) 微秒级硬件授时。其频率与 30 Hz 视频流不同步，设计采用“分通道独立缓冲 + 主时钟软同步索引（SyncFrame）”策略：

1. **统一时间基**：所有传感器帧进入同步器时统一转换为 `int64` 纳秒级 Unix Epoch 时间戳（`timestamp_ns`）。Run Time 模式依赖 PTP/NTP 硬件对齐。测试模式直接读取离线录制包内原始采集时间戳。
2. **双模式同步触发（可配置）**：
   * **30 Hz 主频驱动（视频预览或回放）**：以主相机（Video，30 Hz，33.3 ms/帧）到达为节拍，从 Lidar 环形缓冲中检索 $|t_{\text{lidar}} - t_{\text{video}}| \le \text{sync\_tolerance\_ms}$（式中两个时间取毫秒，雷达使用扫末，引导上限 35 ms）的**最近邻有效帧**，组装一个轻量级 `SyncFrame` 索引槽写入同步索引区。
   * **Lidar 基准驱动（实时引导）**：当下游以 3D 融合为主频时，以 OT-128 成帧时刻（10/20 Hz）为触发点，向 Video 缓冲回溯匹配时间差最小的一帧。仅匹配已提交帧，绝对时差超过 `min(sync_tolerance_ms, 35 ms)` 时清除视频有效位，不等待未来帧。
3. **测试模式原帧率回放**：维护全局回放虚拟时钟 $T_{\text{play}} = T_{\text{data\_start}} + (T_{\text{wall\_now}} - T_{\text{wall\_start}})$，严格按录制时间戳节奏推送各路数据。按扫末调度完整点云，视频按曝光时刻调度。同刻先提交辅通道。所有启用流结束后按 §5.6 收尾。

**引导位置的计时起点**　Lidar 槽头 `timestamp_ns` 为扫首，`frame_id` 为 `lidar_scan_id`。完整扫描的扫末取 `timestamp_ns + 1000 × max(time_offset_us)`，在 ROI 过滤前求值。SHM 协议 v2 在 Lidar 槽头偏移 56 写入该值。视频取曝光采样时刻，配对以扫末为基准。驱动必须核实时间源、完整性及偏移方向。丢包、失锁、时间倒退或扫末不可证时清除有效位，禁止用提交时刻补值。

**100 ms 是消费时的上限**　实时引导候选配置为 20 Hz，须回读实际转速并验证。10 Hz 整圈可回放或离线标定，连续引导在两次新样本间还需支付处理延迟，不能靠重复发布满足时效。每次新扫末唤醒识别，分别记录扫末到 SHM、排队、推理、传输、决策和下次有效样本间隔。在持续显示时核对“样本间隔 + 下一帧端到端延迟 + 时钟不确定度”最坏值 ≤100 ms。20 Hz 若间隔正好 50 ms，其余合计最多 50 ms。超限时撤下测量并由 Integration 按 G215 处置。

### 2.2 Python 环境下 `< 10 ms` 延迟保障

* **禁止纯 Python 解包点云**：OT-128 在 10 Hz/20 Hz 下每秒产生 345 万~691 万点，纯 Python 解析 UDP 报文会导致单核打满且延迟飙升。**强制要求**：Lidar 采集层封装禾赛 C++ SDK（通过 `pybind11` 或 `ctypes`）在底层完成组帧并直接输出连续内存块（NumPy buffer），视频解码优先使用硬件解码（NVDEC / GStreamer / PyAV 零拷贝）。
* **无锁提交与只读视图**：采用 `multiprocessing.shared_memory`（映射 `/dev/shm`）+ **SPMC 无锁 Ring Buffer + Seqlock**，避免跨进程锁竞争与序列化开销。写入 1080p 图像（~6 MB）+ OT-128 单回波点云（~8.4 MB）的纯内存拷贝耗时预算 **1～2 ms**，提交延迟目标 **3～6 ms**，须用现场数据验证。
* **控制面与数据面解耦**：高频帧就绪**不走外部 MQ**，通过 SHM 全局头部的原子序列号递增 + 可选本地 Unix Domain Socket / POSIX Semaphore 轻量唤醒。低频状态与指令走 MQ。

### 2.3 引导时序预算与失效条件

生产引导按新扫描触发。同一有效扫描只触发一次，预览刷新、定时重发和推理重试均不增加有效扫描数。`scan_hz` 配置只表示期望值，启动和重连后重新取得硬件回读及扫描间隔证据。20 Hz 是待实测的候选工作点，10 Hz 整圈不满足连续显示的正延迟余量。

设 `sᵢ` 为第 i 个有效扫末，`cᵢ` 为对应结果在消费端生效的时刻（决策与显示分别核算），`u` 为本次跨时钟误差上界。相邻有效测量间持续使用上帧需满足 `(sᵢ₊₁ − sᵢ) + (cᵢ₊₁ − sᵢ₊₁) + u ≤ 100 ms`。丢帧按实际间隔计算。每次使用时还须单独检查当前测量，不能等下一帧到达才判过期。

| 连续引导试算项 | 分配 | 取时点 |
|---|---:|---|
| 相邻有效扫末间隔 | 50 ms | 使用实测间隔，含扫描抖动 |
| Load Scene 与 Recognize 输入 | 4 ms | 扫末至预处理完成，含成帧尾延迟、配对、SHM 提交与取数、排队 |
| Recognize 计算及提交 | 38 ms | 并行分支取较慢者 22 ms，关联分类 6 ms，后处理 4 ms，Redis 事务与余量 6 ms |
| 下游及计时误差 | 8 ms | 传输、决策、显示及跨时钟误差上界，误差未知时不能以零代替 |

按 [Recognize §3.1.2](vdgs_avfusion_recognize.md) 的试算，扫末到识别结果提交共 42 ms，连续显示共占用 `50 + 42 + 8 = 100 ms`。若有效扫末间隔增至 55 ms，其他条件不变，扫末到提交只剩 37 ms。各阶段只计算一次，并行部分按关键路径计。

**待联合实测**　§2.2 的本地提交指标 `<10 ms` 仅覆盖已组帧数据进入发布队列至同步序号可见。即使达到 3～6 ms 的本地目标，也可能超过上述 4 ms 共享预算。联调须按机位、场景代和扫描号串联扫末、索引可见、预处理完成、结果提交和消费时间，记录最大值、P99、超限次数和最长断档。超限按实际位置龄处理，不能通过刷新时间戳或放宽时效补足预算。

位置时间按 `position_at_ms=floor(scan_end_ns/10⁶)` 传递，`expires_ms=position_at_ms+100` 含端点。消费侧每次核对 `0 ≤ now_ms − position_at_ms ≤ 100`，同时满足误差上界和消息自身的排他截止。未来时间、时钟不可证或超龄时立刻使测量失效，Integration 按 G215 处置。通信与硬件故障独立记录。回放使用同一虚拟时钟计算位置龄，另记录真实计算耗时。

## 3. 对外接口文档（一）：Redis 配置规范

下表生产模板中 `ctx={airport_code}:{stand_id}`。未写前缀的键在当前机位域解析。生产机位前缀 `P=vdgs:scene:ZHEC:346:`，测试机位前缀 `P=vdgs:test:replay-001:scene:ZHEC:346:`。生产识别前缀 `R=P + recognize:`，测试识别前缀 `R=P + recognize:test:replay-001:`。测试的内外两处编号均为调度器授权的 `replay_id`。禁止从消息自报的编号改选实例，禁止回退生产键。表中花括号为替换符，实际键名不带花括号。 字符串与 Hash 值使用 UTF-8 JSON，事件存入 Stream。完整键字典见 [Redis §3～4](vdgs_redis.md)。

### 3.1 Key 总览表

| Redis Key | 类型 | 写入方 | 说明 |
| :--- | :--- | :--- | :--- |
| `vdgs:scene:active` | String | `Load Scene` | 单机位部署的发现提示，如 `ZHEC:346`。多机位按显式绑定寻址，不依据全局指针切换任务 |
| `vdgs:scene:{ctx}:static:base` | String (JSON) | `Load Scene` | 机场编码、机位号、S 系坐标系基准 |
| `vdgs:scene:{ctx}:static:stop_lines` | Hash | `Load Scene` | Field 为 `stop_line_id`，Value 为 S 系停位线几何及适配机型 JSON |
| `vdgs:scene:{ctx}:static:aircraft_map` | Hash | `Load Scene` | Field 为规范子型号（如 `B777-300ER`），Value 为绑定的 `stop_line_id` 及机型尺寸参数 |
| `vdgs:scene:{ctx}:static:calibration` | Hash | `Load Scene` | Field 为 `sensor_id`，Value 为相机内参、组件相对外参 `T_camera_from_lidar` 及初始标称 S 系外参 |
| `vdgs:scene:{ctx}:static:connections` | Hash | `Load Scene` | （Optional）Field 为 `sensor_id`，Value 为 Run Time 连接参数（初始可为空） |
| `vdgs:scene:{ctx}:dynamic:current` | String (JSON) | `Load Scene` | 当前机型、激活停位线、任务 ID、单调递增 `scene_version` |
| `vdgs:scene:{ctx}:runtime:shm_meta` | String (JSON) | `Load Scene` | 各通道 SHM 名称、槽位数、单槽字节大小、图像/点云格式说明 |
| `vdgs:scene:{ctx}:calib:active` | String (JSON) | **仅 Load Scene** | 依据审核人的确认写入批准副本。识别端复核整机凭证后使用 |

| 机位内相对键 | 类型 | 责任与用途 |
|---|---|---|
| `static:manifest`、`static:policy` | JSON、Hash | Load Scene 发布许可及版本清单，策略按 `policy_id` 索引 |
| `config:bundle:{config_version}`、`config:active` | JSON | Load Scene 暂存不可变整包和当前版本指针 |
| `validation:current` | JSON | Load Scene 复核独立验证记录后登记。联合切换只允许失效 |
| `dynamic:service` | JSON | Load Scene 保存计划、保障事实、来源和时效 |
| `R + capabilities`、`runtime:recognizer` | String | 识别端发布能力，监管端发布授权实例。Load Scene 只读，两者须匹配 |
| `runtime:outbox` | Redis Stream | 与本地状态变更同事务登记待发消息，按 §5.1 重试 |
| `calib:candidate:{calib_version}`、`calib:latest` | String | Calibration 写。Load Scene 按版本读冻结候选，latest 仅供发现 |
| `calib:review:{review_id}`、`config:activation:{activation_id}` | String | Load Scene 保存审核引用与生效批次，按版本保留 |
| `validation:report:{activation_id}:{report_id}` | String | Load Scene 保存验证方报告及核对结论，不覆盖历史报告 |
| `switch:permit:{request_id}` | String | Integration 签发，Load Scene 的受控提交入口仅能校验并消费一次 |
| `scene:epoch:{scene_version}`、`task:revision:{stream}:{rev}` | String | Load Scene 冻结采集上下文与 IPC 业务快照，分别按代和修订查询 |
| `request:{source}:{request_id}` | String | Load Scene 保存请求摘要、处理状态与结果引用，重试复用 |
| `runtime:health:{sensor_id}`、`runtime:rejects` | String、Stream | Load Scene 保存设备最近事实与拒绝的原始扫描记录 |

### 3.2 核心数据 Schema 定义

#### 1) 基础场景信息 `static:base`

```json
{
  "schema_version": "2.0",
  "airport_code": "ZHEC",
  "stand_id": "346",
  "coord_frame": "S",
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
  "run_mode": "runtime",
  "updated_at_ms": 1798436800000
}
```

#### 2) 停位线 `static:stop_lines`

本机位 S1 是固定原点。更换任务目标线不会平移 S 系。下例列出两个 Hash 字段，坐标按米。`template_y_m` 为模板停位值，`stop_point_xyz` 为批准的同参考点目标。中心线、停位线及有效捕获区随配置发布，捕获距离以各自目标点为基准。

```json
{
  "S1": {
    "stop_line_id": "S1", "frame_id": "S", "template_y_m": 0.0,
    "centerline": {"start_xyz": [0,0,0], "end_xyz": [0,100,0]},
    "stop_point_xyz": [0,0,0],
    "stop_bar_segment": {"left_xyz": [-3,0,0], "right_xyz": [3,0,0]},
    "capture_zone_polygon_xy": [[-18,80],[18,80],[18,0],[-18,0]],
    "adapted_aircrafts": ["B777-300ER"]
  },
  "S2": {
    "stop_line_id": "S2", "frame_id": "S", "template_y_m": 12.5,
    "centerline": {"start_xyz": [0,0,0], "end_xyz": [0,100,0]},
    "stop_point_xyz": [0,12.5,0],
    "stop_bar_segment": {"left_xyz": [-3,12.5,0], "right_xyz": [3,12.5,0]},
    "capture_zone_polygon_xy": [[-18,92.5],[18,92.5],[18,12.5],[-18,12.5]],
    "adapted_aircrafts": ["A320neo"]
  }
}
```

#### 3) 机型与参考点 `static:aircraft_map`

```json
{
  "aircraft_type": "B777-300ER",
  "stop_line_id": "S1",
  "policy_id": "B777-300ER@S1",
  "reference_id": "NLG_CONTACT",
  "offset_body_m": [0,0,0],
  "nose_wheel_to_nose_m": 5.89,
  "wingspan_m": 64.8,
  "length_m": 73.86
}
```

可另存 `icao_code`、`engine_span_m`。机型尺寸不能替代参考点换算。若核准使用机鼻等其他参考点，必须配套同基准的目标点、机体系偏移及误差证明，见 [Calibration 第 2.2 节](vdgs_calibration.md)。

#### 4) 传感器初始内外参 `static:calibration`（Hash Value 示例，供 `Calibration` 读取）

所有 $4 \times 4$ 变换矩阵均采用齐次列向量、行存储、左乘约定（$p_A = T_{A\_\text{from}\_B} \cdot p_B$）。

* **Field = `cam_front_0`**（相机内参及相对外参）：

```json
{
  "sensor_id": "cam_front_0",
  "sensor_type": "video",
  "resolution": [1920, 1080],
  "fps": 30,
  "pixel_convention": "pixel_center_0_0",
  "distortion_model": "plumb_bob",
  "intrinsic_k": [
    [1420.5, 0.0, 960.0],
    [0.0, 1420.5, 540.0],
    [0.0, 0.0, 1.0]
  ],
  "distortion_d": [-0.12, 0.04, 0.0001, -0.0002, 0.0],
  "T_camera_from_lidar": [
    [-1, 0, 0, -0.05],
    [0, 0.28, -0.96, -0.1392],
    [0, -0.96, -0.28, -0.1656],
    [0, 0, 0, 1]
  ],
  "T_S_from_camera_init": null
}
```

* **Field = `lidar_ot128_0`**（激光雷达安装参数与初始 S 系外参）：

```json
{
  "sensor_id": "lidar_ot128_0",
  "sensor_type": "lidar",
  "model": "HESAI_OT128",
  "return_mode": "single",
  "scan_hz": 20,
  "nominal_mount_height_m": 6.0,
  "T_S_from_lidar_init": null,
  "roi_filter": {
    "enabled": false,
    "azimuth_deg": [-90.0, 90.0],
    "range_m": [1.0, 150.0]
  }
}
```

`T_S_from_lidar_init` 与 `T_S_from_camera_init` 为可选先验。346 样例采用 [Calibration §5.1](vdgs_calibration.md) 的同一固定组件相对变换。Load Scene 提交前核对序列号、采集模式、相机模型、分辨率及 `T_S_from_camera × T_camera_from_lidar = T_S_from_lidar`。若重新估计组件相对外参，须分别保存旧初值、新求解输入及复测证据，重新冻结整包。方向、符号或版本冲突时阻断审批，禁止直接用解算值覆盖初值。

#### 5) 传感器连接配置 `static:connections`（Optional，初始可为空 Hash `{}`）

Run Time 启用后填入，测试模式忽略此键：

```json
{
  "cam_front_0": {"protocol":"rtsp","uri":"rtsp://192.168.10.11:554/stream1","transport":"tcp","reconnect_interval_ms":2000},
  "lidar_ot128_0": {"protocol":"hesai_udp","device_ip":"192.168.10.201","host_ip":"192.168.10.100","udp_port":2368,"ptc_port":9347,"correction_file":"/opt/vdgs/calib/ot128_angle_correction.csv"}
}

```

#### 6) 任务状态投影 `dynamic:current`

```json
{
  "business_date": "2026-12-29",
  "turn_id": "T12",
  "arrival_id": "A12",
  "departure_id": null,
  "arrival_flight": "MU8568",
  "outbound_flight": "MU8569",
  "config_version": "cfg-12",
  "models_version": "models-25-v1",
  "taxonomy": "pl-1.0",
  "bundle_id": "avf-002",
  "scene_version": 12,
  "calib_version": 3,
  "rev": 41,
  "stream": "ipc-boot7",
  "phase": "CHECK",
  "occupied": null,
  "activation_id": "cfg-activation-12",
  "config_hash": "demo-h12",
  "event_id": "commit-41",
  "gate": "346",
  "target": "LED-346",
  "config": "cfg-12",
  "reserved_model": "B777-300ER",
  "verified_model": null,
  "manual_model": null,
  "current_aviation": "B777-300ER",
  "active_stop_line_id": "S1",
  "status": "ACTIVE",
  "occupancy_id": "O12",
  "updated_at_ms": 1798521640000
}
```

`current_aviation` 为激活后的只读预期值。`verified_model` 来自 Integration 认可的自动核验，`manual_model` 只来自人工登记。`stream` 标识 IPC 启动代，`rev` 是该源的状态修订号。`config` 与 `config_version` 同值。仅变更阶段、保障或核验结果不重置识别。`status` 为业务投影状态（IDLE / RESERVED / ACTIVE / TERMINATED / CLOSED），ACTIVE 覆盖 CHECK 与引导阶段，`phase` 仅回显 IPC 已提交阶段。`event_id` 指向最后一次应用的权威事件。

**同一任务的三次提交**　以下 ZHEC/346 样例使用 `stream=ipc-boot7`。上例为第 41 次提交，后两行说明后续完整快照的变化。Integration 先完成自检与现场安全复核，再在到达 25 m 前取得可用的子型号核验证据。中间持续复核，假设无锁存停因。时间仅用于区分事件先后。

| rev / event_id | committed_at_ms | phase | occupied | verified_model | scene_version |
|---|---:|---|---|---|---:|
| 41 / commit-41 | 1798521640000 | CHECK | null | null | 12 |
| 42 / commit-42 | 1798521645000 | CAPTURE | false | null | 12 |
| 43 / commit-43 | 1798521665000 | TRACK | true | B777-300ER | 12 |

自检时未知占用不构成净空。进入 CAPTURE 前需独立确认净空，进入 TRACK 时已关联本任务飞机。后续独立观测按各自时效持续复核。`updated_at_ms` 在本例取对应的提交时刻。第 43 次投影见 [Redis §4.1](vdgs_redis.md)，对应 [AVFusion §5.4](vdgs_avfusion_recognize.md) 第 1600 周期。三个修订共用 `activation_id=cfg-activation-12` 和采集实例 `w7`。

#### 7) SHM 布局元数据 `runtime:shm_meta`

下游进程启动时先读此 Key，自动挂载对应的 POSIX 共享内存段：

```json
{
  "shm_version": 2,
  "activation_id": "cfg-activation-12",
  "scene_version": 12,
  "sync_layout": "packed-le-192-ids",
  "shm_prefix": "vdgs_v2_ZHEC_346_w7",
  "writer_id": "w7",
  "primary": "lidar",
  "sync_tolerance_ms": 35,
  "sync_index_shm": "vdgs_v2_ZHEC_346_w7_sync",
  "sync_slot_count": 64,
  "sync_slot_bytes": 256,
  "channels": {
    "video": {
      "enabled": true,
      "shm_name": "vdgs_v2_ZHEC_346_w7_video",
      "slot_count": 8,
      "slot_bytes": 6291456,
      "max_width": 1920,
      "max_height": 1080,
      "pixel_format": "BGR8"
    },
    "lidar": {
      "enabled": true,
      "shm_name": "vdgs_v2_ZHEC_346_w7_lidar",
      "slot_count": 8,
      "slot_bytes": 16801792,
      "max_points": 700000,
      "scan_hz": 20,
      "point_stride_bytes": 24
    },
    "infrared": {
      "enabled": false,
      "shm_name": "vdgs_v2_ZHEC_346_w7_ir",
      "slot_count": 0,
      "slot_bytes": 0
    },
    "radar": {
      "enabled": false,
      "shm_name": "vdgs_v2_ZHEC_346_w7_radar",
      "slot_count": 0,
      "slot_bytes": 0
    }
  }
}
```

**兼容策略**　场景 2.0 改用统一 `frame_ref`，原始地理信息 `airport_iata, origin_lla` 可继续保留。旧 `coord_definition` 只在导入时映射，冲突即拒绝。`origin_stop_id`、`line_id`、`line_version` 须来自机位模板，不能由现场顺序猜测。三方逐项比对 §3.2 的公共 `frame_ref`，Calibration 附加的 `library_sha256` 单独核验并纳入外参摘要。SHM v2 使用独立名称或停机协调切换，旧客户端不得按 v1 解析新时间字段。

### 3.3 机型许可与自动核验能力

`static:manifest` 按整包发布 `airport_code, stand_id, config_version, models_version, taxonomy, bundle_id, allowed_models[], aliases, config_hash`。`allowed_models` 为机位全量许可子型号，界面不得截断为 24 项。只有可唯一解析的别名可归一化，保留原始输入。系列名 A320 无法指定 A320neo。空目录、文件损坏或版本错配报 E101，未许可请求直接拒绝并给出原因。

| 数据集合 | 维护方 | 使用规则 |
|---|---|---|
| 机型目录 | IPC `models.json`，基线 25 项 | 由 `models_version` 固定，计划只传候选 |
| 机位许可和停位映射 | Load Scene | 校核许可、双向映射、有效参考点、停位规则与配置摘要 |
| 识别能力 | Recognize 按 PlaneLib、权重及验证范围发布 `supported_subtypes` | 自动激活取三者交集。无覆盖返回 `TARGET_OUT_OF_LIB` 或 `UNSUPPORTED_SUBTYPE`，不可降级为系列匹配 |

缺口清单统计 PlaneLib 34 项与 IPC 25 项交集 13 项，差集各 21 和 12 项。启动时按实际版本重算差集并留档。A320neo 即使有 S2，也须先补尺寸库、分类或几何确认能力与独立验证，再纳入自动引导。禁止以机位许可集合裁剪推理候选。

**能力发现**　按 [Recognize §5.1](vdgs_avfusion_recognize.md)，模型加载与自检后、等待整机验证之前发布能力清单。下面是缩小后的接口样例，型号和验证引用仅用于联调。

```json
{
  "instance_id":"avf-instance-07", "run_id":"prod-20261229-001",
  "bundle_id":"avf-002", "taxonomy":"pl-1.0",
  "models_version":"models-25-v1", "config_hash":"demo-h12",
  "library_subtypes":["B777-300ER"], "visual_subtypes":["B777-300ER"],
  "supported_subtypes":["B777-300ER"], "validation_ref":"demo-avf-validation-12",
  "unsupported_reasons":{"A320neo":"TARGET_OUT_OF_LIB"}
}
```

清单随版本变化更新。无独立验证依据时 `supported_subtypes` 为空。加载期间旧清单失效。按待激活配置核对整包摘要、机型目录、PlaneLib 和模型组合，保留别名解析记录。识别能力验证与 §3.5 整机验证分别检查。

**识别实例校验**　`instance_id` 标识监管端授权的识别进程，`run_id` 标识一次推理运行，`writer_id` 标识采集进程。三者不得混用。监管端独占 `runtime:recognizer`，以 `instance_id, run_id, bundle_id, config_hash, heartbeat_at_ms, valid_until_ms` 绑定实例。租约由宿主机实时时钟判断，不受回放暂停影响。能力清单和结果都须与当前授权一致。租约失效、授权缺失或实例更替时先停用旧结果，新实例重新发布能力清单。租约续期不延长量测、核验或整机凭证的有效期。 自动激活前再次取交集。任务中失效立即报告 Integration，保留目录展示。

### 3.4 `static:policy` 参数与校验

按 `policy_id` 关联子型号、机位及停位线。以下是 V6.3 分支测试片段，null 表示尚无核准数据，此片段禁止生产激活。

```json
{
  "policy_id": "B777-300ER@S1",
  "pre_line_m": 0.20, "post_line_m": 0.25, "lateral_tol_m": 0.20,
  "static_error_upper_m": 0.10, "error_profile_id": "demo-ep3",
  "capture_start_m": 80, "azimuth_start_m": 40, "distance_start_m": 25,
  "fine_distance_m": 3, "close_lock_m": 2, "capture_timeout_ms": 600000,
  "speed_caps": [
    {"gt_m":0,"le_m":10,"limit_mps":2},
    {"gt_m":10,"le_m":20,"limit_mps":3},
    {"gt_m":20,"le_m":25,"limit_mps":4}
  ],
  "slow_release_delta_mps": 0.1, "slow_release_ms": 1000,
  "max_guided_speed_mps": null,
  "corridor": [{"gt_m":0,"le_m":2,"abs_x_max_m":0.50}],
  "arrow_start_m": null, "arrow_cancel_m": null, "center_stable_ms": 1000,
  "type_evidence_ttl_ms": null, "position_limits": [], "stationary_policy": null, "stop_prompt_m": null
}
```

* **停准与安全通道**　非对称容差非负，旧 `stop_tolerance_m` 不能自动拆分。`0 ≤ static_error_upper_m < 0.50`，`T = 0.50 − static_error_upper_m`，要求 `post_line_m < T`。`corridor` 随距离按左开右闭分段，逐段覆盖全部工作距离，不留空隙或重叠。最后 2 m 的 0.50 m 等值不单独触发 G214。到线及越线继续检查近端边界。`position_limits[]` 同样分段，含 `gt_m, le_m, x_max_m, y_max_m`，须覆盖停准与越线复核区。`stop_prompt_m ≥ 0`，停止提示不得晚于到线。
* **显示与速度**　每段 `0 ≤ arrow_cancel_m < arrow_start_m < abs_x_max_m`，回中连续稳定后才撤箭头。G206 按原值达到即触发，严格低于本段上限减 0.1 m/s 才计解除时间，换段重计。G207 另比对设备、机型及机位共同核准的能力上限。80～25 m 捕获，已核验后演示方位段为 (25,40] m。3 m、2 m 分别用于精度切换与近距保护。回中、减速的 1 秒为联调值。
* **运动与误差**　`stationary_policy` 含 `enter_mps, exit_mps, hold_ms, max_gap_ms`，满足非负进入值小于退出值，时窗与允许间隔为正。按 [AVFusion 第 4.5 节](vdgs_avfusion_recognize.md) 验证。静止误差、分轴误差、参考点换算、运动门限及全段安全通道都需现场核准。`type_evidence_ttl_ms` 为经验证的机型证据寿命，必须为正。缺失或参数越界报 E103，验证记录不匹配另报 E112。

**分段边界**　`corridor` 在正距离区间按 `gt_m < d ≤ le_m` 查找，`d ≤ 0` 沿用紧邻零点的近端限值。`position_limits` 必须显式覆盖零点及核准越线区间，不可用首段近似外推。超过核准范围撤销对应有效性并交由 Integration 判定。`speed_caps` 的区间只在核准速度域内适用，禁止用最后一段推定远端限速。

**校验输出**　逐项返回 `policy_id, field, code, reason`，包含首个缺口或重叠的区间端点。拒绝非有限值、错误单位、缺失的核准区间和引用不到的误差档案。`80/40/25/3/2` 等值仅属于示例。待补参数的包可供检查，禁止将 null、空数组或旧版对称容差补成生产默认值。入口处对 `allowed_models ↔ aircraft_map ↔ stop_lines.adapted_aircrafts` 双向校验。每个获准组合须唯一定位策略及参考点，存在多个候选且无法消歧时拒绝冻结。

### 3.5 配置切换与验证凭证

1. 新包先暂存并校验。`config_version` 标识整包，`models_version` 独立标识许可目录，`calib_version` 标识外参，`scene_version` 仅作运行时代际隔离。用不可变版本读取，拒绝同版异值及旧确认页。
2. `config_hash` 取规范化清单的 SHA-256。清单含机位、线与参考点、机型及别名、策略、传感器标识/内参/采集模式、外参摘要、算法与权重版本、误差报告摘要、适用的 IPC 与显示配置摘要。统一采用 RFC 8785 规范化 JSON 后以 UTF-8 编码。排除哈希自身、签批状态、凭证和运行时字段。外参摘要范围见 Calibration 第 5.1 节。
3. 任务中不热切换。停用自动引导后，在同一事务中切换配置指针、将 `validation:current` 置为 `PENDING`、清除 `verified_config_hash` 并递增 `scene_version`。外参替换同样失效。验证方对新清单复核后，Load Scene 比较预期版本再登记凭证，广播 `evt.config_validated`。旧验证结果迟到则拒绝。回滚也须重新核对当前整包。
4. 生产放行须同时满足 `calib:active.approved=true`、`validation:current.validation_status=VERIFIED`、`verified_config_hash=config_hash`、审核回执与报告摘要匹配、激活批次相同，且当前机位、版本、文件摘要和有效期逐项匹配。读取前后复核 `scene_version`，只接受同一代。缺记录、过期或不匹配按 E112 阻断，外参本身异常另报 E104。测试前缀与生产隔离。 机位激活前后均复核。已激活期间发现漂移，立即报告 Integration 并中止使用旧测量。

**首次装机**　无已批准外参时，先在隔离的标定环境提供待审模板、设备配置和采集输入。以不可变输入摘要冻结候选，Calibration 不依赖生产 VERIFIED 才能解算。首次批准按 §3.5.2 以空旧指针提交，新包进入 PENDING。后续重新标定也从冻结快照读取，禁止用暂存数据覆盖正在使用的生产键。

#### 3.5.1 整包与摘要输入

`cmd.config_reload` 携带 `source, request_id, expected_config_version, expected_scene_version, expected_activation_id, candidate_version, package_ref, expires_ms`。只允许授权运维端引用已登记的不可变包。先暂存，返回校验结果和字段错误。未取得安全切换许可不得覆盖当前包。`config:active` 包含 `config_version, config_hash, calib_version, calib_digest, activation_id, review_ref, approval_receipt_id`。每次切换包括回滚都分配新的 `activation_id`，防止同一版本的旧凭证在回滚后再次生效。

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

纯配置变更须引用同一已批准候选及有效审批回执，复核设备、几何和求解依赖未变。新 `config:activation` 保存原批准回执引用与本次配置提交记录。若切换涉及替换外参，须有新的人工审批请求。

将静态 Hash 展开为以字段名为键的 JSON 对象。下表每行是 `config_hash` 输入对象的一个顶层成员，字段集合固定。新增影响业务的字段需升级清单格式。拒绝重复键、未定义的缺省替换和不可表示的数值。集合型字符串数组去重校验后按 UTF-8 字节序升序排列，点、矩阵、分段及有序目录保留原顺序。摘要统一为小写十六进制。

| 成员 | 内容 |
|---|---|
| `schema` | 固定为 `vdgs.scene.manifest.v2` |
| `base` | §3.2 的静态 base，去掉 `run_mode, updated_at_ms` |
| `catalog` | `config_version, models_version, taxonomy, bundle_id, allowed_models, aliases, models_sha256`，别名值为规范子型号数组 |
| `stop_lines`、`aircraft_map`、`policy` | 三个独立成员，均为核准后的完整静态对象 |
| `sensors` | 按 sensor_id 索引，每项含 `calibration, serial, capture_mode, correction_sha256`。采集模式含分辨率或扫描频率、裁剪、时间源和回波配置。不适用项显式 null |
| `calibration` | `calib_version, calib_digest`，引用 [Calibration §5.1](vdgs_calibration.md) 定义的外参内容，不嵌套审批状态 |
| `artifacts` | `algorithm_sha256, weights_sha256, error_reports, ipc_sha256, display_sha256`。权重按文件标识、报告按 `error_profile_id` 映射到文件摘要 |

`static:manifest` 展开 catalog，并提供 `airport_code, stand_id, sensor_profiles, artifacts, config_hash`。`sensor_profiles` 提供 sensors 中除 calibration 外的字段，calibration 取 `static:calibration` 对应值。文件按实际字节复算。凭据、连接密码、任务、验证状态、更新时间、运行实例和摘要本身不进入规范化输入。新外参改变整包内容时分配新 `config_version`。同版本即使只有一个依赖摘要变化也拒绝覆盖。

**规范化单元测试**　输入 `{"b":2,"a":1}` 与 `{"a":1.0,"b":2}` 均得到 UTF-8 字节 `{"a":1,"b":2}`（无换行），SHA-256 为 `43258cff783fe7036d8a43033f830adfc60ec037382473548ac742b888292777`。这只检验基础编码。联调时还须交换同一完整整包的规范化字节、文件清单及期望摘要，逐项比对，禁止使用 `demo-*` 占位值放行。

#### 3.5.2 联合提交与故障恢复

1. **冻结变更窗口。** Integration 确认无进行中任务且已停用自动引导，签发绑定 `ctx, stream, rev, source, request_id, permit_id, expires_ms` 的一次性许可。机位内并发许可请求号须唯一。许可有效时排斥任务激活。超时、重启或提交不明时先对账。
2. **复核批准依据。** Load Scene 依据授权审核人的确认读取 `calib:candidate:{calib_version}`、逐线报告与冻结整包，逐一比较版本、设备与证据摘要。审核摘要独立于整包哈希。审核引用存入 `calib:review:{review_id}`。Calibration 和审核端均无生效键写权。候选从始至终保持 `approved=false`。
3. **比较后提交。** 同一 Redis 原子执行域内，提交入口先核对切换许可、当前任务修订、旧 `activation_id`、预期场景代、候选输入摘要、整包和外参版本。并发变化时全部拒绝。在同一主库用受控函数于写入前复核许可与请求的排他截止，所有键类型、参数和容量在写前检查。切换许可在同次提交中消费。若跨分片无法原子执行，禁止上线该拓扑。
4. **一次发布。** 同次切换 `config:active`、完整 `static:*`、任务投影中的本地版本引用和 `runtime:shm_meta`。外参替换时由 Load Scene 从冻结候选生成 `calib:active`，填入 `approved=true, approved_by, approved_at_ms, review_ref` 以及批准提交的 `scene_version`。分配新 `activation_id`，场景代只增一次。保存批次、场景代、审批回执与请求结果，`validation:current` 置 PENDING，`verified_config_hash=null`。同时向 `runtime:outbox` 登记 `evt.config_changed`，外参切换另登记 `evt.calib_approved`。SHM 预分配，成功后才发布新代帧。文件、SHM 与外部 MQ 不参与 Redis 事务。
5. **失败恢复。** 提交前失败保留旧包。提交响应丢失时按请求号查询已记录结果，禁止直接再次递增。执行期异常不能假定 Redis 自动回滚，状态不确定时保持禁用，核对不可变包、当前指针、场景代、外参和凭证后再继续。已提交但 SHM 未就绪时保持 PENDING，重建并换名后通知读端。旧资源在读端退出或超时后回收。

**冻结关系**　`config:activation:{activation_id}` 记录本次和前次批次、版本、摘要、审核引用、回执、请求号与生效时刻。每次场景代变化都新增 `scene:epoch:{scene_version}`，冻结 `activation_id, config_version, writer_id, stream, rev, shm_meta_ref`。布局快照随该记录归档。切换时的 rev 仅说明起点。按帧回查必须另用该帧的 stream/rev。346 样例从求解取数代 10 到审批代 11，再到任务代 12。切换任务不改写外参批准记录。

#### 3.5.3 独立验证登记

独立验证方经授权入口提交以下记录。Load Scene 仅在当前指针和待验版本仍匹配时登记，验证方身份、报告原件、适用机位和全部实物摘要均须复核。`activation_id` 绑定当前配置生效批次，普通任务切换不改变该标识。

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

`PENDING → VERIFIED / FAILED`，到 `now ≥ valid_until_ms` 立即按 EXPIRED 处理，无须等定时器。验证记录只覆盖实际核准的机型、策略和误差范围。收到旧报告时仅记拒绝原因，不得覆盖当前有效凭证。每次验证均保留批次绑定的报告及接收结论。有效登记和 `evt.config_validated` 的待发记录原子提交，通知包含 `activation_id, config_version, models_version, calib_version, verified_config_hash, validation_status, report_id, valid_until_ms, scene_version`。消费者收到通知后重读，不能依据消息单独放行。

读取时先后核对 `config:active`、`dynamic:current` 的 `stream/rev/scene_version` 和验证记录身份、状态及有效期。任一改变均丢弃本次组合。已挂载 SHM 还须核对 `writer_id` 和槽头场景代。验证过期或撤销不需要等待新一代 SHM 才生效。

## 4. 对外接口文档（二）：共享内存（SHM）规范

采用 **POSIX Shared Memory (`/dev/shm`)** + **SPMC（一写多读）无锁环形缓冲 + Seqlock 防撕裂机制**。

### 4.1 共享内存分区与容量预算

| SHM 名称 | 状态 | 槽位数 (`N`) | 单槽总字节数（含头） | 总内存占用 | 说明 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `{prefix}_sync` | 已定义 | 64 | 256 B | 约 16 KiB | 跨传感器同步索引环（下游首选订阅入口） |
| `{prefix}_video` | 已定义 | 8 | 6,291,456 B（1080p BGR8） | 约 48 MiB | 30 Hz 视频解码帧，预留 266 ms 缓冲窗口 |
| `{prefix}_lidar` | 已定义 | 8 | 16,801,792 B/槽（示例上限 700,000 点） | 约 128 MiB | 按设备、转速和回波模式核定上限 |
| `{prefix}_ir` | **预留** | 可配 | 预留 `uint16` 辐射温度图/伪彩图 | 按需 | 接口与索引字段已占位，当前 `enabled=false` |
| `{prefix}_radar` | **预留** | 可配 | 预留固定上限目标/点迹结构体数组 | 按需 | 接口与索引字段已占位，当前 `enabled=false` |

`slot_bytes` 即 `slot_stride`，含 64 B 槽头。最小雷达步长 `align64(64 + 24 × max_points)`，段总长 `64 + slot_count × slot_stride`。例如接入 921,600 点时最小步长 22,118,464 B，8 槽共 176,947,776 B。启动时核算同时存活的新旧段及可用空间。越界时拒收该扫、记录容量和实际点数并告警，禁止截断后标为完整。扩容按 §3.5 切换，不原地改变读者已挂载的布局。

### 4.2 通用环形缓冲内存布局（Little-Endian, 64 字节对齐）

每个通道 SHM 文件采用完全一致的两段式布局：`[GlobalHeader (64 B)] + [Slot 0] + [Slot 1] + ... + [Slot N-1]`。

#### 1) GlobalHeader（64 Bytes，偏移 `0..63`）

| 偏移 | 字段名 | C / NumPy 类型 | 说明 |
| :---: | :--- | :--- | :--- |
| 0 | `magic` | `uint32` | 按数值 `0x56444753` 比较，小端字节为 `53 47 44 56` |
| 4 | `version` | `uint16` | 协议版本 `2`，旧读端拒绝未知版本 |
| 6 | `channel_type` | `uint16` | `1=Video, 2=Lidar, 3=Infrared, 4=Radar, 9=SyncIndex` |
| 8 | `slot_count` | `uint32` | 环形槽位数 `N`（必须为 2 的幂，如 8/64） |
| 12 | `slot_stride` | `uint32` | 单个 Slot 总字节数（含 SlotHeader，64B 对齐） |
| 16 | `latest_write_seq` | `uint64` | **最新已提交的全局递增帧序号**（从 1 开始，`0` 表示无数据） |
| 24 | `latest_slot_idx` | `uint32` | 最新帧所在槽位索引 `0 .. N-1` |
| 28 | `writer_pid` | `uint32` | 写进程 PID |
| 32 | `writer_heartbeat_ns` | `int64` | 写端活跃心跳时间戳（ns） |
| 40 | `reserved` | `uint8[24]` | 保留对齐 |

#### 2) SlotHeader（64 Bytes，每个 Slot 起始位置）

| 偏移 | 字段名 | 类型 | 说明 |
| :---: | :--- | :--- | :--- |
| 0 | `seqlock` | `uint64` | **Seqlock 计数器**：写前 +1（变奇数，写入中），写完 +1（变偶数，有效） |
| 8 | `frame_id` | `uint64` | 本通道单调递增帧 ID |
| 16 | `timestamp_ns` | `int64` | 传感器采集时间戳（ns） |
| 24 | `ingest_ns` | `int64` | `Load Scene` 完成写入提交时间戳（ns，用于监控延迟） |
| 32 | `scene_version` | `uint32` | 采集时刻对应的 Redis `dynamic:current.scene_version` |
| 36 | `payload_bytes` | `uint32` | 实际有效载荷字节数 |
| 40 | `meta_a` | `uint32` | 通道特定元信息 A（Video: `width`，Lidar: `point_count`，Radar: `obj_count`） |
| 44 | `meta_b` | `uint32` | 通道特定元信息 B（Video: `height`，Lidar: `return_mode`，IR: `bit_depth`） |
| 48 | `meta_c` | `uint32` | 通道特定元信息 C（Video: `channels/format`，Lidar: `scan_hz`） |
| 52 | `flags` | `uint32` | 位标志：`bit0=IS_TEST_MODE`, `bit1=IS_LAST_FRAME(EOF)`, `bit2=SENSOR_DEGRADED`、`bit3=CLOCK_INVALID`、`bit4=SCAN_INCOMPLETE` |
| 56 | `scan_end_ns` | `int64` | Lidar 完整且时间可证时写扫末，其他情况填 0。v1 保留位不可解释为有效时间 |

### 4.3 各通道载荷（Payload）二进制格式

* **Video Slot Payload**（偏移 `64 .. 64 + payload_bytes`）：
  * 连续排列的 `uint8` 图像矩阵，形状 `(height, width, 3)`，默认 `BGR8`（与 OpenCV 零转换兼容）。
* **Lidar (Hesai OT-128) Slot Payload**（偏移 `64 .. 64 + point_count * 24`）：
  * 连续结构化数组，每个点固定 **24 Bytes**：

| 字段 | 类型 | 字节 | 说明 |
| :--- | :--- | :---: | :--- |
| `x`, `y`, `z` | `float32 × 3` | 12 | 点云三维坐标（米，雷达自身坐标系） |
| `intensity` | `float32` | 4 | 反射强度（归一化或原始 0~255，直接适配 3D 推理） |
| `ring` | `uint16` | 2 | 线束编号 `0 ~ 127` |
| `return_type` | `uint8` | 1 | `0=单回波/最强, 1=最后回波, 2=双回波` |
| `reserved` | `uint8` | 1 | 对齐填充 |
| `time_offset_us` | `uint32` | 4 | 相对该帧 `timestamp_ns`（扫首）的非负微秒偏移（用于去畸变） |

* **SyncIndex Slot Payload**（`{prefix}_sync`，每槽 192 Bytes 载荷，表中偏移相对载荷起点）：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `sync_frame_id` | `uint64` | 0，按主时钟递增，独立于传感器帧号 |
| `ref_timestamp_ns` | `int64` | 8，雷达主频为扫末，视频主频为曝光时刻。同步槽头 timestamp_ns 同值 |
| `valid_mask` | `uint32` | 16，bit0～bit3 依次为视频、雷达、红外、毫米波 |
| `scene_version` | `uint32` | 20，与同步槽头及所有有效载荷槽一致 |
| `video_slot_idx / video_seqlock / video_dt_us` | `uint32 / uint64 / int32` | 24 / 28 / 36 |
| `lidar_slot_idx / lidar_seqlock / lidar_dt_us` | 同上 | 40 / 44 / 52 |
| `ir_slot_idx / ir_seqlock / ir_dt_us` | 同上 | 56 / 60 / 68，预留 |
| `radar_slot_idx / radar_seqlock / radar_dt_us` | 同上 | 72 / 76 / 84，预留 |
| `video_frame_id / lidar_scan_id` | `uint64 / uint64` | 88 / 96，各通道槽头中预期的 frame_id |
| `ir_frame_id / radar_frame_id` | `uint64 / uint64` | 104 / 112，预留为 0 |
| `reserved` | `uint8[72]` | 120～191，清零 |

载荷紧凑小端格式为 `<QqII` + 四组 `IQi` + `QQQQ72x`。槽头和槽起点对齐，载荷内部不自动补齐，非对齐字段按字节读取。每槽仍为 256 B。无效通道使用 `0xFFFFFFFF / 0 / 0` 和帧号 0。有效通道帧号从 1 开始。同一写端实例内，提交序号与物理扫描号分开，扫描号允许跳号，禁止用同步索引号代替。读端在挂载前同时核对 `shm_version=2` 和 `sync_layout=packed-le-192-ids`，早期未填写预期帧号的提案样本不能当作有效帧。

### 4.4 SPMC 读写防撕裂协议（下游调用规范）

* **写端（`Load Scene` 唯一写进程）**：
  1. 下一个提交序号 `seq=latest_write_seq+1`，槽位 `idx=(seq−1) mod N`，第一帧写槽 0。
  2. 将该槽位 `seqlock` 加 1（变为**奇数**，表示正在写入）。新段各槽初值为 0，禁止复用旧段清零重启。
  3. 直接将解码帧 `memcpy` 至 Slot Payload，填充 SlotHeader。
  4. 将 `seqlock` 再加 1（变为**偶数**，写入完成）。
  5. 更新最新槽号及心跳，最后原子发布 `latest_write_seq`。仅有效主帧触发同步索引提交，随后本地唤醒。序列号和 Seqlock 使用对齐的跨进程 64 位原子操作，写前后与读者复核前使用正确的内存屏障。
* **读端（任意多个下游进程）**：
  1. 监听 `SyncIndex.latest_write_seq` 变化，读取目标 `video_slot_idx` 与 `lidar_slot_idx`。
  2. 读取目标通道对应 Slot 的 `s1 = slot.seqlock`。若 `s1` 为奇数或 `s1 != expected_seqlock`，说明该槽正被覆盖，直接丢弃并跳到最新帧。
  3. 通过 `np.frombuffer` 零拷贝读取或 `.copy()` 取出数据。
  4. 再次读取 `s2 = slot.seqlock`。仅在 `s1 == s2` 且匹配预期偶数、版本及帧号时接受。零拷贝视图须在最后一次读取或异步拷贝完成后复核，否则丢弃。

### 4.5 时间、丢帧与换代

- **配对。** 视频用曝光时刻，雷达用过滤前完整扫末。`dt_us = trunc_toward_zero((通道时刻 − ref_timestamp_ns) / 1000)`。先按纳秒比较绝对偏差，门限为 `min(sync_tolerance_ms, 35) × 1_000_000` ns。配置为 35 ms 时，恰好 35,000,000 ns 有效，多 1 ns 即失配。仅选已提交、同代且有效的槽。等距先选较早时刻，仍相同取较新提交。主通道偏差为 0。例如视频比扫末早 5 ms，则视频偏差为 −5000 µs，Recognize 的 `pair_skew_ms` 为 +5。该字段按 `(scan_end_ns − exposure_ns) / 1_000_000` 计算，图像较晚时为负，直接从原始纳秒时间计算。
- **失效。** 驱动须提供原始扫描标识、丢包或完整性证据、时间源与锁定状态。无法证明即按无效处理。无效原始槽可留作诊断，标记 CLOCK_INVALID 或 SCAN_INCOMPLETE，移出候选。无效主帧不产生有效同步索引，Recognize 到 50 ms 周期截止仍无新扫时发布无效状态。缺辅帧仅清相应位，不等待未来帧。缺视觉时是否允许单雷达结果由已验证能力决定。
- **去重与隔离。** 同一扫描的重复回调不重编号、不刷新采样时刻。跨重连先核实新旧源，不能证明连续性时更换 `writer_id` 和段名，通知重挂。写端启动代不能复用。数据在采集入口绑定场景代，切换时丢弃横跨边界或来源不明的在途帧，清空候选，禁止给旧帧重贴新代。消费者按 `writer_id + scene_version + lidar_scan_id` 识别扫描，独立校验采样时间递增。
- **读取。** 先用同步槽自身 Seqlock 检查索引及 `sync_frame_id`，再按索引逐个复核数据槽的预期帧号和 Seqlock。最后复核当前实例及版本。任一不符均丢弃整次读取并追最新序号。序列号跳跃记录缺口，不能把漏通知当作新样本。

**设备事实和存档**　设备快照 `runtime:health:{sensor_id}` 含 `sensor_id, writer_id, scene_version, driver_status, clock_valid, observed_hz, dropped_packets, window_blocked, device_code, at_ms, expires_ms`。时效不明或到期视作未知。无有效索引时，将 `writer_id, scene_version, sensor_id, raw_scan_id, at_ms, reason` 写入 `runtime:rejects` 的 `json` 字段。无法确定的原始号写 null，区分无新扫、丢包和失锁。归档器在槽覆盖前复制并复查帧号和 Seqlock，以 `writer_id + scene_version + lidar_scan_id` 登记不可变媒体引用。Redis 不承载视频或点云原始流。

## 5. 对外接口文档（三）：MQ 控制与通知规范

MQ 负责**控制面**（低频、可靠、解耦），兼容 RabbitMQ（Topic Exchange）或 Redis Streams / MQTT / Kafka 语义，统一使用 JSON UTF-8 编码。

### 5.1 统一消息信封（Envelope）

```json
{
  "msg_id": "aac53a68-4dde-4df7-9074-2d4415081381",
  "msg_type": "evt.aviation_switched",
  "airport_code": "ZHEC",
  "stand_id": "346",
  "timestamp_ms": 1798521640005,
  "payload": {
    "event_id":"commit-41", "stream":"ipc-boot7",
    "scene_version":12, "rev":41, "turn_id":"T12", "arrival_id":"A12",
    "current_aviation":"B777-300ER", "active_stop_line_id":"S1",
    "config_version":"cfg-12", "models_version":"models-25-v1",
    "activation_id":"cfg-activation-12", "writer_id":"w7", "calib_version":3, "reset_required":true,
    "config_redis_key":"vdgs:scene:ZHEC:346:dynamic:current"
  }
}
```

上例为一次上下文切换，payload 与 §5.3 的提交通知一致。`msg_type` 与 topic 的 `cmd.*` 或 `evt.*` 后缀完全一致。Redis Streams 采用字段 `json` 存完整信封。按实际接入身份校验来源、机位和权限，禁止以消息自报的 role 作为授权依据。生产消息域按机场隔离，同机位号跨机场不得共用订阅域。

**交付语义**　至少一次投递。Load Scene 将状态、业务幂等结果、本地处理游标和 `runtime:outbox` 一起提交。派发成功后再确认，失败保留原 `msg_id` 和业务事件号补发。接收方持久化业务去重记录后确认，重启先重放未确认项再核对权威快照。去重至少覆盖事件可重放期和任务存续期。命令过期、旧修订和过期设备证据重放不得重新生效。

各生产者将本端事件写至 `events:{producer}`，各消费者用 `dedup:{consumer}:{producer}:{msg_id}` 保存业务摘要和结果引用。对外发送的 Load Scene 信封按 `runtime:outbox` 可靠派发。相同消息在事件流和待发流中沿用同一 `msg_id`，不得重复应用。

### 5.2 Topic / Routing Key 清单

| 方向 | Topic / Routing Key | 生产方 -> 消费方 | 语义说明 |
| :---: | :--- | :--- | :--- |
| **入站** | `vdgs.{stand_id}.cmd.aviation_switch` | AODB/ACDM/调度台 -> `Load Scene` | 提交任务意图，由 Integration 裁决 |
| **入站** | `vdgs.{stand_id}.cmd.config_reload` | 运维/后台 -> `Load Scene` | 暂存新包并按第 3.5 节提交 |
| **出站** | `vdgs.{stand_id}.evt.scene_ready` | `Load Scene` -> 所有下游 | 静态配置已写入 Redis、SHM 已初始化就绪 |
| **出站** | `vdgs.{stand_id}.evt.aviation_switched` | `Load Scene` -> `Recognize` / `Integration` | 机型切换生效，通知下游重置跟踪状态并重读停位线 |
| **出站** | `vdgs.{stand_id}.evt.playback_finished` | Load Scene → 测试消费者 | 发布末索引，等待各指定消费者回报后再封存 |
| **出站** | `vdgs.{stand_id}.evt.sensor_health` | `Load Scene` -> 监控/引导/告警 | 传感器断流、重连成功、同步延迟超标（>10ms）告警 |
| **出站** | `vdgs.{stand_id}.evt.task_requested` | Load Scene → Integration | 转发已完成格式、时效及来源检查的操作请求 |
| **入站** | `vdgs.{stand_id}.evt.task_committed` | Integration → Load Scene | 已提交的任务、版本和占用状态，含原请求号 |
| **入站** | `vdgs.{stand_id}.evt.service_update` | AODB/ACDM → Load Scene | 计划与保障候选 |
| **出站** | `vdgs.{stand_id}.evt.service_changed` | Load Scene → Integration | 更新或拒绝原因 |
| **出站** | `vdgs.{stand_id}.evt.config_validated` | Load Scene → 下游 | 重读整机验证记录，含配置摘要与版本 |
| **出站** | `vdgs.{stand_id}.evt.diagnostic` | 三模块 → Integration | 统一诊断与解除记录 |
| **出站** | `vdgs.{stand_id}.evt.request_result` | Load Scene → 原请求方 | 请求回执或本地拒绝，按授权路由返回 |
| **入站** | `vdgs.{stand_id}.evt.task_result` | Integration → Load Scene | 请求受理、执行、拒绝或完成，不能直接修改任务投影 |
| **出站** | `vdgs.{stand_id}.cmd.task_query` | Load Scene → Integration | 查询原请求结果或拉取当前完整快照 |
| **入站** | `vdgs.{stand_id}.evt.task_snapshot` | Integration → Load Scene | 带查询关联号的当前权威快照 |
| **入站** | `vdgs.{stand_id}.cmd.calib_approve` | 授权审核端 → Load Scene | 请求按 §3.5.1 复核冻结候选和逐线报告 |
| **出站** | `vdgs.{stand_id}.evt.calib_approved` | Load Scene → Recognize / Integration / 审核端 | 批准副本已提交，整机凭证待验。载荷见 [Calibration §5.3](vdgs_calibration.md) |
| **出站** | `vdgs.{stand_id}.evt.config_changed` | Load Scene → 下游 | 配置、外参或采集实例更换，撤销旧缓存并重新挂载 |
| **入站** | `vdgs.{stand_id}.evt.playback_drained` | 测试消费者 → Load Scene | 报告末索引处理状态与缺口，仅测试域 |

### 5.3 各接口 Payload 详细定义

#### 1) 任务请求 `cmd.aviation_switch`

```json
{
  "action":"ACTIVATE", "request_id":"REQ-12", "expected_stream":"ipc-boot7", "expected_rev":40,
  "business_date":"2026-12-29", "turn_id":"T12", "arrival_id":"A12",
  "reserved_model":"B777-300ER", "config_version":"cfg-12",
  "models_version":"models-25-v1", "operator_id":"op01", "role":"operator",
  "source":"panel", "expires_ms":1798521649990
}
```

| 动作 | Integration 提交条件与结果 |
|---|---|
| `RESERVE` | 核对机位许可与计划，创建过站及进港编号，保存预定机型。仅预定，不启用引导 |
| `ACTIVATE` | 对同一预定校验权限、清空证据、联锁与配置，冻结子型号和目标线，进入 CHECK。自检通过才进入捕获 |
| `CANCEL` | 仅撤销未激活预定，已激活拒绝。归档为 CLOSED，保留原编号及取消原因 |
| `ABORT` | 申请结束已激活任务，提交后进入 TERMINATED，保留停因、当前占用与后续保障凭据。独立急停走硬件/IPC 通路 |

请求在同一域和机位内按 `source + request_id` 幂等，同号异参拒绝，超时查询原结果。比较原始业务 payload 的规范化内容，不包括重投信封和接收端追加字段。Integration 派发前再查权限、状态版本与时效，按原编号返回受理、执行和终态。旧 START/STOP 缺少意图，拒绝自动转换，旧 `flight_no` 只可导入进港候选。禁止旧 `docking_session_id` 兼作三类任务编号。

##### 请求、回执与权威状态

`evt.task_requested` 完整保留上例的请求字段，追加 `original_msg_id, received_at_ms, raw_model`。`raw_model` 保存归一化前的输入，无机型时为 null。所有请求需带身份、机位、来源、操作、请求号、预期 stream/rev、版本、业务日期和排他截止。RESERVE 允许尚未分配的任务编号为 null。ACTIVATE、CANCEL、ABORT 核对已有编号，取消、中止须附 `reason`。禁止把 ABORT 当急停。Load Scene 本地拒绝时，向原请求方返回 `REJECTED + reason`，不发布已提交事件。本地拒绝及来自 Integration 的任务回执均由 Load Scene 使用 `evt.request_result` 回传原请求方，响应复用下述回执结构，附 `decided_by=LoadScene/Integration`。

`evt.task_result` 返回执行进度和终态，查询响应另回显 `query_id`。`state` 可取 ACCEPTED、EXECUTING、REJECTED、COMPLETED，后两项为终态。拒绝必须有原因，提交成功必须引用 `event_id`。未提交时 event_id 为 null，本地拒绝且无法确认启动代时 stream/rev 也为 null。回执先到时只更新请求日志，等待权威快照。示例时间为 UTC 毫秒。

```json
{
  "source":"panel", "request_id":"REQ-12", "action":"ACTIVATE",
  "state":"COMPLETED", "reason":null, "event_id":"commit-41",
  "stream":"ipc-boot7", "rev":41, "at_ms":1798521640001
}
```

`evt.task_committed` 每次携带完整业务快照。Integration 提供下例对象的全部字段。非请求引发的变更可将 `request_id` 和 `action` 置 null，仍须提供唯一事件号及来源。空值明确传 null，不能把缺失字段当作保持、清空或授权。`occupied` 为 true / false / null，unknown 不等同净空。占用及停因的实时依据仍由 Integration 独立维护。下例的 null 表示快照没有可用的占用证据，不得依据此示例进入引导。

```json
{
  "event_id":"commit-41", "source":"panel", "request_id":"REQ-12",
  "action":"ACTIVATE", "committed_at_ms":1798521640000,
  "stream":"ipc-boot7", "rev":41, "gate":"346", "target":"LED-346",
  "business_date":"2026-12-29", "turn_id":"T12", "arrival_id":"A12",
  "departure_id":null, "arrival_flight":"MU8568", "outbound_flight":"MU8569",
  "status":"ACTIVE", "phase":"CHECK", "occupancy_id":"O12", "occupied":null,
  "reserved_model":"B777-300ER", "current_aviation":"B777-300ER",
  "verified_model":null, "manual_model":null, "active_stop_line_id":"S1",
  "config_version":"cfg-12", "models_version":"models-25-v1",
  "taxonomy":"pl-1.0", "bundle_id":"avf-002", "calib_version":3,
  "activation_id":"cfg-activation-12", "config_hash":"demo-h12"
}
```

**排序与恢复**　Integration 为每个机位提供权威快照，`stream` 是不透明的 IPC 启动代，在同一代内 `rev` 为正整数递增。读端按 `stream + rev` 复核任务快照，独立核对 `scene_version` 以识别仅配置或采集实例变化。未发布中间修订时也允许通过快照恢复。按以下顺序处理。

| 收到的内容 | 处理方式 |
|---|---|
| 来源、机场、gate、target、任务关系或版本不匹配 | 拒绝套用，保留证据并查询权威状态。禁止根据计划自动纠正机型 |
| 同 stream，rev 小于或等于已应用值 | 仅归档。相同 rev 且业务内容相同按重复处理，同号异值阻断并对账 |
| 同 stream，下一连续 rev | 原子比较旧 stream/rev 和配置指针，再更新投影、去重记录与待发消息。跨过站须有旧任务终态或完成快照对账 |
| 首次启动、IPC 换代、跳号、投影丢失或订阅恢复 | 暂停沿用旧测量，发起查询。不得按 stream 字符串大小判新旧，不接受迟到事件直接切回旧代 |

`cmd.task_query` 携带 `query_id, kind, known_stream, known_rev, source, request_id`。`kind=RESULT` 按原请求号返回 task_result。`kind=SNAPSHOT` 时原请求字段可空，返回 `evt.task_snapshot={query_id, snapshot_at_ms, current}`，其中 current 与 task_committed 同结构。只接受 Integration 根据当前授权 IPC 返回的本次查询响应。校验现场任务、占用、停因、设备与配置，核对期间缓存新增事件，安装快照后仅顺序应用更新修订。超时保留未知和阻断状态。IPC 换代后旧代请求不能重新执行。

**何时切换场景代**　Load Scene 维护 `scene_version`。提交激活、更换或撤销识别目标、退出激活任务、IPC 换代、整包切换或采集写端换代时，同一提交仅加一次。纯预定及撤销预定、阶段推进、航班计划、保障、人工登记、核验结果变化只更新相应投影。禁止按每条消息或每次重试递增。仅切换写端实例时重新登记段名和代际，设备、模式、算法与摘要不变且凭证复核通过时无需重复签发。仅任务引发的识别上下文换代发 `evt.aviation_switched`，配置、IPC 或写端换代发 `evt.config_changed`，后者带 `scene_version, activation_id, config_version, calib_version, writer_id, shm_meta_key, reset_required`。外参变更时 Load Scene 同批登记 `evt.calib_approved`，消费者按代去重。不得回绕 uint32 复用旧代。

`dynamic:current` 取权威业务字段及设备绑定，追加本地场景代、同值别名 `config` 和提交时间。切换配置时仅更新配置引用，目标须由 Integration 重新确认。`current_aviation` 和目标线只在 ACTIVE 时参与测量，终态留存历史。业务更新未引发换代时，消费者仍须读取最新 stream/rev 并回显。

**持久化顺序**　按 `request:{source}:{request_id}` 保存请求与回执。确认业务事件后，先比较当前批次和 stream/rev，在一次提交中新增 `task:revision:{stream}:{rev}` 的完整权威快照与摘要，更新 `dynamic:current`、关联回执、去重和待发记录。换代时同批写入 `scene:epoch:{scene_version}` 和更新 `runtime:shm_meta.scene_version`。整包或写端单独换代时保留原业务修订。相同 rev 的重复判断以冻结业务内容为准，不比较本地附加字段。

#### 2) 出站：场景就绪广播 `evt.scene_ready`

```json
{
  "run_mode": "test", "run_id": "replay-001",
  "redis_active_prefix": "ZHEC:346",
  "namespace": "vdgs:test:replay-001:scene:ZHEC:346:",
  "scene_version": 1, "shm_version": 2, "writer_id": "w1",
  "enabled_streams": ["video", "lidar"],
  "shm_meta_key": "vdgs:test:replay-001:scene:ZHEC:346:runtime:shm_meta"
}
```

#### 3) 上下文提交通知 `evt.aviation_switched`

```json
{
  "event_id":"commit-41", "stream":"ipc-boot7",
  "scene_version":12, "rev":41, "turn_id":"T12", "arrival_id":"A12",
  "current_aviation":"B777-300ER", "active_stop_line_id":"S1",
  "config_version":"cfg-12", "models_version":"models-25-v1",
  "activation_id":"cfg-activation-12", "writer_id":"w7", "calib_version":3, "reset_required":true,
  "config_redis_key":"vdgs:scene:ZHEC:346:dynamic:current"
}
```

任务切换按场景代复位一次。核对 SHM 槽头、元数据、当前任务投影与场景代记录。活动配置按 `activation_id` 关联，`calib:active.scene_version` 是批准时的历史值，不要求等于任务代。漏通知或版本跳跃时重读一致快照。

#### 4) 出站：测试回放结束通知 `evt.playback_finished`

```json
{
  "run_id": "replay-001", "writer_id":"w1",
  "dataset_id": "case_20261229_346",
  "total_sync_frames": 1800,
  "last_sync_frame_id": 1800,
  "duration_sec": 90.0,
  "dropped_frames": {
    "video": 0,
    "lidar": 0
  },
  "reason": "EOF"
}
```

#### 5) 出站：流健康与异常告警 `evt.sensor_health`

```json
{
  "level": "WARN",
  "code": "SYNC_LATENCY_EXCEEDED",
  "sensor_id": "lidar_ot128_0",
  "detail": "Write-to-commit latency 12.4ms exceeded 10ms threshold",
  "window_blocked": null, "evidence_source": "driver", "device_code": null,
  "at_ms": 1798521679990, "expires_ms": 1798521680090, "cleared_at_ms": null,
  "metrics": {
    "video_fps": 30.0,
    "lidar_fps": 20.0,
    "avg_commit_latency_ms": 3.2
  }
}
```

* 常用错误码：`STREAM_DISCONNECTED`、`STREAM_RECOVERED`、`SYNC_DRIFT_HIGH`、`SYNC_LATENCY_EXCEEDED`。

**设备窗口状态**　`evt.sensor_health` 扩展 `window_blocked: true/false/null, evidence_source, device_code, at_ms, expires_ms, cleared_at_ms`。仅驱动/硬件明确报告可置 true（G216）。未安装、未知或过期不能推断视窗正常。视频画面异常只作诊断，传感器故障走 E105，区域入侵走 G205。

### 5.4 过站、保障与中断记录

| 数据组 | 责任与字段 | 更新规则 |
|---|---|---|
| 计划 | AODB/ACDM 提供 `plan_id, business_date, stand_id, arrival_flight, outbound_flight, tobt, data_origin, source_seq, valid_until_ms` | 业务日期按机场当地日，时刻用 UTC Unix ms。跨日按过站核对。缺离港号不借用到港号，不据此单独阻止撤挡 |
| 保障 | Load Scene 投影 `service_updated_at_ms, last_contact_ms, service_stale, binding_conflict, rejected_update_reason` | D301 缺 TOBT，D302 缺状态，连续失联 ≥60 s 报 D303。D304 归属不明或冲突，过期不得解除冲突。D305 拒绝旧占用、乱序或过期更新，保留有效值。有效恢复后 1 s 内刷新 |
| 轮挡 | Integration 提交 `chock_status=ON/OFF/UNK, chock_on_at, chock_off_at, chock_source=auto/manual/supplement, auto_result, manual_only, manual_evidence` | 分开记实际、录入和接收时间。只有正常自动 OK 上挡可保留 OK。人工、补记和重启不补发。纯人工无进港号，须有在位及停稳依据 |
| 离港 | Integration 在撤挡事实确认后创建唯一 `departure_id` | 撤挡重放返回原编号。保留占用至离位核实完成。进港、离港、过站编号互异，离港航班计划可先到 |
| 中断 | Integration 按 `turn_id, arrival_id, occupancy_id` 归档 `interruption={event_id,at_ms,source,phase}, arrival_end, halt_at, disposed_at, taken_at, confirm_still, handover_at` | 全部急停解除、首次停稳、处置及接管逐项留证。人工引导后另采 `confirm_still={at_ms,evidence_id}`，停妥登记再交接。X08 还须通过独立停止、联锁与现场程序检查 |

所有事实附 `event_id, source_seq, occurred_at_ms, recorded_at_ms, received_at_ms, operator_id`。时间未知用 null，禁止以计划值代填。按来源和事件号去重，迟到事件留档，不改写终态。R2 可选扩展分别使用 `equipment`（CHK/PBB/GPU/PCA，ON/OFF/MOV/UNK/N/A/ERR）、`progress`（CAB/BAG/FUEL/PWR，DONE/WORK/WAIT/UNK/N/A/ERR）与 `milestones`（DOCK/SAFE/PBB/DEP，状态、实际时间和来源）。保障 PBB 不替代硬接线联锁。

#### 保障更新示例

以下 `evt.service_update` 是候选数据。接收方先校验机位、来源、版本、时效与归属，再更新 `dynamic:service`。来源和事件时间取上游记录，接收时间取本地记录。`service_updated_at_ms` 仅在接受有效业务数据时推进，`last_contact_ms` 以有效通信心跳或有效数据更新。缺号、冲突和失联分别记录。

```json
{
  "plan_id":"P12", "business_date":"2026-12-29", "stand_id":"346",
  "turn_id":"T12", "occupancy_id":"O12", "arrival_id":"A12",
  "departure_id":null, "arrival_flight":"MU8568", "outbound_flight":"MU8569",
  "tobt":1798527000000, "data_origin":"ACDM", "source_seq":83,
  "event_id":"svc-83", "occurred_at_ms":1798521678000,
  "recorded_at_ms":1798521678100, "received_at_ms":1798521678200,
  "valid_until_ms":1798521738000, "operator_id":null
}
```

#### 保障投影与恢复

`dynamic:service` 按当前机位保存一份 JSON。`binding` 含 `business_date, stand_id, plan_id, turn_id, arrival_id, occupancy_id, departure_id`。`accepted` 为最近一次有效候选的完整对象或 null。其他必填成员为 `service_updated_at_ms, last_contact_ms, service_stale, binding_conflict, rejected_update_reason, source_cursors`。各源的游标按 `data_origin + business_date + stand_id + plan_id + turn_id + occupancy_id` 独立维护，不因补齐 departure_id 重置，包含 `source_seq, event_id`。来源未建立时联系时间为空、时效未知，不推断正常。

- 接收端填入真实 `received_at_ms`，核对当前绑定、来源授权、事件内容及 `received_at_ms < valid_until_ms`。旧占用和过期数据只记录拒绝，不能推进有效业务游标。重复同内容重放不刷新心跳。来源序号回退时先拒绝并对账，不推断上游已重启。同号异值或归属不唯一保留冲突，须由新的有效绑定证据解除。
- 失联按单调时间测得的通信间隔计算。业务过期与通信失联分别判断，有心跳不能延长计划有效期。跨日、重启后恢复持久化绑定与游标，重新确认联系，不能用重启时间代替上次联系时间。
- `evt.service_changed` 含 `event_id, binding, source_seq, accepted, reason, service_updated_at_ms, last_contact_ms, service_stale, binding_conflict, service_redis_key`，事件中的 accepted 是本次是否接受的布尔值。无论是否接受都不直接写入激活机型、停位线或占用。跨绑定更新先归档旧事实，禁止把旧保障值带入新过站。

### 5.5 统一诊断与外部安全输入

每条 `evt.diagnostic` 使用统一 MQ 信封。`payload` 必含 `event_id, module, component_id, code, raw_diag, recoverable, active, occurred_at_ms, cleared_at_ms, scene_version, config_version, calib_version`。未关联的版本与解除时间允许 null。`recoverable` 为 true / false / null（未知），保留原始诊断、判定来源、事件代与任务关联。解除事件引用原事件号，不自动恢复引导。编码见 下表。

| PRD §3.2 | 判据与上报方 |
|---|---|
| E101 / E102 / E103 | Load Scene 校验机型数据、中线、停止位及参考点与参数。识别库文件异常可由 Recognize 报 E101 |
| E104 / E112 | Calibration 报安装、标定或参考点复测异常。三模块均校验当前验证凭证 |
| E105 / E106 | 必需传感器设备或测量故障，扫描控制通信无效或 100 ms 未响应/保活。位置龄另判 G215 |
| E107 / E108 | IPC 上报显示故障、100 ms 未收到执行反馈或看门狗更新，以及急停电路故障。实际按下为 G201 |
| E109 / E110 / E111 | 控制软件、电源或温度、自检超时。自检请求 100 ms 无响应或单项超时，保留具体原因 |
| E113 / E199 | 诊断明确本会话不可恢复，或已确认故障但尚无法分类。均保留部件及原码 |

**IPC → Integration 直接输入**　每路急停 `estop_sources[]` 单列 `source_id=DI0/远程源标识, active, triggered_at_ms, released_at_ms, generation, readable`。并行提供 `pbb_state=retracted/moving/unknown/extended, stop_required, at_ms, expires_ms`。任一路有效即 G201。未知或失联不得按解除处理，单路复位不释放其他停因。MQ 只作镜像与审计。占用由独立检测提供，Integration 汇总并维护 `occupied` 三态和 `occupancy_id`，见 AVFusion 第 4.6 节。

诊断按 `module + component_id + event_id` 维持一次故障的生命周期。新发生用新事件号，解除沿用原事件号并用新的 `msg_id`，填 `active=false` 和 `cleared_at_ms`。同号同阶段重放不重复计数，迟到的旧解除不得清除新一代故障。断流、遮挡、时钟失锁各自留证。状态变化立即上报，通信中断将待发事件持久化，恢复后按原编号补发并核对现态。重启或超时不得生成虚假解除。

### 5.6 维护、回放与显示接口边界

* `mode=test/runtime` 只选择数据源。测试使用独立机位命名空间、SHM、消息域与虚拟时钟，禁止连接生产执行端。`MAINT` 是 IPC 的有权限业务状态。进入或退出维护、自检 32、TEST FAIL、固定/距离/全色测试 22～30、步行五步及校时 31/待机 00 读回，均由 IPC 记录请求号、分项结果、输入值、实发值、读回值与时刻。重启前持久化事件和版本，恢复先核对任务、占用、停因与设备。
* Integration/IPC 将有效结果绑定到 `stream, gate, target, task, rev, phase, config`。603 `adapter-v1` 保持 `allowed=[]`。D101 `led` 的 `source=sent/readback, seq, at, expires, screen, target` 必须来自实发或实读。四色索引 256 × 320 共 81,920 B，Base64 长 109,228。2-bit 压缩须先正确解包再交现有仲裁。不得从感知结果推绘回读。
* 16062 的 659/660 及 692～698 不承载完整图像、控制授权和扩展保障。603 当前画面白名单、D101 执行码（含 18、21、30 差异）、IF-09、实际回读、亮度与双路 STOP 触点反馈须单独联调。X/S/V/D/E 索引不可当作设备命令。

#### 域隔离与发现

`ctx` 仍为 `airport_code:stand_id`。测试控制信封的 `run_id` 表示 `replay_id`，`writer_id` 标识一次采集进程实例，均不得复用。测试使用独立凭据、端点白名单和消息订阅权限，配置缺失时拒绝启动。测试消费者以 scene_ready 的 `namespace, run_id, shm_meta_key` 发现资源并核对本地绑定，禁止回退到生产 active 键。

| 资源 | 生产 | 测试实例 replay-001 |
|---|---|---|
| 机位前缀 | `vdgs:scene:ZHEC:346:` | `vdgs:test:replay-001:scene:ZHEC:346:` |
| 发现键 | `vdgs:scene:active` | `vdgs:test:replay-001:scene:active` |
| 消息主题 | `vdgs.346.evt.scene_ready` | `vdgs.test.replay-001.346.evt.scene_ready` |
| SHM 前缀 | `vdgs_v2_ZHEC_346_w7` | `vdgs_test_replay-001_v2_ZHEC_346_w1` |
| 识别前缀 | `vdgs:scene:ZHEC:346:recognize:` | `vdgs:test:replay-001:scene:ZHEC:346:recognize:test:replay-001:` |

回放业务时间和受控的时效检查使用虚拟时钟，跨进程租约的时间戳使用宿主机 UTC 毫秒，心跳调度、收尾等待及资源清理计时用本机单调时钟。测试 `run_id` 由调度端生成并随该次回放传递，不根据消息临时切换命名空间。同一域内所有键和主题按表中规则派生，包括标定副本、凭证、IPC 模拟消息、消费游标、待发事件及诊断。UDS 路径同样分域。测试信封额外携带 `run_id`，SHM 所有槽置 TEST 标志。测试只读导入脱敏快照，禁止连接生产执行端和复制生产放行权限。识别前缀下使用 `capabilities, latest, results, cursor`。标定候选内的 `run_id` 是求解号，索引名 `solve_id`。识别结果的 `run_id` 是推理运行号。二者均不参与决定回放域。

#### 回放收尾

以录制时间驱动虚拟时钟。各传感器 LAST 仅表示本通道最后一个真实样本，辅通道先结束不能终止主通道。回放预读只用于确认末帧，禁止将未来样本提前提交或参与配对。确认最后一个有效主帧后，在对应同步索引提交时置 LAST，禁止回写已提交槽。没有有效主帧时两个计数均为 0，按无有效输入记录，不能通过评测。所有启用源 EOF 且最后提交可读后发送 `evt.playback_finished`，其中 `last_sync_frame_id` 指向最后提交的有效同步索引。消费组和等待上限由测试计划指定，超时或覆盖缺帧须记为不完整，不能宣称全量评测通过。中断、解码错误不伪造正常 EOF。

**测试收尾**　调度端分配 `replay_id`，控制信封的 `run_id` 与它同值。只有登记为全程消费者的进程才承担追至末索引的义务。收到 `evt.playback_finished` 后复核采集实例、最后有效索引和读槽缺口，排空已接收任务并落盘，再发 `evt.playback_drained`。示例为完整 90 秒、20 Hz 主扫的成功回执。

```json
{
  "run_id":"replay-001","writer_id":"w1","consumer_id":"avfusion-01",
  "last_sync_frame_id":1800,"status":"COMPLETE","missing_ranges":[]
}
```

`last_sync_frame_id` 回显本次通知的末索引。缺失区间以闭区间数组表示，如 `[[1798,1799]]`。已知覆盖、处理失败、无有效主扫或未排空用 `INCOMPLETE`。未收到回执由 Load Scene 记为超时。按回放号、采集实例与消费者去重，同号异值须对账。

## 6. 内部抽象接口预留（Python）

### 6.1 静态配置加载器（本地目录解析逻辑留空）

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, Optional


@dataclass
class SceneStaticBundle:
    base: Dict[str, Any]
    stop_lines: Dict[str, Dict[str, Any]]
    aircraft_map: Dict[str, Dict[str, Any]]
    calibration: Dict[str, Dict[str, Any]]
    manifest: Dict[str, Any]
    policy: Dict[str, Dict[str, Any]]
    connections: Optional[Dict[str, Dict[str, Any]]] = None  # Run Time 可选，初始可为 None


class BaseStaticConfigLoader(ABC):
    @abstractmethod
    def load_from_dir(self, data_dir: Path) -> SceneStaticBundle:
        """从本地数据目录解析静态配置，具体文件格式与解析逻辑由子类实现。"""
        raise NotImplementedError
```

### 6.2 统一传感器流适配器（Video / Lidar / Infrared / Radar）

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional
import numpy as np


class StreamType(Enum):
    VIDEO = "video"
    LIDAR = "lidar"
    INFRARED = "infrared"  # 预留
    RADAR = "radar"        # 预留


@dataclass
class RawSensorFrame:
    stream_type: StreamType
    sensor_id: str
    frame_id: int
    timestamp_ns: int
    data: np.ndarray       # Video: (H,W,3) uint8; Lidar: structured ndarray (N,) 24B/pt
    scan_end_ns: Optional[int] = None
    clock_valid: bool = False
    scan_complete: bool = False
    is_eof: bool = False
    scene_version: Optional[int] = None  # 采集入口绑定，未绑定不得入生产环
    source_scan_id: Optional[str] = None  # 驱动原始标识，用于重连和重复回调核对
    clock_source: Optional[str] = None
    clock_uncertainty_ns: Optional[int] = None


class BaseSensorStream(ABC):
    @abstractmethod
    def open(self) -> None:
        """打开实时流连接或离线数据文件。"""

    @abstractmethod
    def read_next(self, timeout_ms: int = 50) -> Optional[RawSensorFrame]:
        """读取并解码下一帧。测试模式需按统一虚拟时钟控速，播完返回 is_eof=True。"""

    @abstractmethod
    def close(self) -> None:
        """释放硬件解码器、Socket 或文件句柄。"""
```

## 7. 接口验收用例

### 7.1 边界与故障注入

以下均为待验证的预期结果。每项记录输入、运行域、配置及外参摘要、IPC 启动代和修订、采集实例、场景代、扫描号、各阶段时间、实际事件及拒绝原因。

| 输入或操作 | 应观察的结果 |
|---|---|
| 许可列表第 25 项、空列表、A320neo 缺识别能力 | 第 25 项可检索。空表拒绝预定。库外型号不能自动激活，不误判 G202 |
| 预定后取消、重复激活、激活后计划换机型 | 取消不进入 CHECK。重试只执行一次。锁定的子型号与停位线保持原值，冲突待核实 |
| 双路急停分次解除、硬件遮挡与断流并发 | 两路事件代独立，单路解除仍停止，G216 与 E105 分源留痕 |
| 失联 59.999 s / 60 s、跨日同号、重复撤挡 | 达 60 s 置过期，绑定冲突保留，离港只建一次，不释放占用 |
| 10 Hz 重复点云、20 Hz 延迟尖峰、时钟回拨 | 相同扫描不刷新采样时间，超龄或时基无效拒用。记录扫末、提交、推理及消费时间 |
| 同版本异值、配置变化后旧凭证回写 | 拒绝覆盖，E112 持续至新整包验证通过。测试消息永不写生产键 |
| 请求同号同参、同号异参、回执先于提交 | 只执行一次，异参拒绝，回执单独到达不改变投影 |
| IPC 换代后迟到旧事件、rev 跳号、ACTIVE 期间进程重启 | 先查询权威快照，不清占用，不回写 IDLE，旧事件不可复活 |
| 仅更新保障、阶段、核验结果 | 不递增场景代，不重置识别。上下文真正切换仅重置一次 |
| 外参审批与激活并发、提交成功后 MQ 不可用 | 二者互斥，新包 PENDING、旧凭证失效。恢复后同号补发，版本只增一次 |
| 回滚旧包后旧验证结果再次到达 | activation_id 不符，拒绝登记，继续阻断 |
| 扫末前后 35,000,000 ns、35,000,001 ns | 前者可配对，后者清位。不以取整后的微秒值判断。扫首不参与配对 |
| 失锁、不完整扫描、ROI 滤掉末点、同一扫描二次回调 | 前两者无效，过滤不改变扫末，重复回调不增加有效帧 |
| 旧写端重启同序号、异步复制期间覆写、跨代排队帧 | 旧实例、Seqlock 变化、帧号或代际不符均拒用 |
| 700,000 点槽收到 921,600 点 | 报容量不足，不发布截断点云。扩容后复核步长和总空间 |
| 位置龄 99、100、101 ms 及未来时刻 | 独立龄值检查前两项通过，后两项拒用。同步核对消息排他截止和时钟误差 |
| 两次回放与同机位生产并行，辅通道先 EOF | 键、主题、段名无交叉，生产状态不变。各消费者追到本次运行末索引或显式报告缺口 |
| 相同候选和许可并发提交、批准消息重复 | 仅 Load Scene 写一次 active 与批次。重复通知不增加场景代，旧 VERIFIED 无效 |
| 346 机位相对矩阵翻转、审核摘要不符 | 任一出现即拒绝切换，保留旧指针与输入差异 |
| 撤销识别实例授权，旧能力清单仍在 | 无法通过实例核对，禁用旧输出，拒绝自动激活 |
| 41 CHECK → 42 CAPTURE → 43 TRACK，或 41 再报 TRACK | 顺序提交的三个快照均可回查，场景代保持 12。同号异值拒绝并对账 |

### 7.2 联调确认项

| 参与方 | 需共同冻结的交付物 |
|---|---|
| Integration / IPC | 四种请求、拒绝和终态样本，启动代与修订恢复序列，切换许可及设备事实来源 |
| Calibration / 独立验证方 | 联合提交入口及权限，完整摘要测试向量，报告适用范围与失效、回滚样本 |
| Recognize | 能力清单与当前实例绑定、配置变更订阅、v2 二进制样本、末帧确认与测试域命名 |
| 采集驱动 / 全链路 | 扫首扫末与丢包证据、20 Hz 回读、实际容量、位置龄最坏值和超限处置记录 |

以上接口在对端确认且联调通过前仅供隔离验证。本稿不构成现场参数审批、系统验收或生产放行记录。

## 8. Trial29 隔离预览补充协议

本修订落实《vdgs_load_scene.md》接口修订 2 和《vdgs_redis.md》V1.1。试验限定 ZHEC_TEST10_20261228 十例。原协议未规定离线逐帧反压、已录制整圈时钟或无审批情况下的启动入口。为避免旧协议误读、消费覆盖和预览误放行，本节仅在 Trial29 生效。

### 调度与发现

1. 等 D/input.ready 和 D/calibration.json，执行 `~/mingqi_workspace/VDGS/Trial29/load.sh /dev/shm/trial29/0001`。只接受一个绝对路径，末级为 0001 至 0010。读取 case.json、camera.json、angles.csv、fire.csv、rgb.mp4、OT128.pcap、inputs.sha256 及候选。计划由集成读取，Load 不转发计划、目标线或机型。禁止向加载器传入其他目录和 Redis 实例。
2. Redis 固定 `127.0.0.1:16379/0`，`P=vdgs:test:<replay_id>:scene:ZHEC:<stand>:`。`replay_id=t29-<四位编号>`。读取 D/load.ready.json 得到 P（namespace）、origin_ns、scan_count、writer_id、scene_version=1、activation_id 和 stream（均 preview-<replay_id>）、rev=1、instance_id、run_id、config_hash、bundle_id=avf-002、shm_meta_key。跨进程读取的纳秒、帧号为 JSON 整数，按 64 位解析。这里的 run_id 是识别运行号，控制信封 run_id 仍取 replay_id。
3. `P+trial:context` 对应 ready。`P+runtime:shm_meta` 与 `P+scene:epoch:1` 登记布局及不可变快照。仅从 D/calibration.json 读取候选，记录内容摘要。预览身份和修订号只用于对账，禁止作为业务激活。无批准外参、无已生效整包、无业务快照、无整机通过凭证，不向 config:active、calib:active、dynamic:current、validation:current 填入假状态。隔离测试监管器独占 `P+runtime:recognizer`，以宿主 UTC 毫秒续租，每秒刷新、3 秒到期，退出按实例撤销，不代表有效识别或放行。
4. 先准备三段，再发布布局和 ready。AV 读 ready 后挂载段。每次新运行须由调度方分配干净域，拒绝覆盖已有运行。收到 SIGTERM 仅撤销本进程自己的临时资源，保留试验记录。

### 逐帧时钟与数据

- SHM v2 全部置 TEST。按 §4 的 packed-le-192-ids 布局，索引每槽 256 B，载荷偏移 88/96 的视频与扫描帧号从 1 开始。雷达槽头 56 为完整扫末。视频按原始畸变 BGR8 4096×3000，雷达点为 24 B，坐标在雷达系。消费者从 metadata 的 channels.video.shm_name、channels.lidar.shm_name、sync_index_shm 读取 /dev/shm 下同名段。先后复核偶数锁、代、帧号和 TEST。
- 本批为 900 圈 10 Hz 固定格式 OT128。逐圈校验 900 个包、连续序号、方位角、包时间和模式。专用原生解码器按两块方位、校正表和发射表还原点，零距离无回波不输出。扫末用过滤前最后发射时刻。整圈边界为提交触发时刻，禁止读取下一圈数据补齐当前圈。视频曝光按 MP4 PTS 加首圈起点 origin_ns。触发时先提交时间已到的视频，再选择距扫末最近且偏差至多 35 ms 的已提交视频。首扫通常配视频 2，末扫无合格图像则只置雷达位，绝不复用旧图。不得将 900 次扫描扩写成 1800 次测量。
- 一次只允许一帧在途。每次 SHM 提交后 SET `P+trial:frame` 为 JSON，字段 `seq,sync_frame_id,writer_id,scene_version,ref_timestamp_ns,scan_end_ns,exposure_ns,video_frame_id,lidar_scan_id,valid_mask,last`。缺视频时帧号 0，曝光 null。AV 完成消费后 SET `P+trial:ack` 为本次十进制 seq 文本，1 至 900。仅当前帧确认才推进虚拟时钟。逐帧握手供离线核对，不能用于证明生产实时性。
- 最后一次提交带 LAST，消费确认后写 D/load.done.json，保留段直到 SIGTERM。超时、解码失败、时序损坏、监管失效或提前中断均不报正常完成。试验 ack 只确认取数，最终全量验收另核对识别结果、缺帧范围与消费者回执。

### 冻结与失败处置

- 启动读取场景代 1、外参版本 1 的未批准预览候选，按机场、机位、版本和标志校验，并与 P 下 calib:candidate:1 逐字段对照。候选在登记布局前发生变化时中止。调度端先核对 MQ 清单，Load 再逐一复核 inputs.sha256 中五个文件的 SHA-256。试验 config_hash 为 case、inputs（文件名到摘要）、calibration_sha256（候选文件原文摘要）、bundle_id、sync_layout 五项所成 JSON 的 SHA-256，ASCII 键排序、无多余空白。仅用于绑定预览输入，不是 §3.5 的已批准整包摘要。
- 每通道两个数据槽，同步索引 64 槽。单帧最多等待 300 秒，首次允许 3600 秒。确认错误或越号直接失败。P 下 trial:done 与 load.done.json 一致，含 replay_id、writer_id、last_sync_frame_id、total_sync_frames、video_frames、paired_frames、points、status、reason。COMPLETE 只说明取数已获确认。运行身份和布局在退出后保留供追溯，后续只读者不得把旧 ready 当作存活证明。
