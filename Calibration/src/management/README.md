# 标定管理

打开[离线机场选择页](airports/index.html)，选择机场后进入机位线图册、模板编辑或关键帧标注。所有页面支持离线使用。机位库仍存放在工程内的 `management/airports/<ICAO>/Reg/StandLibrary/`，避免按机位号跨机场混用。

```bash
python -B -m management
python -B -m management --airport ZHEC --stand 346
python -B -m management.frame --video short/sample.mp4 --frame-index 1393 --output output/trial/frame.png
```

查询命令返回机场、页面路径、模板标识与停止线配置。提取的原始 PNG 用于人工标记。标注顺序为近航站楼的交点 O、沿中心线远离航站楼的方向点 X、左右端点 A 和 B。端点被挡时可标记遮挡。保存标注 JSON 后交给[标定算法](../algorithm/README.md)。自制模板需同时导出并明确指定绑定副本。页面本身不签发外参。

页面源文件在 `management/manual/`，由 `management.manual_presets` 生成。调整本地库或页面后运行 `python -B -m management --airport ZHEC --rebuild`，省略机场则重建两套页面。它会更新页面和配置快照，不会从挂载盘拉取数据。工程中有完整图册时还会核对站位、图片和清单，并重算 SHA256SUMS。保留原始 Blender 提取、建库和俯视图工具，见根目录说明。
