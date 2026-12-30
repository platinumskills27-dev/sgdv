# 生成脚本与环境

[返回工作区](../README.md)

## 两台机器

- 本机使用 `~/mingqi_workspace/VDGS`。该路径通过软链接指向数据盘。用主目录路径访问，避免把挂载盘 UUID 写入脚本。当前开发入口为 `DataGen/current/`。本机负责配置、检查、首例核验、MQ 写入、回读和索引。
- wellocean 使用同名工程根目录，保留 `06_Scripts/airports/ZHEC_Lateral/` 计算路径。整理时检测到 NVIDIA GeForce RTX 4060、8188 MiB 显存。GPU 渲染使用 OptiX 和 EGL。Blender 为工程内的 4.5.18 LTS。
- 运行 Blender 用 `02_Tools/blender-4.5.18-linux-x64/blender`。本机数值预检采用 `02_Tools/tour-env/bin/python`，接收与校验还需要系统 Python 和 libnfs。远端另有 `02_Tools/vdpk`、`02_Tools/hesai`、`06_Scripts/pilot/packet.so`、`06_Scripts/pilot/offline` 和 `06_Scripts/blind10b/layered.so`。
- ZHEC 主场景为 `05_Models/ZHEC/ZHEC.blend`。本机该文件链接到 `~/Documents/Blender/Assets/ZHEC/ZHEC.blend`。附加机型来自 `06_Scripts/airports/ZHEC1200/aircraft.blend`。ZBAA 标牌修订场景在 `05_Models/Signs/`，原场景和 CAD 保留。
- 共享盘入口 `~/MQ/VDGS`。正式数据按机场隔离。远端仅计算和保留依赖，阶段缓存使用 `/dev/shm`。断挂时先停止写入并排查，避免写到同名本地空目录。

## 当前批次的脚本顺序

| 环节 | 脚本 | 职责 |
|---|---|---|
| 计划 | [plan.py](../current/plan.py) | 读取 ZHEC1200 的计划及安装种子，生成 `planned.json`、`mounts.json`、`offsets.csv`，保护已锁定文件。 |
| 预检 | [check_limits.py](../current/check_limits.py)、[site_check.py](../current/site_check.py)、[check_remote.sh](../current/check_remote.sh) | 空场视野、地面、立杆和机型适配。 |
| 批次 | [batch.py](../current/batch.py)、[sync.sh](../current/sync.sh) | 控制锁、断点、首例、清单和通知。sync 会写远端，维护后按需单独执行。 |
| 单组 | [worker.sh](../current/worker.sh)、[pipeline.sh](../current/pipeline.sh) | 准备网格与纹理，调度图像和点云两路计算。 |
| 场景 | [base.py](../current/base.py)、[donors.py](../current/donors.py)、[mast.py](../current/mast.py)、[export.py](../current/export.py) | 加载机型、坐标变换、轨迹、安装、逐帧真值和射线网格。 |
| RGB | [background.py](../current/background.py)、[render_gpu.py](../current/render_gpu.py) | 计算静态辐射、深度、动态飞机、阴影、镜头畸变与编码。 |
| OT128 | [scan.py](../current/scan.py)、[start.sh](../current/start.sh)、[video.sh](../current/video.sh) | 逐束扫描、测距误差、PCAP 封包、SDK 解码和纯点云回放。 |
| 测试 | [clearance.py](../current/clearance.py)、[validate.py](../current/validate.py)、[inspect_rays.py](../current/inspect_rays.py)、[precision.py](../current/precision.py) | 动态净空、几何命中、透明材质和精度复核。 |
| 交付 | [certify.py](../current/certify.py)、[audit_data.py](../current/audit_data.py)、[stand_config.py](../current/stand_config.py)、[delivery.py](../current/delivery.py) | 认证、逐包检查、提取 CONFIG、收包校验和 MQ 写入。 |

## 使用边界

从 DataGen 执行 `./bin/check --remote` 可核对现有配置。原脚本直接调用时先进入 `~/mingqi_workspace/VDGS`。批次控制器的 `run` 会真实录制和通知，`approve` 会写首例放行记录。只有用户要求执行后才使用。首例由助手实际查看后自行放行。失败时沿用原编号和种子，不降低阈值。

ZHEC_Lateral 使用专用控制器。通用技能 `vdgs-docking` 的路由和早期单机适配入口用于其他适用任务。不要把旧定时器和旧发送脚本接到本批。远端脚本通过本机 `sync.sh` 的清单同步，历史脚本、SDK 和模型依赖仍由原工程提供。

## 2026-12-29 断点恢复记录

正式批次 ZHEC_Lateral_20261228 从 0118 起采用 ray_geometry.py。验收使用发射时刻的飞机局部坐标。在精度复核中同时比较飞机和固定场景的首个有效交点。0118 当时使用原始数据复验。后续批量失败按下方规则重新生成。MQ 的 Reg/ZHEC_Lateral_20261228/QA/incident-0118 保存原始失败证据和复核结果。

本机执行 DataGen/bin/status 可同时检查服务状态和 MQ 进度。单位名为 vdgs-zhec-lateral-1200-1228.service。异常退出后由 ExecStopPost 调用 on_exit.py 更新 interrupted 状态、发送文字告警，并按同一验收进度去重。正常退出不会告警。每 50 组的飞书通知仍由主控制器管理。

需要重建已释放的临时服务时，先确认原单元和控制器都未运行、故障已排除、原计划校验通过。下面的命令会立即恢复生成并启用告警。

```bash
cd ~/mingqi_workspace/VDGS
DataGen/bin/check --remote
systemd-run --user --unit=vdgs-zhec-lateral-1200-1228 --working-directory="$HOME/mingqi_workspace/VDGS" \
  --property=Restart=on-failure --property=RestartSec=150s \
  --property=StartLimitIntervalSec=3600s --property=StartLimitBurst=5 \
  --property="ExecStopPost=/usr/bin/python3 -u DataGen/current/on_exit.py" \
  /usr/bin/python3 -u DataGen/current/batch.py run
```

## 单组失败后自动补做

ZHEC_Lateral_20261228 的批量阶段使用 `current/batch.py` 和 `current/case_retry.py`。首次失败后优先重做，已开始的其他组继续计算。第 2、3、4 次失败后分别等待 3、6、12 分钟，第 5 次起每次等待 15 分钟。等待期间继续安排新组。补做也要通过全部原有验收，始终使用原种子，保留 15 厘米阈值。未补齐全部计划编号前不标记完成。

- 查看 `bin/status` 的 `pending_retries` 和 MQ 的 `Reg/ZHEC_Lateral_20261228/QA/retry-编号.json`。记录包含失败阶段、次数、下次尝试时间和清理状态，完成后增加 `resolved`。服务重启后从回执和重试记录恢复，按已验收组数统计并每 50 组通知一次。
- 单组失败时核对锁定计划和回执，在对应组锁保护下清理远端缓存。清理本机暂存和 MQ 对应编号的已知未入库文件。若清理不安全，保留文件，记录原因并排队重试。已有 ingest 或 case 回执的组只补办后续步骤。通知失败独立重试。
- 仅在隔离目录执行故障测试。从 VDGS 根目录运行 `PYTHONPATH=DataGen/current python3 -P DataGen/07_QA/ZHEC_Lateral_20261228/auto-retry/test_retry.py`。不需要操作回放任务。
