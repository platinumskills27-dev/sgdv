# Fleet50_20261223

在本机 ~/mingqi_workspace/VDGS 下运行。此批次的 50 个种子、机位和机型已锁定在 MQ 的 Reg/Fleet50_20261223/QA/locked.json。setup.py 是首次建批脚本，不得重复初始化。wellocean 的 worker.sh 使用 05_Models/Signs 的独立工程和 /dev/shm/Fleet50_20261223 的内存目录。各组通过 SDK 与几何检查后，由本机 batch.py 流式写入 MQ，完成核验后释放该组内存。

## 查看进度

```bash
cd ~/mingqi_workspace/VDGS
systemctl --user status vdgs-fleet50
q=~/MQ/VDGS/ZBAA/Reg/Fleet50_20261223/QA
cat "$q/progress.json"
tail -30 "$q/batch.log"
wellocean 'cd /dev/shm/Fleet50_20261223 && du -sh [0-9][0-9] && df -h /dev/shm'
```

本机服务 vdgs-fleet50 自动重试临时故障。若服务已因异常停止，先核实 MQ 挂载、异常日志、wellocean 内存和各阶段日志，解决实际问题后在工程根目录执行 bash 06_Scripts/fleet50/launch.sh 续跑。首例人工复核通过才允许继续。已通过验收的组和有飞书回执的进度节点在续跑时跳过。不得为了通过验收修改阈值或跳过场景遮挡。

每 10 组仅通过原飞书私聊发送一条文字消息，保存回执中的消息 ID 和时间。批次 QA/verify.log 保存最终全量文件校验结果，逐组 QA/stages.jpg 保存关键帧对照。验收索引来自共享盘根目录 index.md 和 index.html。

本机挂载的 NFS 4.1 会话曾在大文件写入时反复重新协商。切换为 libnfs 直连同一台 MQ 文件服务器的同一共享卷，仍需核实 /proc/self/mounts 中的实际挂载。两机传输缓冲区都使用 /dev/shm 内存。每个文件先通过独立临时文件和完整回读核对 SHA-256，发布后清理内存。根目录索引由原 catalog.py 的 catalog 函数生成。若系统挂载短时间无响应，在工程根目录运行下列命令读取共享盘上的当前进度。

```bash
PYTHONPATH=06_Scripts/fleet50 python3 -c "import batch as b; print(b.read(b.Q/'progress.json')); print(b.mqget(b.Q/'batch.log').decode()[-900:])"
```
