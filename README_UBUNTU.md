# 北京首都机场 WFSS 场景

本机目录为 /home/westwell/mingqi_workspace/VDGS。Ubuntu 26.04.1 LTS x86_64，系统 Python 3.14.4。项目使用 02_Tools/blender-4.5.18-linux-x64 下的官方 Blender 4.5.18 LTS，自带 bpy 和 NumPy。安装包校验值见 02_Tools/official.sha256。

在桌面终端打开工程

```bash
cd /home/westwell/mingqi_workspace/VDGS
./06_Scripts/open_scene.sh
```

入口 05_Models/PEK_Fleet_81.blend 通过 //PEK_332_Cycles.blend 加载同目录机场。编辑请在同目录另存新文件，避免覆盖原件。原始机型在 03_Reference/Inbox/机型库，保留 ZIP 用于溯源。传输包留在 ~/Downloads。

后台验收与全库复核可在根目录分别执行

```bash
./06_Scripts/verify_scene.sh
sha256sum -c 07_QA/Ubuntu/files.sha256
```

验收使用 Cycles CPU，重写 07_QA/Ubuntu 的运行日志、fleet.csv 和 08_Exports/Ubuntu 的三张同名 PNG。report.md 为首次验收记录。脚本按自身位置定位，可整体迁移目录。GTX 1070 未做渲染测试。

原场景有 5 种按基础机型匹配，10 种借用停止线，17 种补建起落架。旧点云对应空场。此次仅验证迁移，未开展精度标定或传感器算法验证。
