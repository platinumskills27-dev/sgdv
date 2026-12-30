# Trial29 集成模块设计与接口 · 修订 3

Trial29/decide.sh D 输出 D/decisions.jsonl，每 seq 一行，顶层按 §5.2，真实 usable=false、allowed=[]。读 simulation 对象（未核准仿真），含 source_seq、video_frame_id、lidar_scan_id、screen_intent、distance_raw_m、over_m、lateral_pilot、rel_heading_deg、approach_speed_mps、contact_s_m、active_stop_line_id、display_line、y_stop_m、reason_codes 及 screen:{template,title,distance_text,display_distance_m,lateral_text,bar_ratio,x_norm,y_norm,arrow,advisory,primary,secondary,color,symbol}。arrow=LEFT/RIGHT/NONE，color=YELLOW/RED/GREEN，symbol=AIRCRAFT/STOP/NONE，文本为字符串或null。20 Hz 空周期仅保留未过期模拟样本，不续期。

入口限定 wellocean 的 ~/mingqi_workspace/VDGS/Trial29/decide.sh /dev/shm/trial29/0001，末级 0001 至 0010。等 Load、AV 都写完 done，保留 16379 的上下文、候选及 results。AV 的 infer.md 运动、时间和投影约定可用，不增加必填字段。

## 评审结论与边界

依据 vdgs_redis.md §5、7、8，vdgs_avfusion_recognize.md §5.6、5.7、6.4，vdgs_load_scene.md §3.4、截图及本轮 cal.md、load.md、infer.md。原接口有三处不适合直接套用。

1. 示例 B17 的 L2 和示例 346 均不能作为本轮数据。启动时冻结 case、plan、标定候选和 Load 运行身份。计划只进集成，planned_type 永远标作计划，target_stop_id 整数 n 唯一对应本机位 S<n>，显示 L<n>。以该条 template_y_m 作模拟目标，observed_y_m 单列，不平移坐标，不就近猜线。找不到、重复、跨机场或跨代则拒绝。固定 S 为面向机坪时 X 右、Y 向外、Z 上。仅模拟采用零偏移双胎接地参考。
2. 缺少审批、业务快照、有效核验、误差报告与独立安全凭证。正式层严格拒绝引导，screen_intent=STOP 表示保护性意图，stop_required 仅记独立停止，未知观测单列，不伪造外部停止、现场指令、发送、回读、停准或 TOO FAR。正式距离等置 null。保留原识别原因、身份、原始时刻、量测引用和未核验状态。模拟从本次实际计划试算几何和显示，不假设 MATCH。到 25 m 未确认记录 G203，明确有效不符锁 G202，同任务后到结果及换轨不得抹除。保护判断与屏幕演示分列。模拟不越过实际独立停止，G214 近线横偏超限与接地丢失保护仍生效。
3. 10 Hz 实测与 20 Hz 提交分开。每条由本次 Redis results 的 payload 和条目 ID 直接关联并逐字节核对 results.jsonl。按回放虚拟发布毫秒消费，不用 Redis ID 作测量时钟。顶层保留源空周期和值空缺。simulation 仅在预定空周期、先前样本仍新鲜时展示上次屏幕，held=true、source_seq 和帧号仍指原样本。无新样本不累计计数。实际扫描无接地、跨轨或时间无效时立即清除，不预测。截止取消息 expires 与 floor(scan_end_ns/10⁶)+101 较早者，排他。先于下次更新的失效另记复核，保留源引用，G215 清除量值。无新扫描不能解释成目标丢失。

## 显示协议

- simulation 为独立 TEST 对象。valid 表示可试算几何。无实测时 contact_s_m、距离、横偏、速度、航向等为 null。同步检验用原始纳秒，配对误差至多 35 ms。实测 P 的 d=P.y−y_stop_m，越线量 max(−d,0)，驾驶员横偏 e=−P.x，右正，航向为 wrap180(heading_deg+90)。速度只读 preview.motion 的 −vy，无速度不推断停稳。已进入最后 2 m 后丢失为 G213，最后 2 m 横偏绝对值严格大于 0.50 m 为 G214，到线或越线显示 STOP。无批准速度能力上限、静止条件与误差预算，不计算 G207 和停准判定。
- screen.template 与 screen_intent 同值。WAIT 用于初始待测，CAPTURE 为距离 >40 m，AZIMUTH 为 (25,40]，GUIDE 为 (0,25]，STOP 为停止或保护。超过 80 m 仅等待。title 是计划机型，primary 和 secondary 为主辅文本，距离和横偏带单位，未知为 null。YELLOW 配 AIRCRAFT，等待无标志为 NONE，RED 配 STOP，GREEN 保留不用。T 形标记只在 AZIMUTH 和 GUIDE 显示。r=clamp(d/25,0,1)，bar_ratio=r，飞机位置 x_norm=0.5+0.30·clamp(e,−1,1)，y_norm=0.34+0.4r，相对图符区域取值。横偏文本为 L 或 R 加绝对值，微偏保留方向。
- 距离仅 GUIDE 显示。按未取整值判断，3 m 外向上取整米，(0,3] 向上到 0.1 m。箭头为修正方向，右偏向 LEFT。演示启用线 0.25+0.01·clamp(d,0,25) m，回中阈值低 0.05 m，连续 1 秒撤销，换侧超限立即反转。G206 到 10、20、25 m 各右闭段分别达到 2、3、4 m/s 时 advisory=SLOW，严格低于限值减 0.1 持续 1 秒才解除，换段重计。断测清空图符，重置连续计时。以上只供回放演示。

## 证据与发布

仅 127.0.0.1:16379/0，P 和 R 同 load.md 与 infer.md。P 下只写 integration:decisions 流的 json 和常驻 integration:current。禁止写 LED、业务激活、IPS、识别或控制。decisions.jsonl 含 1800 条基础判定，decisions.events.jsonl 为额外到期复核，decision.done.json 最后交付计数与摘要。两文件均为原裁决，decision_entry_id 由 IPS 读取流后补。发布前核对上下文、来源、行数、帧序、审批边界和已有输出。整批事务提交，重试核对原记录，不重复追加，不续期，冲突拒绝。仅代表历史演示，不能用于验证现场时延。

### 对齐补充

AV 已确认另有 preview.position_at_ms、preview.position_expires_ms，接地实测时按扫末和加 100 的含端点截止复核，顶层 position_at_ms、expires_ms 均保留 null。无独立外部停止时 stop_required=false 只表示未接到明确要求，safety_known=false，不能解释为安全。已检测的独立停止本批内保留，无授权解除入口。到期事件仅在上一屏仍被依赖时发生，同毫秒到达全新结果可直接替换。历史记录不得当作当前状态消费。

### 修订 2 · 失效保护和证据

到期复核只针对仍显示有效量测的样本，失效后不再将原显示标为 held。到期事件的 position_at_ms 与 expires_ms 在正式层仍按未核准原值为空，simulation 另记原始测量毫秒和原截止供追溯，去掉位置、方向和速度。若临近关闭前仍有仿真值，补最后一次失效判定。实测丢失后若无独立安全距离证据，维持模拟 STOP 至独立量测恢复，正式保持关闭，不将其标为现场恢复。换轨及超过连续间隔时清空显示计时器。CAPTURE 显示无方向飞机，标题仅表示计划机型。decision.done.json 给出每类模拟屏按独立扫描的统计和正式可用计数。

### 修订 3 · 联调收尾核验

现已对照 Load、AV 实现与 IPS 打包器。按 infer.done.json 强制核验 SHA-256、实例、1800 条和无缺口回执。禁止在本前缀已有 active 或业务快照时运行。每行复核新 S 轴向、标定摘要、空周期标志与提交时序。正常空周期不得掩盖独立停止或其它输入故障。以 UTC 虚拟时间计算秒级滞回。使用试验任务的 replay_id 和源 run_id 为判定提供唯一边界，原 turn_id、arrival_id 无则依然为空。G203 标出触发时的试算距离和仅预览来源，禁止将该试算当成正式测量。没有外部停因解除授权，不从未观测反推解除。采集先行完结，运行过程不要求上游租约仍在。决策文件与流完整核验后发布收尾标志。

## 验收

在 wellocean 的 Trial29 目录执行 ../Calibration/src/.venv/bin/python -B -m unittest test_decide。边界用例包括 B17 复算、取整切换、接近速度阈值、箭头回中、25 m 锁存、近距丢失、停止优先级、同步和位置龄、完整 1800 周期、异实例和幂等冲突。执行 ../Calibration/src/.venv/bin/python -B check_decisions.py /dev/shm/trial29/0001 对本次产物只读复核，检查归档、两条流、当前值、逐次来源与公式、图符和实测统计。结果不作为配准精度、停靠安全或现场时延证明。

## 0001 联调已通过 · 允许 LoadScene 收尾

0001 已完成集成并验收，decision.done.json 已写，Load 可由 LoadScene 收尾。1800 条，900 独立扫描，439 有效试算，403 速度，WAIT 410/CAPTURE 19/AZIMUTH 87/GUIDE 333/STOP 51，SLOW 9，正式 usable 0。首次 GUIDE seq 1093，S2 模板1.304，观测1.3086。Redis 流和两份 JSONL 一致。可继续打包和调度。 线程回信工具报连接失败，以本页和 D/decision.done.json 通知。后九例由总调度运行，集成不另行启动。

0001 有 440 圈实测接地、404 个速度。最后第 900 圈具备接地点与速度，但无同步图像，按 PAIR_INVALID 清空屏上量值，故可显示的仅为 439 圈和 403 个速度。第 1093 周期距线约 24.9334 m，机型未核验锁存 G203。51 圈 STOP 均为保护显示，其中 39 圈缺接地且不具安全距离证据，11 圈近距缺接地，1 圈近距缺配对。没有自动停准结论。每圈提交龄为 1 ms，下一次提交恰好在上次排他截止到达，此例没有中间到期复核事件，文件为空。再次执行同入口并核验，流长度仍为 1800，decisions.jsonl SHA-256 为 6888411bb68c19a08b48ea47ec00e0b09d4f59f88fd81efee9d7e5fa5b44d1f3。
