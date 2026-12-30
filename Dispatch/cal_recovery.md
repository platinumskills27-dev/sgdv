# VDGS 拒识复核记录

只在 wellocean 使用 `~/mingqi_workspace/VDGS/Calibration/src` 开发区。三种复核均保留原 `calibration_run`，不访问生产 Redis。任何恢复结果仍须人工审核。未读独立真值，不能据此判断外参的绝对精度。

## 0602 / ZHEC 105

自动识别 5 条，模板 3 条。中线跨过黑色标牌上缘，不能把上缘当成 T。原帧和雷达几何说明该区域始终被挡住。全 900 帧中，中线外推位置左右各 12 px、第 440 至 519 行全部为暗像素。左右各 18 px 内有 214200 个投影回波，距拟合地面 8 cm 内的点数为零。回波前向距离中位数 15.770 m。拒绝给出外参，保留 `occlusion.json`。

## 0603 / ZHEC 307

自动中线搜索失败。手工复核采用第 225 帧原图的像素中心，T 点 O 为 (615,530)，方向点 X 为 (550,425)，首线左右端点为 (595.5,530) 和 (631,530)。另两条中线交点标记为 (610,522) 和 (605,514)。标记来自原图观察，尚无现场人员核准。相机沿用 1280×720 广角零畸变配置，OT128 用本例角度与时序表解码，9 次采样的地面共识给出高度 5.99942 m。仅 O、X 和地平面参与 `algorithm.pose.solve` 解算。

原单帧标记后检测仍报 7 条。该拒识保存在 `rejected_single_frame.json`。本次补救另行实现了横线几何复核。参数来自本次诊断，尚未经过独立样本精度评估。使用固定 7 个关键帧，沿中线完整扫描纵向 −2 至 17.5 m。计算两侧横向 0.2 至 0.6 m 区间相对相邻行的亮度差中位数，任一侧达到 10 即纳入横线候选。连续响应合并后要求每条不超过 4 行，左右两侧均有响应，且每帧全部候选必须与手标及原算法检测峰一一对应，行偏差均不超过 1.5 px。原检测单独输出 6 到 8 个峰，原始候选与逐行响应全部保存在 `all_frames.json`。独立横线核对每帧均为三条，跨帧各站位极差均小于 0.006 m，限制为 0.10 m。用通过复核的 7 个原始峰的中值作为逐线观测，最后按 `vision.assess_layout` 原规则核对条数。没有按模板间距校正测量。

复核结果 `mode=manual`、`status=manual_review`、`approved=false`。四帧抽样点云共 619511 点，索引 225 的回投最大绝对误差约 0.000008 m。按同一仿真 10 Hz 的帧序号对齐，未独立测量曝光时刻。此检查仅表明坐标换算一致。

## 两例复现命令

下列命令指向此次留下的脚本副本。每个输入目录需要原 `case.json`、`rgb.mp4`、`OT128.pcap`、`angles.csv`、`fire.csv` 和原拒识目录 `calibration_run/`。仅重放指定案例，输出位于新建的独立目录。

```bash
cd "$HOME/mingqi_workspace/VDGS/Calibration/src"
unset VDGS_REDIS_URL
W="$PWD/output/trial/wide_review_0602_0603"
export PYTHONPATH="$PWD:$W/scripts" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
R=$(mktemp -d "$PWD/output/trial/replay-wide.XXXXXXXX")
.venv/bin/python -B -P "$W/scripts/inspect_105.py" /dev/shm/vdgs-e2e/0602 "$R"
mkdir "$R/input"
for n in case.json rgb.mp4 OT128.pcap angles.csv fire.csv calibration_run; do
    ln -s "/dev/shm/vdgs-e2e/0603/$n" "$R/input/$n"
done
.venv/bin/python -B -P - "$R" <<'PY'
import sys
from pathlib import Path
from cal_recovery import manual307
out=Path(sys.argv[1])
manual307(out/"input",out/"manual307")
PY
```

## 北京独立恢复入口

仅处理已拒识的 ZBAA 宽角 RGB 组。先恢复与 `rgb.sha256` 匹配的原视频，保留原自动失败目录和 `case.json`。执行 `~/mingqi_workspace/VDGS/Dispatch/recover.sh "$D"`，D 必须是绝对路径。每例只运行一次。成功返回 0 并生成 `D/calibration.json`，失败返回 3。复核证据见 `D/recovery/recovery.json` 及三个偏移量子目录。原 `rejected` 标志保留，由调度端根据返回码、报告和新文件判断。

固化配置文件摘要为 `2d60b20e94808b3bd3906d6515f81cdf5ac297a59949cb8b418cb198b31dadda`。相对原关键帧统一偏移 18、37、56 帧。三组均须通过完整原始视觉算法。所有组对的雷达位置差不超过 0.10 m、旋转差不超过 0.10°、每条停位线 X 差不超过 0.15 m、60 m 处中线点差不超过 0.15 m。始终使用偏移 18 的结果，不平均、不择优。0018 三组都仅检出 5 条，模板需要 6 条，已保留拒识。
