# VDGS LoadScene

Linux 上的 Python 场景加载和传感器分发服务。入口为 `python -m load_scene` 或 `load-scene`。配置与低频消息使用 Redis 和 Redis Streams，视频、点云和同步索引走本机 POSIX SHM。Python 负责调度，PyAV 解码视频，禾赛 C++ SDK 完成 OT‑128 组帧和点坐标计算，`native/bridge.cpp` 将结果写入 NumPy 提供的连续内存。

## 快速验证

使用 Python 3.12 以上、uv、Linux libatomic 和 Redis 服务器。当前工作区已准备好虚拟环境、仅供本机验证的 Redis 可执行文件和编译好的禾赛绑定。新机器需另行安装 Redis，例如 Ubuntu 的 `redis-server` 包。以下命令在 LoadScene 目录运行。

```bash
uv sync --locked
uv run bash examples/demo.sh
uv run pytest -q
uv run python examples/benchmark.py --points 700000 --iterations 200
```

示例启动仅监听临时 Unix socket 的 Redis，生成两秒模拟输入，输出 60 个同步索引以及 EOF，退出时清理临时文件。测试中的 Redis 也独立运行。若 PATH 中没有 redis-server，依赖它的集成测试会跳过。基准测试依次发布一帧点云和一帧 1080p BGR8，报告两次写入及一次同步的总耗时，不含网络、解码、排队及下游处理。默认布局需约 177 MiB 可用 /dev/shm，启动时分配并预热各槽。

## 配置和启动

```bash
uv run python -m examples.make_demo /tmp/load-scene-demo
export VDGS_REDIS_URL=redis://127.0.0.1:6379/0
uv run load-scene --mode test --data-dir /tmp/load-scene-demo
uv run load-scene --mode runtime --data-dir /path/to/site
```

后两条命令分别用于回放和现场，需先提供可用的 Redis。启动会替换本机位的静态配置、切换全局 `vdgs:scene:active`，并以新版本进入 IDLE。每个机位只运行一个写端。同一主机并行运行不同场景时确保 shm_prefix 各不相同。SIGINT 或 SIGTERM 有序关闭，不产生正常回放结束事件。

目录内的文件均为 UTF‑8。相对数据路径以该目录为基准。

- `scene.json` 按设计第 3 节，顶层含 base、stop_lines、aircraft_map、calibration 和可选 connections。前者为基础信息，其余为以 ID 为键的对象。机型反查与停位线的 adapted_aircrafts 必须一致。运行模式由命令行确定。静态配置先校验坐标和变换方向的字段约定，再补齐可推导的字段。扩展字段保留。可实现 `BaseStaticConfigLoader.load_from_dir` 后传给 `Settings.load(..., loader=...)` 替换默认 JSON 读取器。
- `streams.json` 指定传感器和缓冲参数。只需要当前模式的配置。每种类型支持一个启用源，省略通道即可禁用。主通道必须启用。红外、毫米波和 config_reload 为预留接口。

### S 系与初始标定

[完整 scene.json 示例](examples/scene.json) 展示了两条停位线、机型映射和 1080p 相机与 OT‑128 的初始参数。示例数值用于接口验证，现场请使用对应机位实测数据。回放示例会将相机分辨率和内参换成模拟帧对应的数值。

- `base.coord_frame` 必须显式为 `S`。原点是中心线与靠航站楼的第一条停位线的交点。沿中心线远离航站楼为 +Y，面向 +Y 时右侧为 +X，机坪法线向上为 +Z。使用右手系、米、度。LoadScene 补齐 `coord_definition` 缺项，拒绝冲突的定义。
- 每条停位线使用 `frame_id: "S"`。中心线沿 +Y，`stop_point_xyz` 为 `[0, template_y_m, 0]`。省略 frame_id 时沿用 S，缺省 template_y_m 时取停位点的 Y。给出停位线段时，左右端点应跨过停位点。机位原点由场地定义，导入部分停位线时不会重新选取原点。
- 相机提供 `intrinsic_k`、`distortion_model`、`distortion_d`，像素约定为 `pixel_center_0_0`。组件包含雷达时需提供 `T_camera_from_lidar`。雷达提供正数 `nominal_mount_height_m`。可选 `T_S_from_camera_init` 和 `T_S_from_lidar_init` 缺省时写入 JSON null。
- 变换使用 4×4 齐次矩阵，按行存储、左乘列向量。例如 `p_camera = T_camera_from_lidar @ p_lidar`。导入时检查维度、有限数值、齐次末行和右手正交旋转，不转置或求逆。SHM 中的点云仍在雷达自身坐标系。

**旧配置迁移**　原 `STAND_ENU` 的原点与轴向需要依据现场定义转换到 S。确认转换后再声明 `coord_frame`，检查中心线起终点及停位线 Y 值。将旧 `extrinsic_lidar_to_cam.matrix_4x4` 在核对方向后移至 `T_camera_from_lidar`。旧 `extrinsic_to_stand` 如需使用，先转换到 S，再填入相应初始先验。无法确认的先验留空。程序拒绝旧坐标声明和旧外参字段，避免误用。

### Calibration 和 Recognize 交接

LoadScene 发布 `vdgs:scene:{ctx}:static:{base,stop_lines,aircraft_map,calibration}`，供 Calibration 读取。只有 Calibration 写入 `vdgs:scene:{ctx}:calib:active`。LoadScene 启动、重新加载静态配置和机型切换时均保留 `calib:*`。可调用 `DynamicStateManager.read_active_calibration()` 只读查询，未发布时返回 None。Recognize 应直接读取经审批生效的正式结果，不能将初始先验当作正式标定。

### 数据源配置

下面是 MP4、PCAP 和实时接入的配置示例。替换设备 ID、首帧时间、文件路径和容量后使用。

```json
{
  "dataset_id": "case_001",
  "primary": "video",
  "sync_tolerance_ms": 60,
  "sync_slots": 64,
  "shm_prefix": "vdgs_shm_201",
  "test": {
    "video": {"sensor_id": "cam_front_0", "path": "capture.mp4", "start_ns": 1798033889873378000},
    "lidar": {"sensor_id": "lidar_ot128_0", "path": "capture.pcap", "correction_file": "angles.csv", "firetimes": "firetimes.csv", "max_points": 921600}
  },
  "runtime": {
    "video": {"sensor_id": "cam_front_0", "clock": "rtcp", "timeout_ms": 6000},
    "lidar": {"sensor_id": "lidar_ot128_0", "max_points": 921600}
  }
}
```

现场将以下内容填入 scene.json 的 connections，录制回放不使用设备连接。Redis 中也会保存连接项，请限制配置文件和 Redis 的访问权限。

```json
{
  "cam_front_0": {"protocol": "rtsp", "uri": "rtsp://192.168.10.11:554/stream1", "transport": "tcp", "reconnect_interval_ms": 2000},
  "lidar_ot128_0": {"protocol": "hesai_udp", "host_ip": "192.168.10.100", "device_ip": "192.168.10.201", "udp_port": 2368, "ptc_port": 9347, "correction_file": "angles.csv", "firetimes": "firetimes.csv"}
}
```

- 视频校准项要求 resolution 为 [宽, 高]。可设 `hwaccel` 为 `cuda`，允许软件回退。回放取首帧 Unix 纳秒时间加相对 PTS，或传入 `timestamps_ns` 对应的一维 int64 NPY 文件逐帧指定。实时默认用 RTCP Sender Report 和 PTS，需要设备时钟对齐。可选 `epoch_pts` 用于已有绝对时间的流，`arrival` 仅以主机解码到达时间近似。默认超时和重连间隔均为 2000 ms，RTCP 首次授时较慢时适当增加 timeout_ms。
- 雷达校准项要求 scan_hz 为 10 或 20、return_mode 为 single、strongest、last 或 dual。回波标记取自该配置，分别编码为 0、0、1、2。每帧起点取 SDK 点时间最小值，点时间偏移为非负微秒。PCAP 使用 SDK 实际回调的扫描帧，尾部未成帧报文不会另造一帧。PTC 端口 0 表示使用本地校正文件并关闭 PTC。可选 `device_udp_src_port` 过滤来源。
- 默认数据环 8 槽，max_points 为 700000。现场样本含每帧 921600 个点的扫描，示例已放大容量。配置过小会报错，程序不截断点云。slot_count 和 sync_slots 为 2 的幂，slot_bytes 包含 64 B 头并按 64 B 对齐。
- 可直接回放已解码的 NPY。视频为 uint8 的 (帧数,H,W,3)，点云为 `load_scene.POINT_DTYPE` 的 (帧数,最大点数)，可另给 counts 指向每帧有效点数的整型 NPY。两者都需 timestamps_ns 文件，具体见 `examples/make_demo.py`。所有通道时间必须为同一 Unix 时间基，程序按实际时间差等待。

## 编译禾赛绑定

已验证 [HesaiLidar_SDK_2.0](https://github.com/HesaiTechnology/HesaiLidar_SDK_2.0/tree/36f130321a86521d97310f1e38fb4815ab62c475) 对应版本。仅在 PCAP 或实时雷达路径需要原生库。使用 CMake、C++17 编译器及 SDK 所需的开发包构建，默认关闭 PTCS 加密连接。

```bash
git clone https://github.com/HesaiTechnology/HesaiLidar_SDK_2.0.git .build/hesai
git -C .build/hesai checkout 36f130321a86521d97310f1e38fb4815ab62c475
cmake -S native -B build -DHESAI_SDK="$PWD/.build/hesai" -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 4
export VDGS_HESAI_LIB="$PWD/build/libload_scene_hesai.so"
```

源码运行时默认查找上述 build 目录，也可在雷达输入项指定 sdk_library。分发绑定时保留 `native/HESAI-LICENSE.txt`。

## 控制面

AODB、ACDM 或调度台通过 MQ 下发机型指令。Recognize 和 Integration 订阅切换事件。Redis Stream 名称沿用设计第 5 节的完整 topic。每条消息只有一个字段 `json`，内容为 UTF‑8 消息信封。在 scene_ready 后向 `vdgs.201.cmd.aviation_switch` 写入以下形式的命令。

```python
import json, os, time, uuid
from redis import Redis

db = Redis.from_url(os.environ["VDGS_REDIS_URL"], decode_responses=True)
msg = {
    "msg_id": str(uuid.uuid4()), "msg_type": "aviation.switch.cmd",
    "airport_code": "ZSPD", "stand_id": "201",
    "timestamp_ms": time.time_ns() // 1_000_000,
    "payload": {"action": "START", "flight_no": "MU5101",
                "aviation_type": "A321", "docking_session_id": "case_001"}
}
db.xadd("vdgs.201.cmd.aviation_switch", {"json": json.dumps(msg)})
```

结束任务用新 msg_id 和 `{"action":"STOP"}`。首次启动从命令流末尾监听，之后按机位恢复消费位置。相同 msg_id 在 24 小时内去重。切换时在 Redis 事务中一起更新状态、消费位置和事件。下游监听 `vdgs.201.evt.{scene_ready,aviation_switched,sensor_health,playback_finished}` 各自的流并维护独立游标。切换后重置跟踪，过滤低于新 scene_version 的索引。

## 下游读取

在收到 scene_ready 时挂载，结束后关闭。以下示例假定已有上述 db 连接，展示一次最新帧读取。

```python
from load_scene.shm import SceneReader, Overwritten

ctx = db.get("vdgs:scene:active")
meta = json.loads(db.get(f"vdgs:scene:{ctx}:runtime:shm_meta"))
with SceneReader(meta) as reader:
    try:
        item = reader.read()
        if item is not None:
            header, channels = item
            for kind, (sensor_header, array, dt_us) in channels.items():
                print(header.frame_id, kind, array.shape, dt_us)
    except Overwritten:
        pass  # 生产循环跳到最新序号
```

- 持续读取时复用挂载，监听 `reader.sync.latest`，用 `reader.read(seq)` 取独立副本。零拷贝使用 `with reader.view(seq) as item`，数组只在上下文中处理。退出时复核 Seqlock，遇到 Overwritten 丢弃本次计算结果。可在 streams.json 顶层给出 notify_sockets 路径数组，提前绑定本地 UDS 数据报接收端，唤醒内容为 8 字节小端同步序号，丢通知后按 SHM 最新序号恢复。
- v1 使用小端紧凑布局。GlobalHeader 和 SlotHeader 各 64 B。首帧写槽 0，每槽第一次提交的 Seqlock 为 2。同步载荷格式为 `<QqII` 加四组 `IQi` 和 104 字节保留区。偏差为通道时间减主通道时间。点大小固定 24 B。
- 两种模式都只匹配已提交且同版本的最近邻，回放同一时刻先写辅通道。以 30 Hz 视频为主、10 Hz 雷达为辅时，部分帧距上次扫描约 66.7 ms，超过默认 60 ms 容差，故有效掩码可能只有视频。连续两次缺匹配后告警。辅通道掉线时主通道继续，主通道掉线时辅通道继续独立写入，同步序号等主通道恢复后继续。
- 最后一个真实样本带 LAST 标记。所有源结束后才发布 playback_finished 并 unlink SHM。已挂载的读者仍可读取其映射。dropped_frames 统计适配器丢弃的解码帧，不统计设备侧丢包或下游因处理慢错过的槽。

## Trial29 预览入口（场景 2.0）

联调使用 [Trial29/load.md](../Trial29/load.md) 及配套的 [load.sh](../Trial29/load.sh)。本节限 wellocean 的 ZHEC_TEST10_20261228。SHM v2 读写与现有 v1 服务共用原子提交实现，版本按入口隔离。上文的通用服务入口保留 v1，禁止用于本轮联调。

部署目录为 ~/mingqi_workspace/VDGS/Trial29/LoadScene，包含 load_scene/、native/trial29.cpp 和 build/trial29.so。Trial29 同级的 Calibration/src/.venv 提供只读 Python 环境，需有 NumPy、redis、带 FFmpeg 及 CAP_PROP_N_THREADS 的 OpenCV。程序不执行标定代码。重新部署时在 wellocean 的 Trial29 根目录构建并启动。

```bash
mkdir -p LoadScene/build
g++ -std=c++17 -O3 -fPIC -shared -Wall -Wextra -Werror LoadScene/native/trial29.cpp -o LoadScene/build/trial29.so
./load.sh /dev/shm/trial29/0001
```

原生解码器仅支持本批 OT128 v1.4、600 转/分钟单回波定长包。整圈校验后输出原始反射率及雷达坐标，不接收网络数据。每次启动为一个目录分配独立段。从 load.ready.json 获取进程 PID。前台进程在最后一次消费确认后写 load.done.json 并驻留，调度方在消费者完成后向原 PID 发送 SIGTERM。不得复用已发布的 replay_id。验收时对照全新隔离实例的输入摘要、900 次确认、899 次配对、末帧雷达标记和识别结果回执。位置和核验均不可用作正式引导。
