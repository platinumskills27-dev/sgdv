# AVFusion · Trial29 隔离测试接口

本页补充 vdgs_avfusion_recognize.md §5.7，仅用于 ZHEC_TEST10_20261228。先等 Calibration 的未核准新 S 系候选及 Load Scene 的 load.ready.json。启动一次 `~/mingqi_workspace/VDGS/Trial29/infer.sh /dev/shm/trial29/0001`，末级只接受 0001 至 0010。只读 case.json、calibration.json、load.ready.json、load.done.json 和 Load 提供的 SHM v2。计划、旧预测和真值不参与感知。

## 输入与提交

- 测试 Redis 固定 127.0.0.1:16379/0。P 为 `vdgs:test:<replay_id>:scene:ZHEC:<stand>:`，R 为 `P + recognize:test:<replay_id>:`。测试上下文只读 P 下的 trial:context、runtime:recognizer、runtime:shm_meta 和 trial:frame。Load 负责监管租约。未核准校验只适用于隔离域，禁止把预览上下文当作生产授权。
- 每个同步帧读取同代 TEST 槽并校验。SHM 同步及源 ID 从 1 起。扫描 i 对应结果序号 2i−1，之前 2i−2 为空周期。回放时间 at=t_ms=origin_ns//1000000+(seq+1)×50，表示虚拟周期结束提交时刻。time_base=REPLAY_UNIX_MS。source 中原始纳秒为十进制字符串，曝光采用匹配视频的实际 PTS，末次无图时清空视频字段。processing_ms 单独记录处理耗时，握手暂停不代表设备实时性。
- 写 R 下的 capabilities、results（字段 payload）、latest（PX 200）及 cursor，流、快照和游标在同一事务更新。每周期写一行 UTF-8 紧凑 JSON，文件不含 Redis 外壳。每扫两次提交完成再 SET P 下 trial:ack 为扫描序号。最终 D/results.jsonl 共 1800 行，D/infer.done.json 含计数和摘要。遇错误保留失败信息，不追加或复用旧结果。
- 3.0 结果 run_id 是监管端签发的识别运行号。所有消息 mode=REPLAY，preview_only=true，approved=false。坐标采用新 S，+Y 向机坪，+X 面向机坪的右方，正对进位航向 −90°。旧模型输入外参和输出三维量双向转换，框尺寸不变。未核准不提供有效位置、核验、正式运动或安全结论。
- 观测位置读 nose_gear.contact.point_s_m（仅 MEASURED）。预览速度读 preview.motion.velocity_s_mps、preview.motion.approach_speed_mps（−vy），缺测为 null。按同一轨迹最多 5 个连续实测点，以扫末为时间做最小二乘，至少 2 个样本，不跨缺测或换轨。仅用于预览，不能自动判停。无独立观测的占用和阻挡保持未知。
- 接地点实测时 preview.position_at_ms 取原始扫末向下取整毫秒，preview.position_expires_ms 为其加 100（含端点），仅供模拟对时。正式 position_at_ms 和 expires_ms 始终为空。preview.nose_gear_projection 为未核准畸变原图试算，要求关联曝光和同轨平面速度，按短时匀速及航向角速度试算，缺项为空。正式鼻轮投影保持为空。

## 对账与错误

只接收 Load 发布的试验域和同一写端下的三段。同步槽、点云末帧、相机末帧独立核对。最后没有视频配对时仍允许完整点云推理。空周期的 processing_ms 为 0，扫描周期从开始读取 SHM 至准备序列化计时。消息 expires 取虚拟提交时间加 200 ms。无 IPC 机型目录时 models_version 为空，config 和 config_version 回显试验上下文 config_version。

最后确认 load.done.json 后，逐条比较流与文件原文字节、顺序和末游标。infer.done.json 仅在核对通过后发布，status=COMPLETE，result_count=1800，last_sync_frame_id=900，missing_ranges 为空，results_sha256 对包含每行 LF 的文件求摘要。流地址在 stream。异常时退出非零，向 stderr 报错，保留部分结果。已创建本次输出的进程会额外记录 infer.failed.json，标示最后确认扫描和尚未确认的范围。任何失败均不能凭部分文件声明完成。

## 部署与 0001 核对记录

wellocean 的 Trial29 目录含 infer.sh、avf29/、avf_deps/。依赖为 redis 8.2.1、rfc8785 0.1.4，入口使用 /data/AVFusion~/算法/环境/infer-venv 和冻结源码 0e3efe387348a39774459abdeb6328763861eeb6。模型组合 avf-002 在装载时核对权重、机型库和轮廓策略摘要。本地测试使用 pytest、fakeredis 和同一组接口依赖，运行 `python -m pytest -q test_trial29.py`。测试文件不随远端入口执行。

2026-12-29 首例 t29-0001 在隔离环境完成。识别运行号 `run-d5f0b2ae49fb4686`。全程 79.374 s，包含模型启动、离线握手和归档。900 圈扫描有 899 圈配对图像，最后一圈无图。900 次空周期单列。1800 条结果与流逐字节相同，序号 0 到 1799 连续，文件 SHA-256 为 `b4dbd377fc38f6666b6d35f4ebc3adbc011ccc27f83f60314bf9cb6cfdb554bd`。

| 观测 | 扫描数 |
|---|---:|
| 检出飞机 | 830 |
| 关联飞机视觉框 | 409 |
| 鼻轮三维框 | 725 |
| 双胎实测接地点 | 440 |
| 同轨预览速度 | 404 |
| 曝光时刻试算鼻轮投影 | 403 |

830 次飞机检出均未确认机型。其中 714 次轮廓信息不足，61 次视觉类别未覆盖全部候选，55 次在机型库内未匹配。现有机型库 34 个子型号，视觉头 13 类，本例自动放行能力清单为空。首个接地点在第 411 扫。单扫处理耗时中位数 37.99 ms、P95 89.89 ms，未证明实时性。仅验证接口与观测链路，未评估 5 cm 精度或判停。
