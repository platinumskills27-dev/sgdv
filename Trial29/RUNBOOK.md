# Trial29 单组运行手册

以鄂州 `ZHEC_TEST10_20261228/0002`（318 机位）为例，运行一次标定、加载、识别和集成决策，得到 90 秒逐帧结果。全程使用隔离 Redis 和已有权重。只想先看效果，可以直接[打开已发布的三维回放](../README.md#viewer)。

**先确认使用空闲的隔离试验环境。** 脚本固定使用 `/dev/shm/trial29/0002` 和 Redis 的 `vdgs:test:t29-0002:` 前缀。已有同名目录、历史键或运行中的服务时，保留现场，换用独立环境。不要在原批次上覆盖运行，也无需启动 Dispatch。

| 在哪里操作 | 需要准备什么 |
| --- | --- |
| 本机，仓库根目录 | Linux、Python 3、`libnfs.so.14`、MQ 读取权限，以及能透传标准输入的 `wellocean` 远程命令 |
| wellocean，`~/mingqi_workspace/VDGS` | 已部署的 Calibration、LoadScene、AVFusion 和 Integration，独立 Redis、CUDA GPU、可写的 tmpfs |
| MQ，`VDGS/ZHEC` | 同批的 `Reg`、`Cal`、`CONFIG`。脚本会核对全部 10 组的清单、配置和文件存在性，只传输指定组的媒体 |

<a id="weights"></a>
## 1. 在 wellocean 核对模型

Git 提供[识别实现](../AVFusion/算法/src/识别/)和 [Trial29 推理入口](sources/infer.sh)。模型包由推理服务器单独提供，位于 `/data/AVFusion~/算法/ModelResult/`。从另一台机器部署时，需取得同一版本的可信清单 `avf-002.json` 和以下四个文件，保留相对路径。

| 相对路径 | 用途 |
| --- | --- |
| `Centerpoint/v001/body.pt` | 点云整机检测 |
| `Centerpoint/v001/gear.pt` | 点云鼻轮检测 |
| `YOLO/v001/detect.pt` | 图像飞机检测 |
| `YOLO/v001/classify.pt` | 图像机型分类 |

在服务器上逐项校验。应打印四行 `OK`。哈希一致只能说明文件与清单匹配，机型覆盖范围见清单的 `classes`。

```bash
python3 - <<'PY'
import hashlib, json
from pathlib import Path

root = Path("/data/AVFusion~/算法/ModelResult")
manifest = json.loads((root / "avf-002.json").read_text())
if manifest["bundle_id"] != "avf-002":
    raise SystemExit("模型包版本不符")
for name in ("body.pt", "gear.pt", "detect.pt", "classify.pt"):
    spec = manifest["files"][name]
    path = root / spec["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise SystemExit(f"校验失败 {path}")
    print("OK", path)
PY
```

## 2. 在 wellocean 检查部署位置

[cal.sh](cal.sh) 使用 `Calibration/src/.venv` 下的 Python 3.12 和 Node。[load.sh](load.sh) 进入 `Trial29/LoadScene`，读取其中的 `load_scene/` 包和 `build/trial29.so`。后者由 [trial29.cpp](../LoadScene/native/trial29.cpp) 编译。普通 LoadScene 示例不会生成这个动态库。

部署时把 [sources/avf29](sources/avf29/) 和 [sources/infer.sh](sources/infer.sh) 放到 `Trial29/` 下，与含 `redis` 和 `rfc8785` 的 `avf_deps/` 并列。推理脚本还依赖服务器上的固定源码快照和 CUDA 虚拟环境。单独克隆 Git 或执行 `uv sync` 无法补齐这些外部依赖。

```bash
(
  set -e
  cd "$HOME/mingqi_workspace/VDGS/Trial29"
  for f in cal.sh load.sh infer.sh decide.sh ../Calibration/src/.venv/bin/{python,node,redis-server}
  do
    test -x "$f" || { echo "缺少可执行文件 $f"; exit 1; }
  done
  ls LoadScene/load_scene/trial29.py LoadScene/build/trial29.so avf29/run.py
  ls -d avf_deps/{redis,rfc8785} /data/AVFusion~/源码/0e3efe387348a39774459abdeb6328763861eeb6
  /data/AVFusion~/算法/环境/infer-venv/bin/python -B -c 'import torch; print(torch.cuda.is_available())'
  df -h /dev/shm
)
```

确认 CUDA 输出 `True`，共享内存有空间容纳原视频、PCAP、共享段和结果。若需编译专用动态库，在全新部署的仓库根目录执行 `mkdir -p Trial29/LoadScene/build`，再执行 `c++ -O3 -std=c++17 -shared -fPIC LoadScene/native/trial29.cpp -o Trial29/LoadScene/build/trial29.so`，并将 `LoadScene/load_scene/` 包复制到 `Trial29/LoadScene/`。

## 3. 在 wellocean 启动一次性 Redis

单独开一个终端，确认回环端口 `16379` 空闲后启动。保留这个终端直到第 5 步对账完成。脚本固定连接 `127.0.0.1:16379` 的 DB 0，不使用通用加载器的 `VDGS_REDIS_URL`。

```bash
(
  set -e
  cd "$(mktemp -d)"
  "$HOME/mingqi_workspace/VDGS/Calibration/src/.venv/bin/redis-server" \
    --bind 127.0.0.1 --port 16379 --save '' --appendonly no
)
```

## 4. 在本机准备输入

[stage.py](stage.py) 通过 [Dispatch/share.py](../Dispatch/share.py) 直接访问 NFSv3 导出 `mq.internal:/volume1/MQ`。请先将 `mq.internal` 解析到本地 MQ 服务，并配置好 `wellocean` 命令。它们均由部署环境提供。

```bash
(
  set -e
  cd Trial29
  command -v wellocean
  python3 -c 'import ctypes; ctypes.CDLL("libnfs.so.14")'
  wellocean 'test ! -e /dev/shm/trial29/0002 && test ! -L /dev/shm/trial29/0002'
  python3 -B stage.py 0002
)
```

看到 `ready 0002` 后再继续。脚本在本机生成 `Trial29/manifest.json`，在服务器校验 `rgb.mp4`、`OT128.pcap`、`camera.json`、`angles.csv` 和 `fire.csv`，写入 `case.json`、`plan.json` 以及 `input.ready`。识别不读取计划机型或 GT。

## 5. 在 wellocean 运行和对账

在另一个终端执行。标定成功后，[runner.py](runner.py) 会启动 LoadScene，等待 `load.ready.json`，调用推理和决策脚本，最后关闭自己启动的加载进程。该入口接受 `0002` 至 `0010`，首例 `0001` 使用了单独的调试流程。

```bash
(
  set -e
  cd "$HOME/mingqi_workspace/VDGS/Trial29"
  D=/dev/shm/trial29/0002
  test -f "$D/input.ready"
  ./cal.sh "$D"
  test -s "$D/calibration.json"
  python3 -B runner.py "$D"
  ../Calibration/src/.venv/bin/python -B check_decisions.py "$D"
  wc -l "$D/results.jsonl" "$D/decisions.jsonl"
  cat "$D/decision.done.json"
)
```

检查 `decision.done.json` 中的 `status=COMPLETE`、`scans=900`、`decisions=1800`。雷达每 100 ms 一扫，识别每 50 ms 输出一条，因此 `results.jsonl` 和 `decisions.jsonl` 各 1800 行，其中 900 个周期没有新扫描。到期事件单独记录在 `decisions.events.jsonl`。[对账程序](check_decisions.py) 会比对 Redis 流、文件摘要、帧号、接地点和显示值。

## 6. 查看一帧有效的模拟屏结果

下面的只读命令也适用于服务器上已经留存的结果，无需 Redis。

```bash
python3 - <<'PY'
import json
from pathlib import Path

with Path("/dev/shm/trial29/0002/decisions.jsonl").open() as rows:
    for row in rows:
        decision = json.loads(row)
        s = decision["simulation"]
        if s["valid"] and not s["held"]:
            print(decision["seq"], s["contact_s_m"], s["distance_raw_m"], s["lateral_pilot"])
            print(s["screen"])
            break
    else:
        print("本组没有有效的实测接地点")
PY
```

- 点云映射使用 `calibration.json` 的 `extrinsics.T_S_from_lidar`。AVFusion 实测鼻轮接地点为 `nose_gear.contact.point_s_m = [x, y, z]`，单位为米。
- Integration 以驾驶员视角计算 `simulation.lateral_pilot = -x`，右偏为正。`simulation.distance_raw_m` 等于 `y` 减去目标停位线的 `y_stop_m`。屏显取整和状态见 `simulation.screen`。
- `held=true` 表示短时保留上一周期的有效结果。`valid=false` 时不使用真值补缺。`approved=false`、`preview_only=true` 和 `usable=0` 表示仅供离线预览。

结果保存在易失的 `/dev/shm` 中。对账并按项目约定归档后，可在第 3 步的专用终端按 Ctrl+C 关闭本次 Redis。上述命令只生成计算结果，网页打包和发布另见[联调记录](README.md)。

## 运行中断时

| 停在哪一步 | 先检查什么 |
| --- | --- |
| 无 `input.ready` | 核对 NFS、批次清单和传输校验输出。保留失败目录，不手动补标记。 |
| 无 `calibration.json` | 查 `calibration_run/` 和 [标定说明](cal.md)。保留拒识记录，停止该组后续步骤。 |
| 加载超时或推理退出 | 查 `load.log`、`infer.log`、共享内存余量、权重哈希和 [逐帧握手约定](load.md)。 |
| 决策或对账失败 | 查 `decide.log`、`infer.done.json` 和 `load.done.json`，确保对账连接到同一个 Redis 进程。 |
