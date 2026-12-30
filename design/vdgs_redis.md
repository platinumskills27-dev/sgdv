# VDGS / IPS Redis 数据库设计

**V1.1 · 数据库接口设计 · 2026-12-29**

**设计结论**　采用 Redis 作为 VDGS 在线状态、配置、识别结果、业务事件和 IPS 帧索引的唯一数据库。Load Scene 发布场景，Calibration 产出外参候选，AVFusion 发布单次观测，Integration 作出业务和安全裁决。IPS 按一次裁决所引用的原始帧读取，不能把各模块的最新值拼成一帧。

**适用范围**　本文件定义 Redis 数据组织、服务写权、事务边界、读取与故障恢复。第 3～4 节覆盖三个上游模块。第 5 节为 Integration 与 IPS 预留的关联接口，仍需与下游确认。ZHEC/346 与 DEMO/B17 是两套独立样例，编号、时间、配置和摘要均为联调数据。

## 1. 数据归属与读取入口

| 业务对象 | 写入权与来源 | Redis 读取入口 |
|---|---|---|
| 配置、任务投影与采集布局 | [Load Scene · 场景接口 2.0](vdgs_load_scene.md) 复核和发布。任务只接受 Integration 已提交的快照 | `config:active`、`dynamic:current`、`runtime:shm_meta` |
| 外参与逐线审核 | [Calibration · 外参 v2](vdgs_calibration.md) 独占候选写入。审核人逐线批准，Load Scene 独占批准副本写入及 `evt.calib_approved` 发布 | `calib:candidate:<calib_version>`、`calib:review:<review_id>`、`calib:active` |
| 识别能力与逐周期结果 | [AVFusion · 结果协议 3.0](vdgs_avfusion_recognize.md) 写入能力、结果与递增游标。进程监管端独占实例授权 | `runtime:recognizer`、`R + capabilities`、`R + results`、`R + latest`、`R + cursor` |
| 业务裁决与显示证据 | Integration 记录各次消费和到期复核，IPC 适配器分别记录实发与回读 | `integration:current`、`integration:decisions`、`led:frame:<stream>:<source>:<led_seq>` |
| 历史单帧 | IPS 投影进程记录裁决引用，查询端只读 | `ips:frame:<run_id>:<seq>` 以 `decision_id` 为 field |

**历史回查**　一次识别结果用 `run_id + seq` 定位，一个物理扫描用 `writer_id + scene_version + lidar_scan_id` 定位。每次裁决另有 `decision_id`。重建任一帧时沿下图读取，不依赖当前的 latest 或活动外参。

```text
ips:frame → decision_id → integration:decisions 条目 → results 条目
                     ├→ stream + input_rev → task:revision
                     ├→ scene_version → scene:epoch → config:activation → config:bundle
                     │                                 └→ 候选、审核回执与验证报告
                     └→ writer_id + scene_version + lidar_scan_id → media:sample
```

**查阅顺序**　部署与命名见 §2，键字典见 §3～5，原子提交和消费见 §6～7，监控口径见 §8，容量、恢复与验收见 §9～10。

## 2. 部署、命名与数据归属

### 2.1 物理边界

建议首版使用 Redis 7.2 或更高版本的原生命令，单写主库、DB 0，按机场或边缘节点部署。测试使用独立实例、身份和网络访问范围。无需 RedisJSON 或额外检索模块。多机位按显式机场与机位绑定寻址。

```text
相机 / 激光 → Load Scene → SHM v2 ────────────→ AVFusion
                   │                            │
场景包 / 任务投影 ──┴─→ Redis ←─ 候选与审核引用 ─ Calibration
                         ↑                      │
                         └── 识别结果 / 能力声明 ─┘
                         ↕
外部安全输入 ─────────→ Integration / IPC ──→ 引导屏与执行反馈
                         │
                         └── 裁决、事件与帧关联 → Redis → IPS 只读服务
```

- Redis 存结构化事实、快照、事件、版本、证据索引与可选的短时屏幕帧。视频和点云沿用 SHM v2。原始录制、标定证据和模型沿用不可变文件，通过相对资源标识、摘要、文件内帧偏移定位。缺失文件时只显示元数据和缺失原因。
- SHM 环形槽会覆盖。归档器复制后复核 Seqlock、帧号与实例，再登记引用。仅有槽号不能支持历史回放。硬件急停与安全联锁直接进入 IPC，不依赖 Redis、IPS 或外部 MQ 正常运行。
- 首版键名不含字面花括号。普通多键事务在同一主库执行。若以后转 Redis Cluster，必须整机位迁移为带同一字面哈希标签的键，例如 `vdgs:scene:{ZHEC:346}:config:active`。不能只给部分键加标签，也不得将全局发现键纳入机位事务。参见 [Redis Cluster 哈希标签](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#hash-tags)。

### 2.2 键名规范

下文用 `P` 表示已带末尾冒号的机位前缀，`R` 表示已带末尾冒号的识别前缀，`<…>` 是待替换变量。第 3～5 节表中未写 R 的键均直接拼接到 P。键区分大小写，ID 建议限定为字母、数字、点、短横线、下划线，外部 ID 必须先做可逆编码，禁止冒号及通配符破坏分段。

| 资源 | 生产 ZHEC/346 | 隔离回放 DEMO/B17 |
|---|---|---|
| P | `vdgs:scene:ZHEC:346:` | `vdgs:test:replay-001:scene:DEMO:B17:` |
| R | `vdgs:scene:ZHEC:346:recognize:` | `vdgs:test:replay-001:scene:DEMO:B17:recognize:test:replay-001:` |
| 发现键 | `vdgs:scene:active` | `vdgs:test:replay-001:scene:active` |
| 场景就绪主题 | `vdgs.346.evt.scene_ready` | `vdgs.test.replay-001.B17.evt.scene_ready` |

发现键类型为 String，仅 Load Scene 写入，值为 `airport_code:stand_id`。只用于单机位启动提示。回放内外两处回放号必须相同，来自调度器授权上下文。不得按任意消息里的编号改选实例。测试消息中的 `run_id` 对应 `replay_id`，不覆盖识别结果内的推理 `run_id`。

例如回放 `replay-001` 读取 ZHEC/346 的测试能力使用 `vdgs:test:replay-001:scene:ZHEC:346:recognize:test:replay-001:capabilities`，读取标定候选使用 `vdgs:test:replay-001:scene:ZHEC:346:calib:candidate:3`。只有识别键带内层测试段。

### 2.3 身份与时间

| 身份 | 产生方 | 唯一性与失效条件 |
|---|---|---|
| `airport_code + stand_id` | Load Scene | 显式绑定域。识别消息的 airport_id 与 airport_code 同值，gate 等于 stand_id，target 为 LED-{stand_id} |
| `config_version / models_version / calib_version` | Load Scene / 目录维护方 / Calibration | 整包、机型目录、标定三种版本独立。config 是 config_version 的同值别名。算法 bundle_id 与目录版本分列 |
| `activation_id` | Load Scene | 每次配置生效产生新 ID，回滚同样换 ID。普通进港任务切换不改变它 |
| `scene_version` | Load Scene | 标识识别上下文。整包、IPC 启动代、采集实例、激活目标变更时递增一次。单纯业务阶段、核验或保障变化不递增。不得回绕复用 |
| `stream + rev` | Integration | stream 为 IPC 不透明启动代，rev 在同一代单调递增。同号同值幂等，同号异值阻断，跨代先对账 |
| `writer_id + scene_version + lidar_scan_id` | Load Scene | 唯一物理扫描。同步索引、多次读取或视频重用均不增加扫描数 |
| `instance_id` | 进程监管端 | 一次受权识别实例。换进程重新授权，旧实例与旧能力清单同时失效 |
| `run_id + seq` | AVFusion | 一次推理运行中的一次周期发布。空周期也有 seq。标定候选内 run_id 在索引中别名为 solve_id |
| `decision_id` | Integration | 一次消费复核。一个识别结果可被复核多次，失效复核不得覆盖先前结果 |
| `turn_id / arrival_id / departure_id / occupancy_id` | Integration | 过站、进港、离港、现场占用分别编号。纯人工无进港号，确认撤挡后才建立离港号 |
| Redis Stream 条目 ID | Redis | 写入游标，用于读取和确认。不代替采样时间、任务修订或帧号 |

**统一编码**　除发现键、ZSet 成员与另有声明的字段外，业务值为 UTF-8 JSON 文本，Hash 的 field 存 ID、value 存 JSON，Stream 的字段名见下表。原协议的毫秒用整数。纳秒和可能超出 JavaScript 安全范围的 uint64，跨服务新增字段用十进制字符串传输，先转 64 位整数运算。缺测传 null，禁止 NaN 和 Infinity。位置单位 m，速度 m/s，航向 deg。实时用 UTC Unix 时间，回放用同一虚拟时钟。Redis TTL、进程保活与回放业务时钟分开处理。

## 3. 配置与标定键字典

**保留约定**　“常驻”表示不设自动 TTL，状态有效性另由字段判定。“版本”表示不可变记录，仅可在关联任务、回放和审计引用全部解除后受控清理。“窗口”表示可以在有界范围内追溯，过期显式报告缺档。键名以外的具体窗口为容量建议，除沿用的 `PX 200`、`MAXLEN ~ 120000` 外均待压测确认。

### 3.1 场景静态数据

| 键后缀 | Redis 类型 | 唯一写方 | 结构与约束 | 保留 |
|---|---|---|---|---|
| `static:base` | String | Load Scene | schema_version、airport_code、stand_id、coord_frame、frame_ref、run_mode、updated_at_ms。frame_ref 含原点线和轴向 | 常驻 |
| `static:stop_lines` | Hash | Load Scene | field=stop_line_id。值含 template_y_m、stop_point_xyz、centerline、stop_bar_segment、capture_zone_polygon_xy、adapted_aircrafts | 常驻 |
| `static:aircraft_map` | Hash | Load Scene | field=规范子型号。值含 stop_line_id、policy_id、reference_id、offset_body_m、尺寸和机型编码 | 常驻 |
| `static:policy` | Hash | Load Scene | field=policy_id。值为第 3.3 节完整策略 | 常驻 |
| `static:calibration` | Hash | Load Scene | field=sensor_id。初始内参、畸变、固定组件相对外参、扫描配置。与批准的 S 系外参分开 | 常驻 |
| `static:connections` | Hash | Load Scene | field=sensor_id。协议、地址和密钥引用，不存明文口令。离线测试不访问 | 常驻，可无 |
| `static:manifest` | String | Load Scene | 许可全表、aliases、models_version、taxonomy、bundle_id、sensor_profiles、artifacts、config_hash | 常驻 |
| `config:bundle:<config_version>` | String | Load Scene | 冻结包，含规范清单及依赖引用。同版异值拒绝，禁止覆盖 | 版本 |
| `config:active` | String | Load Scene | 活动指针，字段见下例。含 review_ref 和 approval_receipt_id | 常驻 |
| `config:activation:<activation_id>` | String | Load Scene | 已提交的批次、版本、review_ref、approval_receipt_id、前一批次、source、request_id、生效时刻 | 版本 |
| `scene:epoch:<scene_version>` | String | Load Scene | 冻结 activation_id、config_version、writer_id、stream、切换时 rev 和 shm_meta_ref，保留不可变布局快照 | 版本 |

静态键是当前整包投影，历史读取按 `scene:epoch → config:activation → config:bundle` 回溯，禁止拿当前停位线解释旧帧。同一 scene_version 可以经历多次 rev，实际帧绑定以其自身 stream/rev 为准。

### 3.2 标定与验证

| 键后缀 | Redis 类型 | 唯一写方 | 结构与约束 | 保留 |
|---|---|---|---|---|
| `calib:candidate:<calib_version>` | String | Calibration | 冻结 v2 候选，含 solve_id 对应的 run_id、parent_run_id、输入摘要、外参、地面、逐线测量、evidence_ref、evidence_digest。approved=false | 版本 |
| `calib:latest` | String | Calibration | 最近一次成功候选的完整副本，拒识不得覆盖。审批按候选版本与摘要寻址 | 常驻 |
| `calib:review:<review_id>` | String | Load Scene | 受理审核端的逐线报告引用、review_digest、calib_digest、结论、人员及时刻，报告原件独立保存 | 版本 |
| `calib:active` | String | Load Scene | 已批准候选的完整副本，补 approved、approved_by、approved_at_ms、review_ref、批准提交时的 scene_version | 常驻 |
| `validation:current` | String | Load Scene | 批次绑定凭证。PENDING、VERIFIED、FAILED、EXPIRED。撤销时先置失效并记录撤销原因 | 常驻 |
| `validation:report:<activation_id>:<report_id>` | String | Load Scene | 独立验证方提交的报告、适用机型与误差范围、报告摘要、有效期和接收结论 | 版本 |
| `R + capabilities` | String | AVFusion | library_subtypes、visual_subtypes、supported_subtypes、validation_ref、unsupported_reasons 和版本。绑定 instance_id、run_id | 常驻，换代重发 |
| `runtime:recognizer` | String | 进程监管端 | instance_id、run_id、bundle_id、config_hash、heartbeat_at_ms、valid_until_ms。识别实例失活立即阻断 | 建议 PX 3000，每秒续租，仅作实例监控 |

先发布能力清单，再等整机验证，避免相互等待。自动激活范围取 IPC 目录、机位许可与独立验证能力的交集。早期资料中的 25、34 和 13 只描述集合数量。A320 不能推定为 A320neo，几何候选也不得按许可裁剪。实例租约按宿主机实时时钟校验，回放暂停期间仍须续租。租约不延长任何位置或设备证据。

**活动指针示例**　以下 `demo-*` 是测试占位，不能作为生产摘要。审核摘要单独绑定回执，不改变整包哈希字段集合。

```json
{
  "config_version":"cfg-12",
  "config_hash":"demo-h12",
  "calib_version":3,
  "calib_digest":"demo-extrinsics-3",
  "activation_id":"cfg-activation-12",
  "review_ref":{"review_id":"demo-review-3","review_digest":"demo-review-digest-3"},
  "approval_receipt_id":"approval-12"
}
```

**批次记录示例**　机位下 `config:activation:cfg-activation-12` 保存本次生效记录。`approval_receipt_id` 指向此次批准回执，回执内容随审批请求的最终结果和该批次保存。仅更新业务策略时保留原批准回执引用，并记录新的配置请求与批次。审批代 11 与后续任务代 12 共用此批次。

```json
{
  "activation_id":"cfg-activation-12","previous_activation_id":"cfg-activation-11",
  "source":"review-console","request_id":"demo-approve-3","approval_receipt_id":"approval-12",
  "approved_by":"ops_engineer_01","approved_at_ms":1798438500000,
  "review_ref":{"review_id":"demo-review-3","review_digest":"demo-review-digest-3"},
  "config_version":"cfg-12","config_hash":"demo-h12","calib_version":3,
  "calib_digest":"demo-extrinsics-3","scene_version":11,"activated_at_ms":1798438500010
}
```

**整机凭证示例**　状态有效要求批次、版本、摘要、实物文件、审核回执、报告范围全部相符，且 `verified_at_ms ≤ now_ms < valid_until_ms`。到期立即失效，不能等待下一次通知。

```json
{
  "airport_code":"ZHEC","stand_id":"346","activation_id":"cfg-activation-12",
  "validation_status":"VERIFIED","config_version":"cfg-12","models_version":"models-25-v1",
  "calib_version":3,"calib_digest":"demo-extrinsics-3","verified_config_hash":"demo-h12",
  "error_profile_id":"demo-ep3","report_id":"demo-validation-12",
  "verified_by":"reviewer-02","verified_at_ms":1798521600000,"valid_until_ms":1798608000000
}
```

### 3.3 配置校验

1. **摘要链**　按 [Load Scene §3.5.1](vdgs_load_scene.md) 与 [Calibration §5.1](vdgs_calibration.md)。清单固定为 `schema, base, catalog, stop_lines, aircraft_map, policy, sensors, calibration, artifacts`。按 RFC 8785 规范化再做 SHA-256。原始证据、候选、审核报告、整包分别计算摘要，排除各自摘要自身和运行状态。不得用 Redis Hash 遍历顺序生成摘要。
2. **几何链**　停位线与机型双向闭合。首条停位线 S1 为原点，目标点和机型参考点同基准。逐线复核中心、端点、间距、顺序、方向和控制点。端点遮挡与独立测量分列，证据缺失写 null。全部 PASS 才能进入审批切换。
3. **策略链**　必填 `pre_line_m, post_line_m, lateral_tol_m, static_error_upper_m, error_profile_id, corridor, position_limits, speed_caps, max_guided_speed_mps, stationary_policy, type_evidence_ttl_ms, stop_prompt_m` 及阶段、滞回配置。核对 `0 ≤ static_error_upper_m < 0.50`，`post_line_m < 0.50 − static_error_upper_m`。正距离区间左开右闭，误差限值须覆盖零点及核准越线范围。Load Scene §3.4 的空值样例不可激活。
4. **检查次序**　候选与整包可在隔离环境验证。现场审批与整机验证分开记录，配置不完整报 E103，外参异常报 E104，批次或凭证失效报 E112。失效后不得从旧 `vdgs:calibration:<airport>:<stand>` 兼容键恢复引导。

## 4. 任务、设备与识别键字典

### 4.1 任务与事件

| 键后缀 | 类型 | 唯一写方 | 结构与保留 |
|---|---|---|---|
| `dynamic:current` | String | Load Scene | 已提交任务的完整投影。常驻，空闲也保留版本和终态关联 |
| `dynamic:service` | String | Load Scene | binding、accepted 对象、service_updated_at_ms、last_contact_ms、service_stale、binding_conflict、rejected_update_reason、source_cursors。常驻 |
| `task:revision:<stream>:<rev>` | String | Load Scene | 已核实的完整 evt.task_committed 业务内容和摘要。不可改写，随过站归档 |
| `turn:<turn_id>` | Hash | Integration | field 按 arrival、departure、occupancy、chocks、interruption、handover、outcome 分组存 JSON 投影。保留原始事件 |
| `turn:by_date:<YYYY-MM-DD>` | ZSet | Integration | score=过站建立毫秒，member=turn_id。按业务日查询，跨日仍指向同一过站 |
| `request:<source>:<request_id>` | String | Load Scene | 请求摘要、动作、状态、原因、决定方、event_id、stream/rev。任务请求保存原始机型，审批请求保存 review_ref、approval_receipt_id、activation_id 和批准回执。至少保留到任务结束且可重放窗口关闭 |
| `switch:permit:<request_id>` | String | Integration | 一次性切换许可，绑定ctx、stream、rev、source、request_id、expires_ms、permit_id。机位内有效许可的请求号唯一。过期或提交即撤销，Load Scene 仅可在提交事务内消费 |
| `runtime:outbox` | Stream | Load Scene | 字段 `json` 存统一信封，派发端按原消息号重试。未确认记录禁止按条数直接裁剪 |
| `events:<producer>` | Stream | 各生产方独占自己的流 | 字段 `json`，生产者示例为 load_scene、calibration、avfusion、integration。存任务、诊断、保障、锁存、解除、回放收尾、拒绝原因。按已确认归档水位裁剪 |
| `dedup:<consumer>:<producer>:<msg_id>` | String | 对应消费者 | 业务摘要与处理结果引用。覆盖最大重放期及任务存续期。不能只靠短 TTL 防止重复执行 |

**任务投影示例**　ZHEC/346 在同一 `ipc-boot7` 中按 CHECK 41、CAPTURE 42、TRACK 43 提交。三份历史修订分别留存。下例为第 43 次提交后的 `dynamic:current`，已在进入 25 m 前完成子型号核验。

```json
{
  "business_date":"2026-12-29","turn_id":"T12","arrival_id":"A12","departure_id":null,
  "arrival_flight":"MU8568","outbound_flight":"MU8569","occupancy_id":"O12","occupied":true,
  "stream":"ipc-boot7","rev":43,"event_id":"commit-43","status":"ACTIVE","phase":"TRACK",
  "gate":"346","target":"LED-346","current_aviation":"B777-300ER",
  "reserved_model":"B777-300ER","verified_model":"B777-300ER","manual_model":null,
  "active_stop_line_id":"S1","scene_version":12,"activation_id":"cfg-activation-12",
  "config":"cfg-12","config_version":"cfg-12","config_hash":"demo-h12","calib_version":3,
  "models_version":"models-25-v1","taxonomy":"pl-1.0","bundle_id":"avf-002",
  "updated_at_ms":1798521665000
}
```

- RESERVE、ACTIVATE、CANCEL、ABORT 是请求。Integration 决定是否生效。先收到 COMPLETED 只记录回执，等对应提交事件后再改任务投影。重复请求返回原结果，同号异参拒绝。ABORT 不替代硬件急停。
- 当前投影和不可变任务修订分开。只有配置变化而业务 rev 未变时，Load Scene 只更新当前投影的本地配置引用和场景代。不得反写历史修订。下一次激活前，Integration 必须确认新的批次并提交新业务修订。
- `dynamic:service.accepted` 为上一次有效对象或 null，事件中的 accepted 是布尔值。按来源、业务日、机位、计划、过站和占用维护独立游标。失联达 60 s 与业务有效期分别判断。重复报文不续期，过期不解除归属冲突。
- 撤挡成功只建立一次 departure_id，离位核实后才释放占用。中断保留首次停稳、处置、接管、再次停稳和交接证据。缺离港号不能复制进港号。预定、自动核验和人工登记机型互不覆盖。

### 4.2 采集、独立观测与识别

| 键后缀 | 类型 | 唯一写方 | 结构与保留 |
|---|---|---|---|
| `runtime:shm_meta` | String | Load Scene | shm_version=2、activation_id、scene_version、writer_id、primary、sync_tolerance_ms、段名、槽数、槽宽、通道布局。常驻，换代重挂 |
| `runtime:health:<sensor_id>` | String | Load Scene | sensor_id、writer_id、scene_version、driver_status、clock_valid、observed_hz、dropped_packets、window_blocked、device_code、at_ms、expires_ms。到期为未知，诊断事件另存 |
| `runtime:rejects` | Stream | Load Scene | 字段 json，含 writer_id、scene_version、sensor_id、raw_scan_id、at_ms、reason。无有效索引时仍能区分无新扫、丢包与失锁 |
| `safety:current` | String | Integration | 按源保留占用、障碍、廊桥、急停、外部 stop_required、覆盖范围和各自截止。常驻，到期不推定解除 |
| `safety:latches` | Hash | Integration | field=独立停因实例 ID，值含任务、占用、轨迹、原因、首次时刻、证据号。不得用 TTL、换轨或重启清除 |
| `diag:active` | Hash | Integration | field=module/component_id/event_id 的编码组合。解除须引用原事件号及新消息号，迟到解除不得清除新故障 |
| `R + latest` | String | AVFusion | 完整 3.0 JSON，每周期覆盖，`PX 200`。缺测也发布无效状态 |
| `R + results` | Stream | AVFusion | 字段 `payload` 与 latest 逐字节一致，`MAXLEN ~ 120000`。20 Hz 下名义约 100 分钟 |
| `R + cursor` | String | AVFusion | 常驻，保存当前受权 instance_id、run_id、最后 seq 和原文字节摘要 payload_digest。脚本实现可另存 Stream ID。替换实例须先撤销旧写者资格，不能因 latest 过期重置去重游标 |

**识别字段**　完整保留 [AVFusion §5.4](vdgs_avfusion_recognize.md) 的嵌套路径与大小写。下表给出读取所需的最小集合，不能把缩略示例直接当作 3.0 完整报文。

| 路径 | 类型与含义 | 读写规则 |
|---|---|---|
| `schema_version, airport_id, stand_id, gate, target, stream, rev, scene_version, run_id, seq` | 版本、机位、任务修订、识别周期 | 联合校验。回放时 replay_id 为控制信封的运行号，在线为 null，不能重命名原始 run_id |
| `instance_id, activation_id, writer_id, scene_version` | 识别实例、配置批次、采集写端与场景代，识别原文顶层必填 | 分别对照授权、活动指针与冻结场景代。缺失时仅离线诊断，禁止猜测 |
| `versions, config_version, models_version, calib_version, frame_ref` | 整包、模型、标定、S 系 | versions.models 对应 bundle_id，versions.calibration 对应 calib_digest |
| `source` | sync_frame_id、lidar_scan_id、video_frame_id、scan_start_ns、scan_end_ns、exposure_ns、对应毫秒值、pair_skew_ms、clock_valid、motion_compensated | 视频较早时 pair_skew_ms 为正。以原始纳秒先比门限，失配清空视频关联。纳秒按原始槽和同步索引取值，写入结果时使用十进制字符串 |
| `status, reasons, track_id, aircraft, nose_gear` | 目标、三维框、二维框、航向、机型候选、双胎与接地 | TIMEOUT、INPUT_INVALID、AMBIGUOUS、NO_TARGET 清空目标和依赖量测。PARTIAL 按字段判断 |
| `aircraft.type` | evidence_id、evidence_at_ms、evidence_age_ms | 分类发布龄为 at 减分类采样时刻。核验独立编号，用 classification_evidence_id 引用分类 |
| `nose_gear.projection` | 投影基准、曝光相对扫末的时间差、位移、航向变化及接地点像素 | PROJECTED 和 DETECTED 分开。原始结果不可改写，复算另留证据 |
| `reference_id, reference_point_s_m, position_at_ms, expires_ms, position_valid, quality` | 核准参考点及定位可信度 | contact.state=MEASURED 不保证 position_valid。分轴误差上界、静止上界和标准差分开存储 |
| `motion` | velocity_s_mps、approach_speed_mps、approach_speed_valid、stationary、stationary_at_ms、movement_event | 接近速度为 −vy，远离为负。未知静止传 null。停后再动需另记事件 |
| `target_check` | expected_aviation、status、valid、evidence_id、classification_evidence_id、evidence_at_ms、valid_until_ms、exclusion_evidence | 仅有效且精确到子型号的 MATCH 可作核验依据。系列、候选缺项、库外均不能自动确认 |
| `safety_observation` | occupancy 与 obstruction | 按 source + evidence_id 去重。转发保留原截止，同源转发不算第二份证据。未知不能表示净空 |

无新扫描的周期保留 seq，扫描与位置时刻为 null，不能把上一帧的点、速度或核验复制成新证据。某次位置已失效时，独立安全观测仍按各自时钟有效。扫描物理入口按 `writer_id + scene_version + lidar_scan_id` 去重，避免重复增加连续三帧计数。

## 5. Integration 与 IPS 的关联结构

### 5.1 裁决、媒体与检索键

下列键定义下游的拟接入接口。Integration 独立完成裁决并记录输入引用。IPS 查询服务只有读取权，不能触发现场控制。

| 键后缀 | 类型 | 写方 | 值与清理策略 |
|---|---|---|---|
| `integration:current` | String | Integration | 当前状态、裁决与独立停因引用，携带 at、expires。常驻，过期撤销可用性，不能清除锁存 |
| `integration:decisions` | Stream | Integration | 字段 json，一次判定一条，含 decision_id、识别引用和消费时刻。建议近似 120,000 条，另计到期复核频率 |
| `media:sample:<writer_id>:<scene_version>:<lidar_scan_id>` | String | 采集归档器 | 原始时间、图像与点云文件引用、片段内偏移、原图尺寸、摘要和可用性。窗口保留。无独立扫描不建此键 |
| `led:current:<source>` | String | IPC 屏幕适配器 | sent 和 readback 分键，TEST 可用 simulation。存元数据和帧引用。按自身截止判断，不能把一条来源更新成另一条 |
| `led:frame:<stream>:<source>:<led_seq>` | String | IPC 屏幕适配器 | 不可变元数据和像素引用，保留机位、任务、rev、phase、target、at、expires、校验值。历史回读不能覆盖实发 |
| `ips:latest` | String | IPS 投影进程 | 最后一份减敏关联快照，建议 PX 200。无效状态覆盖旧快照。丢失只表示暂不可读，不能解释为停因解除 |
| `ips:frame:<run_id>:<seq>` | Hash | IPS 投影进程 | field=decision_id，value=该次判定的关联记录，含结果和裁决各自的 Stream ID，以及必要的历史摘要。窗口保留 |
| `ips:timeline:<run_id>` | ZSet | IPS 投影进程 | score=consume_ms，member=固定宽度 seq 与 decision_id 的组合。按消费时刻检索，同毫秒按唯一 member 排序 |
| `ips:runs` | ZSet | IPS 投影进程 | score=启动毫秒，member=run_id。机位内列举运行，不能跨域扫描 |
| `ips:run:<run_id>` | String | IPS 投影进程 | 运行上下文、时基、起止、主通道、总周期、独立扫描数、有效位置数、缺口与收尾状态 |
| `ips:checkpoint:<consumer>` | String | IPS 投影进程 | 记录分源游标和最后完整关联位置。落库后再确认消费，重启先补 pending，后追新记录 |

IPS 投影进程和只读查询服务使用不同账户。投影进程只写 `ips:*`，对上游业务数据没有写权。生产与回放不得共享凭证。分源历史证据通过引用关联，禁止将整份点云、原始视频或每周期的多份完整识别 JSON 再复制到索引。

### 5.2 Integration 裁决记录与单帧关联示例

**数据传递顺序**　AVFusion 发布结果，Integration 从 results 读取 payload 和条目 ID，复核后写 integration:decisions 和 integration:current。另由 IPS 投影进程读取两条流，组合第 5.2 节示例。裁决写入时尚未取得自身的 Stream ID，由投影进程读取时填入 decision_entry_id。禁止为等候图像、点云或回读而延迟安全裁决。

| 裁决记录字段组 | 必填字段与空值约定 |
|---|---|
| 身份 | decision_id、airport_code、stand_id、stream、input_rev、output_rev、instance_id、writer_id、scene_version、activation_id、config_version、phase、turn_id。无识别输入时 instance_id、writer_id 可为空。不同修订须补 causation_event_id |
| 量测引用 | run_id、seq、result_entry_id、position_at_ms、expires_ms。无输入的独立停止事件允许整组为 null，保留事件号与触发来源 |
| 结论 | consume_ms、decision_expires、usable、reason_codes、stop_required、screen_intent。stop_required 保留独立外部停止输入，screen_intent 单列最终显示意图 |
| 计算结果 | distance_raw_m、over_m、lateral_pilot、rel_heading_deg、approach_speed_mps、approach_speed_valid。无效项传 null，速度有效位为 false。另存配置、误差报告及关联停因引用 |

没有识别引用的停止事件只进入裁决流、当前状态与事件日志，不创建虚构的 ips:frame。其优先级高于仍在缓存的历史测量。投影时同时核对 integration:current，立即停止要求生效时撤下旧引导内容。

以下为 `ips:frame:avf-sim-01:1224` 的一个 Hash 值。P 取 DEMO/B17 测试域，field 为 `dec-1224-01`。时间来自受控回放，Stream ID 为独立的写入游标。投影记录将识别顶层 writer_id 归到 source.writer_id。G507 仅为参考图标签。A320-200 是本例明确选取的仿真子型号，未声明该型号已获生产核准。

```json
{
  "schema":"vdgs.ips.frame.v1","domain":"TEST","replay_id":"replay-001",
  "airport_code":"DEMO","stand_id":"B17","case_id":"IN-01","elapsed_ms":12000,
  "config_version":"cfg-sim-03","activation_id":"act-sim-03","scene_version":12,
  "calib_version":3,"config_hash":"demo-b17","models_version":"demo-models",
  "stream":"ipc-sim-1","input_rev":43,"output_rev":43,"phase":"TRACK",
  "turn_id":"T-B17-01","arrival_id":"A-B17-01","departure_id":null,"occupancy_id":"O-B17-01",
  "instance_id":"avf-sim-instance-01",
  "run_id":"avf-sim-01","seq":1224,"result_entry_id":"1798521692037-0",
  "decision_id":"dec-1224-01","decision_entry_id":"1798521692043-0",
  "source":{
    "writer_id":"w7","sync_frame_id":1224,"lidar_scan_id":1224,"video_frame_id":1224,
    "scan_end_ns":"1798521692000000000","exposure_ns":"1798521692000000000","pair_skew_ms":0,
    "media_ref":"media:sample:w7:12:1224"
  },
  "track_id":"AC-002","family":"A320","subtype":"A320-200","target_status":"MATCH",
  "active_stop_line_id":"S2","display_line":"L2","y_stop_m":4.0,
  "contact_s_m":[-0.22,15.76,0],"reference_id":"NLG_CONTACT","reference_point_s_m":[-0.22,15.76,0],
  "position_at_ms":1798521692000,"expires_ms":1798521692100,"position_valid":true,
  "at":1798521692035,"expires":1798521692200,"consume_ms":1798521692040,
  "decision_expires":1798521692101,"usable":true,"reason_codes":[],
  "stop_required":false,"screen_intent":"GUIDE",
  "distance_raw_m":11.76,"over_m":0,"lateral_pilot":0.22,
  "heading_s_deg":-90,"rel_heading_deg":0,"approach_speed_mps":1.47,
  "approach_speed_valid":true,"stationary":false,
  "led":{"source":"simulation","target":"LED-B17","seq":1224,"screen":"GUIDE",
         "at":1798521692040,"expires":1798521692101,"display_distance_m":12}
}
```

**同帧再次复核**　到 `1798521692101`，原始识别消息尚在有效期内，位置已达 101 ms。若依然依赖该位置，Integration 新增 `dec-1224-02`，原因 G215，保留同一 run_id、seq、result_entry_id 与原始采样时间。新判定的 usable=false，撤销距离、横偏、速度及位置标记，单独留存停止要求。不得覆盖第一条历史判定、重发旧测量或伪造 STOP 屏幕回读。

若同一决策推动业务阶段变化，input_rev 是原识别所引用的修订，output_rev 是已提交的新修订。必须带有此次命令或事件的因果引用。通常二者相同。不得将旧 rev 的测量任意拼给更新后的任务。

## 6. 写入流程与一致性

### 6.1 外参与配置联合切换

**候选冻结与事件记录**

Calibration 先归档求解输入及证据，按机位和版本检查 `calib:candidate:<calib_version>`、`calib:latest` 和 `events:calibration`。在同一提交中创建只写一次的版本、更新最近成功候选并追加 `evt.calib_completed`。可在专用连接上 WATCH 候选和最新指针后读值比较，确认无并发冲突再 MULTI/EXEC，逐项核对回复。同一版本和相同原文重试只返回原记录，旧版不回退 latest，同版异值拒绝。已写状态与事件不一致时停用该次发布，按原消息号对账。拒识仅归档证据和失败事件，不写候选。

**配置生效与审批切换**

| 步骤 | 操作 | 失败处理 |
|---|---|---|
| 1. 暂存 | Load Scene 根据已冻结候选登记不可变 bundle。审核端逐线出具报告，经 cmd.calib_approve 提交，Load Scene 保存审核引用 | 同版不同摘要拒绝。拒识保留上次候选，不改生效指针 |
| 2. 准备 | 退出引导后取得一次性许可。准备新 SHM 段和完整静态键。建议在同库 `stage:<request_id>:<原键后缀>` 暂存，设清理时限 | 预检键类型、可用内存、许可时效、全部依赖摘要、版本和审核结果。失败只清理本次暂存 |
| 3. 比较 | 由同库受控提交函数在写前检查许可与请求的截止、config:active、dynamic:current、runtime:shm_meta、validation:current、候选、审核及本次暂存键。比较旧 activation_id、stream/rev、scene_version、请求号 | 比较冲突或许可过期，重新读取权威状态。一次许可不能并发激活任务 |
| 4. 提交 | 同一主库原子切换整套 static、active、批准外参、任务版本引用与 SHM 元数据。写新批次和场景代，validation 置 PENDING、verified_config_hash 置 null。消费许可并写回执和 outbox | 整组 Hash 整键替换，避免遗留旧 field。若通过 RENAME 切换暂存键，必须同批 PERSIST 清除随键继承的 TTL。空可选 Hash 显式移除旧键 |
| 5. 验证 | 提交后发布新代帧，旧段等待读端退出。复核独立验证报告，比较当前批次后原子登记 VERIFIED、报告和待发事件 | 回执丢失按原请求号查结果。未就绪、配置漂移、审核失效或提交结果不明确均保持禁用并对账 |

许可的业务互斥由 Integration 保证，提交入口须在服务端复核许可截止与代际。SHM、外部 MQ 和文件不参与 Redis 原子提交。纯配置变更只允许复用依赖未变的已批准外参及其回执。若外参变化则改变整包版本，发布 `evt.config_changed` 与 `evt.calib_approved`，下游按 scene_version 去重重挂。验证通过发送 `evt.config_validated`，消费者重读状态。

### 6.2 任务提交与恢复

1. 接收请求时校验来源身份、机位、版本、预期修订、有效期和内容摘要。先持久化幂等结果与待发信封，再由派发器转发给 Integration。
2. 对 `evt.task_committed` 检查来源和完整快照。只接受同 stream 的下一修订，重复同内容不重新执行。版本跳跃、IPC 重启或首次启动，暂停沿用旧结果，通过 `cmd.task_query` 请求权威快照。禁止比较 stream 字符串新旧。
3. Load Scene 在一次比较提交中更新 task:revision、dynamic:current、回执及 outbox。若目标被激活、撤销或替换，同时写新 scene:epoch、更新 runtime:shm_meta.scene_version，发 `evt.aviation_switched`。未换代也须让识别回显新 rev。
4. 派发失败使用原 msg_id 重试。诊断解除沿用业务 event_id，使用新 msg_id。轨迹复位、进程恢复、告警已读均不清除独立停因。急停、近距丢失等处置以 Integration 的现场复核结果为准。

### 6.3 识别发布与消费

按 [AVFusion §5.1](vdgs_avfusion_recognize.md) 同批写入流、快照和游标。下面是写入模板，尖括号表示客户端传入的参数，不能把占位符原样写入生产。先将 3.0 完整对象序列化一次，两处使用相同字节。cursor 用于处理响应丢失和乱序。

```text
WATCH <P>runtime:recognizer <P>config:active <P>dynamic:current
WATCH <P>validation:current <P>runtime:shm_meta <R>cursor
MGET <P>runtime:recognizer <P>config:active <P>dynamic:current <P>validation:current <P>runtime:shm_meta <R>cursor
# 客户端核对实例、版本、业务修订、序号和采样时效。冲突 UNWATCH 并丢弃迟到结果。
MULTI
XADD <R>results MAXLEN ~ 120000 * payload <payload_bytes>
SET <R>latest <payload_bytes> PX 200
SET <R>cursor <instance_run_seq_digest_json>
EXEC
```

- 上述 WATCH 在同一专用连接执行，监视区间只覆盖提交前校验和写入，模型计算放在区间外。取得 EXEC 第一项返回的 Stream ID 后随消费记录保存。普通 MULTI 无法把 XADD 的返回值传给同批 SET，因此 cursor 在该实现中只存实例、run_id、seq 与原文字节的 SHA-256 摘要 payload_digest。若要求游标同批保存条目 ID，改用受控的短脚本，在脚本内取 XADD 返回值。
- 同一 run_id 下只接受递增 seq，跳号留痕，同号同摘要重试不再 XADD 或刷新 TTL。同号异值、旧写者、跨代结果拒绝。新进程必须先拿到新实例授权。提交前发现无新扫描时仍按周期发布无效包，不能沿用上次测量。
- EXEC 因 WATCH 冲突未执行时，核对截止再决定是否重试。某条命令执行出错时，其他命令可能已经生效。逐项检查回复，双写不一致或连接中断先查 cursor、latest 和流尾，用 run_id、seq、摘要对账。未能确认一致时停用该结果，不提升旧记录。参见 [Redis 事务与错误处理](https://redis.io/docs/latest/develop/using-commands/transactions/)。
- 每周期最多一条识别发布。Integration 依据实际消费时刻独立判断，不等下一帧才撤下失效量测。接收结果时保留对应 Stream ID。超时若没有可引用的结果，记录独立设备或判定事件，识别引用写 null，不虚构 seq。

## 7. 读取规则与 IPS 查询示例

### 7.1 在线读取

1. 读取 `config:active、calib:active、dynamic:current、validation:current、runtime:shm_meta、runtime:recognizer` 和本帧结果。对 Hash 只取目标子型号、目标线与策略 field。核对审批和报告后，再读活动指针、业务修订、实例与验证记录。前后不一致时丢弃组合，重新读取。
2. 识别位置仅在采样、发布、裁决和当前使用时刻依次有序，且各自未过期时可用。位置允许 `0 ≤ now_ms − position_at_ms ≤ 100`。消息要求 `at ≤ now_ms < expires`，判定要求 `consume_ms ≤ now_ms < decision_expires`。整数毫秒转换为排他截止可用 `min(expires, decision_expires, expires_ms + 1)`，还要独立校验其他证据。
3. IPS 只读服务返回快照及截止时间。浏览端到期撤下数值，不能通过刷新卡片重置采样时刻。若无法确认当前时钟误差或网络延迟，只允许标明历史或延迟模式。停止要求、设备通信和实屏反馈独立显示，不能从缺帧推断已经停止。
4. IPS 投影进程以 decision_id 幂等写 Hash 与 ZSet，再更新最新快照。旧判定可补充历史，但必须比较权威修订和同修订内的消费顺序，禁止覆盖较新的 latest。已过期或跨域结果不能重新成为实时值。

### 7.2 按机位、时段和原始帧检索

以下为只读 Redis 命令，示例键来自第 5 节的隔离域。检索结果决定下一步参数。示例不会自动创建测试数据。

```redis
GET vdgs:test:replay-001:scene:DEMO:B17:ips:latest
ZREVRANGE vdgs:test:replay-001:scene:DEMO:B17:ips:runs 0 9 WITHSCORES
ZRANGE vdgs:test:replay-001:scene:DEMO:B17:ips:timeline:avf-sim-01 1798521692000 1798521692101 BYSCORE LIMIT 0 100 WITHSCORES
HGET vdgs:test:replay-001:scene:DEMO:B17:ips:frame:avf-sim-01:1224 dec-1224-01
HGETALL vdgs:test:replay-001:scene:DEMO:B17:ips:frame:avf-sim-01:1224
XRANGE vdgs:test:replay-001:scene:DEMO:B17:recognize:test:replay-001:results 1798521692037-0 1798521692037-0 COUNT 1
XRANGE vdgs:test:replay-001:scene:DEMO:B17:integration:decisions 1798521692043-0 1798521692043-0 COUNT 1
GET vdgs:test:replay-001:scene:DEMO:B17:media:sample:w7:12:1224
GET vdgs:test:replay-001:scene:DEMO:B17:scene:epoch:12
```

时间索引 member 约定为 `20 位十进制补零的 seq + 冒号 + decision_id`。同毫秒多条判定分页需携带上次 score 和 member，不能只把时刻加一。Hash 返回顺序不代表消费顺序。按时段检索用毫秒作 score，不以纳秒作浮点 score。条目已裁剪且没有冻结证据时返回 `HISTORY_GAP`，不能从 latest 补帧。参见 [Redis ZRANGE](https://redis.io/docs/latest/commands/zrange/)。

### 7.3 消费组与回放收尾

Integration、IPS 投影和证据归档各用独立消费组。同组内的消费者分摊任务。首次启动选择明确的起读水位，不能在重启时反复从 `$` 跳过积压。以已保存的业务结果和 Stream ID 去重，关联数据写妥后再 XACK。消费者失效后检查 XPENDING，按确认的空闲阈值使用 XAUTOCLAIM 接管。积压恢复先处理历史，实时有效性仍按原时钟核对。参见 [XREADGROUP](https://redis.io/docs/latest/commands/xreadgroup/) 与 [XAUTOCLAIM](https://redis.io/docs/latest/commands/xautoclaim/)。

回放末帧以主通道最后有效索引为准。收到 `evt.playback_finished` 后，各指定消费者报告 `evt.playback_drained`，携带 replay_id 对应的 run_id、writer_id、consumer_id、last_sync_frame_id、status（COMPLETE 或 INCOMPLETE）和 missing_ranges（闭区间数组）。全部对账后封存运行索引。无有效主扫、缺帧、超时或读端未确认均标记不完整。回放暂停时虚拟时间冻结，Redis 的真实 TTL 仍会走动，所以暂停后按历史键恢复，不能依赖 PX 200 的 latest。

## 8. 监控字段与空间语义

| 查询项 | 原始依据 | 约束 |
|---|---|---|
| 机位、计划与帧号 | 运行上下文、任务修订、结果 seq、elapsed_ms | 计划和实测机型分列。实际相对时刻按运行时间轴读取，不能拿 seq 除以 20 |
| RGB 与三维点云 | 媒体索引、视频号、扫描号、冻结的内外参 | `pair_skew_ms=(scan_end_ns−exposure_ns)/10⁶`。先用原始纳秒比较绝对值 ≤ min(配置,35 ms)。若列名为“相机减激光”，显示符号相反 |
| 鼻轮局部 | nose_gear.contact.point_s_m、原图 xyxy、投影证据 | 接地点为双胎轮轴中点沿地面法向的投影。单胎、支柱或地面无效时不外推。放大区域沿用同一原图变换 |
| 机型识别 | aircraft.type 与 target_check | 显示系列、核验子型号和证据有效期分开。算法 OK 不等于自动停准 OK |
| 距线和越线量 | 核准参考点 p、目标点 y_stop | `d=p.y−y_stop`，`over_m=max(0,−d)`。未取整值用于判定，失效返回 null |
| 驾驶员横偏与航向 | p.x、aircraft.heading_deg | `lateral_pilot=−p.x`，左负右正。`rel_heading_deg=wrap180(heading_s_deg+90)`，对正为零 |
| 接近速度 | motion.approach_speed_mps 与有效位 | 取 −vy，保留正负，非地速。速度未知不等于停稳 |
| 屏幕证据 | Integration 及 IPC 的 led:frame | 核对 stream、rev、config、gate、target、task、phase、seq、来源和截止。D101 四色索引原始 81,920 B。实发、回读、仿真分别留证 |

固定 S 系原点为中心线和第一条停位线的地面交点，+Y 朝机坪，+X 为面朝机坪时的右侧，+Z 向上。目标线切换不平移原点。若使用其他核准参考点，按 [Calibration §2.2](vdgs_calibration.md) 由 `p=g+Rz(heading_s_deg)·offset_body_m` 换算。所需航向无效或偏移未经验证时不得导出距离。

**参考图复算**　B17 演示假定鼻轮为零偏移参考点。由 Y=15.76 m 与剩余 11.76 m 反推 L2 的 Y=4.00 m。X=−0.22 m 对应右偏 0.22 m。S 航向 −90° 对应相对 0°。接近速度 1.47 m/s。距离大于 3 m 时模拟引导屏向上取整为 12 m。此处 L2 映射到 B17 的 S2，禁止借用 346 的 S2=12.50 m。真实屏幕内容必须来自实发或回读。

## 9. 运维、容量与权限

### 9.1 容量计算

| 估算对象 | 单机位假设 | 结果与建议 |
|---|---|---|
| 识别结果流 | 20 Hz，120,000 条，平均 4 KiB | 净载荷约 468.75 MiB，名义窗口约 100 分钟 |
| 裁决流 | 20 Hz，120,000 条，平均 1 KiB | 净载荷约 117.19 MiB，重复消费复核会缩短窗口 |
| IPS 历史摘要 | 假设每条 2 KiB，保留 120,000 条 | 净载荷约 234.38 MiB，另计 Hash、ZSet、媒体索引和键开销 |
| 原始雷达 | 假设每秒 345.6 万点 × 24 B | 约 82.94 MB/s，直接使用 SHM 和录制文件，不复制到高频 Redis 流 |

上述三类结构化数据合计约 820 MiB 净载荷，未计分配器、索引、复制缓冲、持久化和峰值。按实际样本使用 MEMORY USAGE 与 INFO MEMORY 测量，再按并发机位数核定容量。每机位每日 1,728,000 个 20 Hz 周期，不能把内存窗口承诺为长期留存。

`MAXLEN ~` 近似裁剪不保证未确认条目永远保留。监控组积压和最老可读 ID，超过窗口记录缺档。计划长期保留的测试运行在裁剪前导出不可变证据包和校验清单。IPS 帧 Hash、媒体引用和时间索引按统一水位批量清理，先清索引再释放无引用对象。不可只给 Hash 设置 TTL 而留下永久悬空索引。审计与锁存记录不得跟随高频窗口淘汰。参见 [Redis XADD](https://redis.io/docs/latest/commands/xadd/)。

### 9.2 持久化与恢复

- 建议在线实例使用 `maxmemory-policy noeviction`，预留写入空间并监控拒写。容量不足时优先停用非必要历史扩展并告警。关键状态写入失败或状态未知时，撤销依赖它的可用性。参见 [Redis 淘汰策略](https://redis.io/docs/latest/operate/oss_and_stack/management/eviction/)。
- 建议启用 AOF 加周期性 RDB 备份。若取 `appendfsync everysec`，故障时可能损失约一秒写入。业务方须核定可接受的数据损失及恢复时间。Redis 恢复后需从 IPC、原始证据和配置包对账，严禁凭恢复出来的 latest、空停因集或过期能力声明直接续引。参见 [Redis 持久化](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)。
- 运行监控分别记录实际扫描率、发布率、有效位置率、扫末到消费 P99 与最大值、最长断档、时钟失锁、重复扫描、错配、Redis 提交时长、流积压、媒体缺失和跨代拒绝。20 Hz 试算为相邻扫末 50 ms、扫末至 Redis 提交 42 ms、后续消费及误差 8 ms，余量为零。55 ms 间隔下提交预算只剩 37 ms。须联合实测。

### 9.3 最小写权

按机场、机位、运行域、服务身份配置 ACL，按第 3～5 节逐键授予读写。使用独立账户执行部署、消费组创建和恢复，普通服务不持有全库管理权限。生产与 TEST 的密钥分开。参见 [Redis ACL](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/)。

| 角色 | 权限边界 |
|---|---|
| Load Scene | 只写场景、激活、验证、任务投影、采集元数据、待发记录及本端事件。切换入口专用身份消费许可，不能伪造审核人 |
| Calibration / 审核端 | Calibration 只写候选与本端事件，审核端经批准接口提交意图。双方均不得直接写 active |
| AVFusion / 监管端 | AVFusion 只写本域 R 下的结果、能力和游标及本端事件。监管端独占识别实例声明 |
| Integration / IPC | 分别写业务裁决、锁存和屏幕反馈。外部 603 adapter-v1 保持只读 |
| IPS 投影 / 查询 | 投影端可消费指定流并维护组游标，只写自己的索引。查询端仅 GET、MGET、HGET、HMGET、HGETALL、ZRANGE、ZREVRANGE、XRANGE 等获准只读命令，禁止接触连接密钥与执行通路 |

## 10. 联调验收清单

以下为应执行的验收用例，不代表已通过现场压测或设备验证。

| 编号 | 输入或故障注入 | 期望结果 |
|---|---|---|
| R01 | 同机位生产与两次回放并行 | 前缀、身份、主题、SHM、游标和结果互不污染 |
| R02 | 同一批准重复提交，旧整包回滚 | 同一请求最多切换一次。回滚分配新批次，旧 VERIFIED 不生效 |
| R03 | 外参相对矩阵冲突、端点缺测、配置同版异值 | 禁止激活，保留原始候选和逐项差异 |
| R04 | CHECK 与 TRACK 复用同一 stream/rev | 同号异值阻断，必须重新读取权威快照 |
| R05 | 旧写者重发、空周期、10 Hz 重复读槽 | 不新增独立量测。缺扫时位置和速度清空，保留周期序号 |
| R06 | 配对差 35,000,000 ns 和 35,000,001 ns | 当配置为 35 ms 时前者通过，后者断开视频关联 |
| R07 | 同帧年龄 99、100、101 ms，Redis 键仍在 | 前两项仅通过龄值检查。101 ms 位置失效，历史判定可查，不沿用旧距离 |
| R08 | 进入 25 m 未核验，后来 MATCH | 同任务 G203 保持锁存。急停等独立停止原因优先 |
| R09 | 最后 2 m 横偏 ±0.50、±0.51 m，叠加丢失 | 等值不单独触发大于门限，超限报 G214。近距丢失 G213，未知占用不得清空 |
| R10 | 停后再动、重复撤挡、跨日迟到计划 | 原停准资格撤销，历史不改写。离港只建一次，归属冲突独立保存 |
| R11 | 流裁剪、ACK 前崩溃、EXEC 部分报错 | 先对账再重放，不重复提交。缺档显式返回，不能从最新帧补历史 |
| R12 | 屏幕无反馈、错误目标屏、过期后重放 | 不显示伪回读，不推断 STOP 已点亮。保留独立安全状态 |
| R13 | 回放 EOF 早于消费完成、末索引被覆盖 | 等待并核对 drained，缺失区间入账，结果标记不完整 |

**实施顺序**　按上表准备隔离实例与受控样本，先验证配置切换、实例授权、结果发布和到期撤销。再对接 Integration 的裁决、回放收尾和屏幕证据。故障注入及容量压测须保留输入、实际输出和拒绝原因。
