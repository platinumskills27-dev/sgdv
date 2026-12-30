# 测试与验证

从本机 Git 工作区执行 `bash tests/wellocean.sh test` 即可同步并在 wellocean 运行单元测试。仅同步使用 `bash tests/wellocean.sh sync`。下表命令均在 wellocean 的 `~/mingqi_workspace/VDGS/Calibration/src` 执行，先运行 `source .venv/bin/activate` 和 `unset VDGS_REDIS_URL`。主流程和独立复核使用不同的输出目录。

| 操作 | 命令 |
|---|---|
| 运行单元测试 | `.venv/bin/python -B -m unittest discover -s tests -v` |
| 核对单组结果、生成审核页 | `.venv/bin/python -B -m tests.validation --run output/results/346 --output output/results/check` |
| 生成离线现场包 | `.venv/bin/python -B -m tests.package --field` |

[独立验证](validation/README.md)读取已保存的标定结果。单文件检查、点云回放、退出码和验收范围见该说明。联合测试保留在 [field/](field/README.md)。完整仿真验收的真值对照与绘图在 `validation/` 中，映射表、阈值、C++ 仿真解码器源码及批处理工具位于本目录。

[paths.py](paths.py) 统一定义测试输入和[输出目录](../output/README.md)。默认使用 wellocean 上的历史样本，设置 `VDGS_VIDEO_FLEET` 可指定 RGB 测试数据。缺少样本时部分测试会跳过。浏览器测试命令为 `python -B -m tests.manual_browser`，需要安装 Playwright 和 Chromium。

静态检查见[检查基线](lint-baseline.md)。完整仿真验收另需 SDK、PCAP 和射线表。

## Trial29 隔离检查

在 wellocean 开发区 Calibration/src 下执行。单测用临时 Unix 套接字和独立 Redis 进程，无需回放。只读核对需要指定已经求解的 Trial29 目录和同一隔离回放 Redis。审核程序不调用求解入口。输出包括候选摘要、原图近端横差、首圈地面片统计和调度已释放的原始文件。原件缺失时只能核验留存证据。

```bash
REDIS_SERVER="$PWD/.venv/bin/redis-server" .venv/bin/python -B -m unittest -v tests.test_trial_v2
.venv/bin/python -B -m tests.validation.trial29 /dev/shm/trial29/0001
```

联调范围和方法局限见 [Calibration 联调说明](../../../Trial29/cal.md)。本批禁止将预测与计划、GT 联合使用或依据验收信息修改已冻结结果。

隔离 Redis 退出后可显式添加 `--files-only`。该模式仅验证存档回执、摘要、几何和图像证据，events 为 null、redis_check 为 not_requested。默认在线核验失败时不会自动切换为文件模式。
