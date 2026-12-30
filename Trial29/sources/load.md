# LoadScene 2.0 · Trial29 隔离预览修订

本修订落实《vdgs_load_scene.md》接口修订 2 和《vdgs_redis.md》V1.1。试验限定 ZHEC_TEST10_20261228 十例。原协议未规定离线逐帧反压、已录制整圈时钟或无审批情况下的启动入口。为避免旧协议误读、消费覆盖和预览误放行，本节仅在 Trial29 生效。

## 调度与发现

1. 等 D/input.ready 和 D/calibration.json，执行 `~/mingqi_workspace/VDGS/Trial29/load.sh /dev/shm/trial29/0001`。只接受一个绝对路径，末级为 0001 至 0010。读取 case.json、camera.json、angles.csv、fire.csv、rgb.mp4、OT128.pcap、inputs.sha256 及候选。计划由集成读取，Load 不转发计划、目标线或机型。禁止向加载器传入其他目录和 Redis 实例。
2. Redis 固定 `127.0.0.1:16379/0`，`P=vdgs:test:<replay_id>:scene:ZHEC:<stand>:`。`replay_id=t29-<四位编号>`。读取 D/load.ready.json 得到 P（namespace）、origin_ns、scan_count、writer_id、scene_version=1、activation_id 和 stream（均 preview-<replay_id>）、rev=1、instance_id、run_id、config_hash、bundle_id=avf-002、shm_meta_key。跨进程读取的纳秒、帧号为 JSON 整数，按 64 位解析。这里的 run_id 是识别运行号，控制信封 run_id 仍取 replay_id。
3. `P+trial:context` 对应 ready。`P+runtime:shm_meta` 与 `P+scene:epoch:1` 登记布局及不可变快照。仅从 D/calibration.json 读取候选，记录内容摘要。预览身份和修订号只用于对账，禁止作为业务激活。无批准外参、无已生效整包、无业务快照、无整机通过凭证，不向 config:active、calib:active、dynamic:current、validation:current 填入假状态。隔离测试监管器独占 `P+runtime:recognizer`，以宿主 UTC 毫秒续租，每秒刷新、3 秒到期，退出按实例撤销，不代表有效识别或放行。
4. 先准备三段，再发布布局和 ready。AV 读 ready 后挂载段。每次新运行须由调度方分配干净域，拒绝覆盖已有运行。收到 SIGTERM 仅撤销本进程自己的临时资源，保留试验记录。

## 逐帧时钟与数据

- SHM v2 全部置 TEST。按 §4 的 packed-le-192-ids 布局，索引每槽 256 B，载荷偏移 88/96 的视频与扫描帧号从 1 开始。雷达槽头 56 为完整扫末。视频按原始畸变 BGR8 4096×3000，雷达点为 24 B，坐标在雷达系。消费者从 metadata 的 channels.video.shm_name、channels.lidar.shm_name、sync_index_shm 读取 /dev/shm 下同名段。先后复核偶数锁、代、帧号和 TEST。
- 本批为 900 圈 10 Hz 固定格式 OT128。逐圈校验 900 个包、连续序号、方位角、包时间和模式。专用原生解码器按两块方位、校正表和发射表还原点，零距离无回波不输出。扫末用过滤前最后发射时刻。整圈边界为提交触发时刻，禁止读取下一圈数据补齐当前圈。视频曝光按 MP4 PTS 加首圈起点 origin_ns。触发时先提交时间已到的视频，再选择距扫末最近且偏差至多 35 ms 的已提交视频。首扫通常配视频 2，末扫无合格图像则只置雷达位，绝不复用旧图。不得将 900 次扫描扩写成 1800 次测量。
- 一次只允许一帧在途。每次 SHM 提交后 SET `P+trial:frame` 为 JSON，字段 `seq,sync_frame_id,writer_id,scene_version,ref_timestamp_ns,scan_end_ns,exposure_ns,video_frame_id,lidar_scan_id,valid_mask,last`。缺视频时帧号 0，曝光 null。AV 完成消费后 SET `P+trial:ack` 为本次十进制 seq 文本，1 至 900。仅当前帧确认才推进虚拟时钟。逐帧握手供离线核对，不能用于证明生产实时性。
- 最后一次提交带 LAST，消费确认后写 D/load.done.json，保留段直到 SIGTERM。超时、解码失败、时序损坏、监管失效或提前中断均不报正常完成。试验 ack 只确认取数，最终全量验收另核对识别结果、缺帧范围与消费者回执。

## 冻结与失败处置

- 启动读取场景代 1、外参版本 1 的未批准预览候选，按机场、机位、版本和标志校验，并与 P 下 calib:candidate:1 逐字段对照。候选在登记布局前发生变化时中止。调度端先核对 MQ 清单，Load 再逐一复核 inputs.sha256 中五个文件的 SHA-256。试验 config_hash 为 case、inputs（文件名到摘要）、calibration_sha256（候选文件原文摘要）、bundle_id、sync_layout 五项所成 JSON 的 SHA-256，ASCII 键排序、无多余空白。仅用于绑定预览输入，不是 §3.5 的已批准整包摘要。
- 每通道两个数据槽，同步索引 64 槽。单帧最多等待 300 秒，首次允许 3600 秒。确认错误或越号直接失败。P 下 trial:done 与 load.done.json 一致，含 replay_id、writer_id、last_sync_frame_id、total_sync_frames、video_frames、paired_frames、points、status、reason。COMPLETE 只说明取数已获确认。运行身份和布局在退出后保留供追溯，后续只读者不得把旧 ready 当作存活证明。
