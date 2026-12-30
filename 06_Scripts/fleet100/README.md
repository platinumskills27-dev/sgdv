# Fleet100_20261223

运行入口为本机工程根目录的 `bash 06_Scripts/fleet100/launch.sh`，只用于续跑尚未完成的任务。已生成的编号不可覆盖。进度通过 `python3 06_Scripts/fleet100/status.py` 查看，完成情况在 MQ 的 Reg/Fleet100_20261223/QA/progress.json。plan.py、freeze.py 仅供记录原始名单，禁止重复初始化已存在的批次。各样本站位和种子与 QA/locked.json 一致。

使用 wellocean 上的 Blender 4.5 和原工程的 Signs 副本，在 /dev/shm 下计算。首例客机 01、货机 31 均需在进入各自队列前人工检查。货机方位和位置用 stand.py 从 GE05 取出，mast.py 建立固定设备立杆。其余机队保留，机位安装检查和转弯净空检查失败时必须排查原因。不得重抽种子或降低验收阈值。副本中保留原先空客和波音的飞机纹理。check_volume.py 通过同一 MQ 卷的 NFSv3 接口核对根目录链接、清单与文件读回记录，避免系统挂载的 NFSv4 会话在大文件读取过程中反复重连。finish.py 100 复核分类、回执和字节数，记录汇总。

项目交付只写 MQ。飞书每十组发一条文字，回执在 QA 下。只将通过验收的组写进批次清单和索引。先查 QA/batch.log、QA/exception.log 和各子目录内的检查日志再决定是否需要续跑。
