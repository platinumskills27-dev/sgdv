# VDGS 飞机泊位引导系统

VDGS 把相机画面和 OT128 激光雷达扫描对齐到机位坐标系，识别飞机和鼻轮，再根据计划停位线计算距离、横向偏移和引导屏状态。

**第一次运行，先试下面的两个本地示例。** 只看引导屏逻辑可以直接跳到[示例二](#demo-guidance)。如果要看真实点云和检测框，已有 MQ 挂载的电脑可以直接[打开离线回放](#viewer)。

| 想做什么 | 需要准备 | 运行结果 |
| --- | --- | --- |
| [示例一 · 传感器同步](#demo-load) | Linux、Python 3.12+、uv、Redis 可执行文件 | 2 秒模拟输入，60 个同步帧 |
| [示例二 · 引导屏决策](#demo-guidance) | Python 3.12+，仅用标准库 | 从等待、捕获到停止的状态和显示值 |
| [查看已生成的回放](#viewer) | 桌面浏览器、MQ 上的回放目录 | 可交互的三维点云、相机框、鼻轮局部和模拟屏 |
| [重新跑一组完整识别](#trial29) | 试验数据、标定环境、独立 Redis、CUDA、外部权重 | 每帧识别和集成决策 JSONL、完成报告 |

> **模型文件单独部署。** Git 包含网络定义、训练与推理代码、机型参数库和接口设计。训练好的 `.pt` 权重、Blender 场景模型、视频和 PCAP 均未入库。前两个示例无需 GPU、训练、共享盘或真实传感器。

## 获取代码

```bash
git clone https://github.com/platinumskills27-dev/sgdv.git
cd sgdv
```

以下命令从仓库根目录执行。使用 Bash 的括号进入子目录，命令结束后会回到根目录。

<a id="demo-load"></a>
## 示例一 · 跑通相机和雷达同步

在 Linux 上准备 Python 3.12 或更新版本、`uv`、`redis-server` 和 `libatomic`。Ubuntu 可用 `sudo apt install redis-server libatomic1` 安装后两项。先确认命令可用，并检查共享内存。

```bash
uv --version
redis-server --version
df -h /dev/shm
```

运行 [LoadScene 示例](LoadScene/examples/demo.sh) 和测试。

```bash
(
  set -e
  cd LoadScene
  uv sync --locked
  uv run --locked bash examples/demo.sh
  uv run --locked pytest -q
)
```

示例在临时目录生成 30 Hz 视频数组和 10 Hz 点云数组，以视频为主时钟。它启动只监听临时 Unix 套接字的 Redis，退出时关闭该进程并删除临时输入。无需启动常驻 Redis 服务。

查看示例最后一行 JSON。正常结束时应看到以下字段，耗时会因机器而异。

```json
{
  "dataset_id": "demo",
  "total_sync_frames": 60,
  "last_sync_frame_id": 60,
  "dropped_frames": {"video": 0, "lidar": 0},
  "reason": "EOF"
}
```

想检查输入时，单独运行下面的命令保留样例。目录内的 `scene.json` 描述机位和传感器参数，`streams.json` 指定数据源和时间戳，`.npy` 文件保存逐帧内容。

```bash
(
  set -e
  cd LoadScene
  demo_dir=$(mktemp -d)
  uv run --locked python -m examples.make_demo "$demo_dir"
  echo "$demo_dir"
  ls "$demo_dir"
)
```

接入自己的 MP4、PCAP 或实时设备时，按 [LoadScene 配置及 SDK 编译说明](LoadScene/README.md) 准备输入。通用加载器启动时会更新指定 Redis 的活动场景，请为测试提供独立实例。

<a id="demo-guidance"></a>
## 示例二 · 用六帧数据查看引导屏决策

本例用[测试输入](Trial29/test_decide.py)模拟六次鼻轮接地点测量，直接调用 [Integration 的引导逻辑](Trial29/guidance.py)。可以修改距离序列和横向坐标 `x`，观察状态变化。它独立于示例一，不调用识别模型，也不控制真实引导屏。

```bash
(
  set -e
  cd Trial29
  python3 -B -m unittest -q test_decide
  python3 -B - <<'PY'
from guidance import Guidance
from test_decide import LINE, row

guide = Guidance(LINE)
print("距离(m)  状态       屏显距离  驾驶员横偏")
for i, distance in enumerate([100, 80, 40, 25, 11.76, 0]):
    result = guide.step(row(seq=2*i + 1, d=distance, x=-0.22))
    screen = result["screen"]
    print(f"{distance:7.2f}  {screen['template']:9}  "
          f"{screen['distance_text'] or '-':8}  {screen['lateral_text'] or '-'}")
PY
)
```

预期顺序为 `WAIT → CAPTURE → AZIMUTH → GUIDE → GUIDE → STOP`。例如原始距离为 **11.76 m** 时，屏显按规则向上取整为 **12 m**，横偏显示 **R 0.22 m**。`-` 表示当前状态不显示该项。

<a id="viewer"></a>
## 查看已有的三维回放

在已挂载 MQ 的 Linux 桌面上运行以下命令，或直接用浏览器打开相同路径的 `index.html`。无需连接推理服务器。

```bash
site="$HOME/MQ/VDGS/ZHEC/Site/vdgs/Trial29_20261229"
test -f "$site/catalog.js" && test -d "$site/data" && xdg-open "$site/index.html"
```

点击“案例总览”选择组号，空格播放或暂停，左右键逐帧查看，拖动点云调整视角。复制回放时要保留整个目录，包括 `catalog.js`、`ips.js`、`ui.css` 和 `data/`。Git 中的 [viewer](Trial29/viewer/) 只提供页面源码。

<a id="trial29"></a>
## 重新跑一组完整识别

[Trial29 单组运行手册](Trial29/RUNBOOK.md) 以鄂州 `ZHEC_TEST10_20261228/0002` 为例，按机器列出环境检查、数据准备、运行命令、输出检查和故障处理。该流程仅适用于已部署的隔离试验环境。

1. **Calibration** 从原始画面和雷达数据生成 `calibration.json`。用 `extrinsics.T_S_from_lidar` 将雷达点变换到机位 S 系。
2. **LoadScene** 发布同步帧和共享内存索引。**AVFusion** 逐扫消费，写出 `results.jsonl`。Trial29 使用外部 `avf-002.json` 及其指定的 `body.pt`、`gear.pt`、`detect.pt`、`classify.pt`。
3. **Integration** 将识别结果和计划停位线结合，输出 `decisions.jsonl`。使用 `simulation.distance_raw_m` 和 `simulation.lateral_pilot` 查看测量值，使用 `simulation.screen` 查看屏显内容。

**结果边界**　Trial29 为未核准的离线预览。机型计划与识别结果分开记录，缺测时不以真值补齐。失去鼻轮接地点也可能触发 `STOP`，因此不能据此判定飞机已停准。

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 找不到 `redis-server` 或 pytest 显示 `skipped` | 运行 `command -v redis-server`。安装 Python 的 `redis` 包只提供客户端。 |
| `/dev/shm` 空间不足 | 用 `df -h /dev/shm` 检查。容器需单独分配共享内存，通用加载器的默认布局约需 177 MiB，完整试验还要容纳输入文件。 |
| 回放页没有案例 | 检查是否打开了已发布目录，以及 `catalog.js` 和 `data/<组号>/` 是否齐全。 |
| 找不到 `avf-002.json` 或模型校验失败 | 对照[权重检查步骤](Trial29/RUNBOOK.md#weights)核实部署路径、清单、哈希及版本。无需为查看已有回放启动训练。 |

## 设计与代码索引

开发时以 [design](design/) 内的接口文档为准。Trial29 保留了联调时的设计快照，预览结果不能作为现场放行依据。

| 模块 | 设计与说明 | 实现 |
| --- | --- | --- |
| DataGen | [数据生成流程](DataGen/docs/workflow.md) | [生成工具](DataGen/README.md) · [仿真脚本](06_Scripts/) |
| Redis | [数据契约](design/vdgs_redis.md) | [场景服务](LoadScene/load_scene/) · [识别接口](AVFusion/算法/src/接口/) |
| Calibration | [标定设计](design/vdgs_calibration.md) | [算法、机位库与验证](Calibration/src/README.md) |
| LoadScene | [场景加载设计](design/vdgs_load_scene.md) | [配置和运行](LoadScene/README.md) |
| AVFusion | [识别设计](design/vdgs_avfusion_recognize.md) · [训练设计](design/AVFusion-Training-Design.html) | [识别](AVFusion/算法/src/识别/) · [训练](AVFusion/算法/Model/) · [测试验证](AVFusion/测试验证/) |
| Integration | [集成设计](Trial29/integration.md) | [决策入口](Trial29/decide.py) · [引导逻辑](Trial29/guidance.py) |
| 回放调度 | [Dispatch](Dispatch/README.md) | [Trial29 联调记录](Trial29/README.md) · [当时的接口快照](Trial29/design/) |

部署脚本中的 `mq.internal` 代表本地 NFS 主机。旧通知脚本使用 `VDGS_FEISHU_USER_ID` 和 `VDGS_FEISHU_CHAT_ID`。迁移工作区用本地 Git 属性转换原有部署值，新克隆需要自行配置。旧版文档中的提交号指向历史工作区。运行记录、暂停标记和凭据均不随 Git 分发。

部署前请核对设备隔离、调度状态和输入路径，按实际版本重新校验文件清单。批次计划、审批记录及原始数据在仓库外维护，部分历史验证命令依赖原批次资料。
