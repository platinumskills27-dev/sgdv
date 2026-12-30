# ZHEC 货机坪立杆横向偏移

本目录为后移 6 米的低位横臂方案增加横向变量。旧计划 ZHEC1200_20261225 和两个 346 试验保留原位姿。新配置标识为 ZHEC_Lateral_20261228，生成配置不会触发录制。

- 面向来机，机位中心线为零，左正右负。每个机位从安装种子派生单独的随机数，在闭区间 [−3, 3] 米内均匀取一个值，整批固定。偏移以立杆轴心为准。相机光心保留自身相对位置，因此可以超出立杆的横向范围。
- 采用 ZHEC_Shift6 的低位横臂。雷达纵向位置相对 ZHEC1200 后移 6 米，横向与立杆一致。立杆中心比雷达更靠后 1.20 米。高度、朝向、各飞机种子和进位轨迹保持原值。图中雷达到相机的变换沿用 T_camera_from_lidar，平移单位为米。
- 计划字段为 mounts.json 的 mast_lateral_m。导出时 gt.json 的 mast.lateral_m、mast.foot_stand_m[1] 和 lidar_to_stand[1][3] 三者必须相等。飞机轨迹中的 frames[].lateral_m 是另一个量。
- 本地 offsets.csv 为计划预览。正式生成后以 MQ 机场目录 GT/ZHEC_Lateral_20261228/ 下的 mounts.json 和 offsets.csv 为准。没有启动旧批次，也没有为本配置设置定时器。

## 机位配置

每组验收时从 gt.json 提取 CONFIG/ZHEC_Lateral_20261228/<编号>/config.json，并逐行核对 lines.csv 和已验收目标线。stand 为机位号，centerline 为中心线两端点，stop_line_count 只统计停位线。stop_lines 每项包括 id、labels（标线原文）、aircraft_types（展开简写的适用机型数组）、target（本次靠泊唯一目标）和 ends（两端点）。坐标均为雷达系 XYZ，单位米。保留原有 GT。该文件带目标标签，盲测时与 GT 一同隔离。

## 复核

在工程根目录运行以下命令。计划使用 tour-env 固定数值环境，Blender 从已生成的 JSON 读取位姿和散列。
```bash
p=06_Scripts/airports/ZHEC_Lateral
02_Tools/tour-env/bin/python "$p/plan.py"
02_Tools/blender-*/blender -b -Y 05_Models/ZHEC/ZHEC.blend --python-exit-code 1 -P "$p/check_limits.py" > "$p/limits.log"
bash "$p/sync.sh"
bash "$p/check_remote.sh"
python3 "$p/batch.py" check
```

check_limits.py 对 24 个机位的计划值及左右边界检查地面、立杆与横臂空间、停位线及中心线的投影和射线。check_remote.sh 覆盖 118 个机型与机位组合。swept.log 沿用原计划对机场固定网格的 234 条路线核验，原路线及飞机参数未变。每组录制仍用新位置的完整场景执行动态净空、遮挡和点云检查。只有静态预检不代表完成视频验收。
