# 靠泊成果归档

在挂载了 `~/MQ` 的本机工程根目录运行。生成所用的 Blender 工程和计算缓存继续保留在工作区。共享盘 `~/MQ/VDGS/ZBAA/` 是最终交付位置。

## 旧批次迁移

新生成任务使用 `$vdgs-docking`，以下迁移命令仅限历史 ZBAA 批次。

先完成 wellocean 仿真验收和本机常规视频、真值、回执同步。将以下命令中的批次名替换为本次工作目录名。

~~~bash
python3 06_Scripts/store/publish.py 批次名
~~~

发布脚本读取本机的 `08_Exports/<批次>`、可选的 `08_Exports/<批次>_GT` 和 `07_QA/<批次>`。它从 wellocean 的相同工作区下载验收证据，并将逐组 PCAP 直接流式写入共享盘。单机 G518 试验的旧验收目录为 `07_QA/Pilot518`。完整视频须在工作区使用 rgb.mp4 和 lidar.mp4，原始 PCAP 名为 OT128.pcap。保存结果遵循 `00_Inbox/VDGS_Docking_Prompt.md`。

- `Cal` 存放正式视频。飞书发送时的副本按内容核对，文件名对照见 `Reg/<批次>/video_names.csv`。
- `Reg` 存放 PCAP、雷达参数、逐组检验、验收图表和回执。原始工作区校验清单位于各组 QA/source.sha256。重新生成的 SHA256SUMS 和批次 files.sha256 均从共享盘 VDGS/ZBAA 目录解析。
- `GT` 存放逐帧真值、线表以及含真值的批次合包。盲测时应只取授权的输入文件。
- 共享盘写入失败时，先确认挂载，再用相同命令续传。程序对已有交付文件核对内容，遇到同名且内容不同的文件停止。新版本使用新批次名。归档脚本不调用飞书发送功能。
- 当前验收格式为 90 秒、每路 900 帧和六条停位线。若输出协议、数据格式或目录布局改变，发布前同步调整 layout.py 和验证脚本。

## 检查与重建

~~~bash
python3 06_Scripts/store/verify.py
python3 06_Scripts/store/catalog.py
~~~

第一条命令读取所有已发布批次并校验文件内容、样本对应关系和根目录链接。第二条命令从每个批次的 cases.json 与 files.sha256 重新生成 index.html 和 index.md。只有完成验收并产生这两个文件的批次才进入索引。
