# AVFusion · Redis 识别结果接口

**接口说明 v1.0**　｜　2026-12-25　｜　设计 V1.3　｜　消息 `schema_version="1.2"`　｜　推理组合 `avf-002`

面向机位监控、数据记录和联调程序。依据工程提交 `0e3efe3` 中的 `算法/src/接口/服务/live.py`、`算法/src/接口/输出/redis_sink.py`、`算法/src/识别/engine.py` 和 `激光轮廓判断/decision.py` 编制。这里描述已有适配器的行为。项目已提供在线调度和输出组件，现场 Redis 地址、认证、数据库编号、设备接入与常驻进程需由部署方配置。本次仅验证隔离实例。

## 1. 每秒写什么，写几次

**每机位每 200 ms 调度一次，目标 5 Hz。每周期产生一条整体识别结果，在一次 Redis 事务中写入两个键。** 正常连续运行时，每秒 5 条业务消息，执行 5 次 SET 和 5 次 XADD。两份内容逐字节相同，按一条业务消息计数。所有字段随整包发布，不按变化单独发消息。

|内容|正常发布节奏|更新条件|
|---|---|---|
|运行标识、坐标基准、模型及标定版本|随每包重复，5 次/秒|同一运行通常保持不变|
|序号、业务时间、传感器时间、处理耗时、状态与原因|每周期 1 次|无目标、缺数据或超时也发状态|
|飞机主目标、三维框、图像框、航向和机鼻位置|每周期随包|未锁定目标时整机对象为空。图像缺失时二维框可空|
|机型、候选、几何证据与分类分数|每周期随包|同轨迹连续三次稳定量测才有几何候选。200 ms 间隔下首帧到第三帧相隔 400 ms。无法确认可输出 UNKNOWN|
|鼻轮组、可见性及接地点三维坐标|每周期随包|仅在接地点有效时给出坐标。飞机已识别也可能没有可用轮位|

5 Hz 是调度目标。按正常调度节奏，**有效机型或有效接地点每秒可能只有 0 至 5 次**，不保证每次都能识别。设备原始采集频率独立于 Redis 发布频率。接口不传原始视频、图像字节、点云、真值、控制指令或按选定停位线计算的剩余距离。

## 2. 键名、格式和保存期限

以机场 `ZHEC`、机位 `346`、测试运行 `demo-001` 举例。花括号和分隔符均为键名的一部分，机场、机位、运行编号使用字符串，保留前导零。

|用途|键名|类型与保留方式|
|---|---|---|
|生产最新结果|`vdgs:prod:{ZHEC:346}:latest`|String，每次覆盖并重置 600 ms 过期时间|
|生产结果流|`vdgs:prod:{ZHEC:346}:results`|Stream，追加记录，近似保留 30,000 条|
|测试最新结果|`vdgs:test:{ZHEC:346}:demo-001:latest`|String，过期策略同上|
|测试结果流|`vdgs:test:{ZHEC:346}:demo-001:results`|Stream，裁剪策略同上|

`RedisSink` 默认 `production=False`，必须显式启用生产前缀。`mode=ONLINE` 表示使用在线调度器，也可以写入测试前缀。生产键不含运行编号，切换运行时要读取消息内的 `run_id`。

单周期实际命令等价于下列事务。`<JSON>` 表示同一个 UTF-8 紧凑 JSON 字符串，无外层数组、换行或额外编码。Stream 中仅有一个名为 `payload` 的字段。

```text
MULTI
SET vdgs:test:{ZHEC:346}:demo-001:latest <JSON> PX 600
XADD vdgs:test:{ZHEC:346}:demo-001:results MAXLEN ~ 30000 * payload <JSON>
EXEC
```

- `latest` 的 600 ms 从 Redis 成功执行 SET 起算，约为三个调度周期。无目标或超时的状态包也会覆盖旧值并续期。过期或不存在时按数据中断处理。
- `results` 不主动设置 TTL，按条数近似裁剪。连续 5 Hz 时约为 100 分钟，可能略多于 30,000 条，停写后不会在 100 分钟后自动清空。需要长期留存时由消费端归档。
- 调用方提供 Redis 客户端及连接参数。适配器检查机场、机位、运行编号与初始化值一致。单个实例只接受比上次成功提交更大的 `seq`。没有跨进程去重或写入者仲裁，每机位应只有一个生产写入者，每次重启使用新的 `run_id`。

## 3. 时间与异常

1. 在线 `seq` 从 0 开始，每个调度周期加 1。`t_ms = 启动时的 Unix 毫秒 + seq × 200`。调度使用单调时钟。业务时间、传感器时间、Stream 自动 ID 和消费者收到消息的时间含义不同。
2. 每路输入最多缓存 8 项。雷达取已完成且结束时间距周期时刻不超过 150 ms 的最新扫描。相机取不晚于周期时刻、年龄不超过 150 ms、与雷达参考时刻绝对差不超过 50 ms 的最近图像。无有效扫描时不单独匹配图像。
3. 调度器只有一个推理工作线程。前一任务仍在运行，或本周期启动已迟到 170 ms 及以上时，跳过新推理。已提交任务最多等到本周期起点后约 175 ms，未及时取得结果则发 `TIMEOUT`，迟到结果不另发。推理异常通常发 `INPUT_INVALID / INFERENCE_ERROR`。
4. `processing_ms` 从计划周期起点算到构造消息，包含调度等待及推理，不含 Redis 提交和网络传输。当前没有独立的服务端写入完成时间字段。同步提交阻塞会造成迟到或短时间连续写入，写入报错只记日志并继续后续周期，适配器没有应用层补发队列。不能假定零丢包或恰好一次交付。
5. 现有 `测试验证/回放/run.py` 按 `SESSION_MS` 数据时间生成 JSONL，默认使用旧组合 `avf-001`，没有自动写 Redis。设计中的回放双写尚未接入该入口。90 秒回放应为 450 条，业务时间从 0 至 89,800 ms。

## 4. 消息数据字典

字段使用 JSON 原生类型。`null` 表示当前无值，不能替换为零或上一周期结果。可选诊断字段可能完全缺省。下文以 `avf-002` 为准，消费者应忽略不认识的扩展字段。

### 4.1 运行、时间和输入来源

在线入口把调用方提供的 `meta` 合并进每条消息。`run_id / airport_id / stand_id` 是写入必需的字符串。下表其他元数据应由接入程序按协议提供，`RedisSink` 不自动补齐或校验其全部内容。

|字段|类型与说明|
|---|---|
|`algorithm / schema_version`|字符串，`AVFusion` 和 `1.2`。设计文档版本、接口说明版本与消息版本分别管理|
|`airport_id / stand_id / run_id`|机场、机位、本次运行编号。不可把机位转换成整数|
|`frame_id / frame_ref`|`S` 及坐标定义对象。`origin` 原点定义，`line_id / line_version` 机位线标识与版本，`origin_stop_id` 原点停位线编号，`x_axis / y_axis / z_axis` 轴向|
|`versions`|对象，`calibration` 标定版本或摘要，`models` 模型组合，`taxonomy` 类别库，`config` 运行配置版本|
|`mode / time_base`|在线固定为 `ONLINE / UTC_UNIX_MS`，离线文件为 `REPLAY / SESSION_MS`|
|`seq / t_ms / processing_ms`|整数序号、整数业务毫秒、数值型处理耗时（毫秒）|
|`status / reasons`|总状态字符串和原因字符串数组，详见第 5 节|
|`track_id`|运行内主目标轨迹字符串，如 `ac-001`。无已锁定目标时为空|
|`source.lidar_scan_id / lidar_end_ms`|扫描 ID、扫描完成时间（毫秒），无扫描两者均为空|
|`source.video_frame_id / video_ms`|图像帧 ID、曝光时间（毫秒），没有匹配图像时为空。两路 ID 保留上游提供的字符串或数值|
|`source.pair_skew_ms`|雷达参考时刻减图像曝光时刻，单位毫秒。正值表示图像较早。参考时刻与扫描结束时刻可能不同|
|`source.image_wh_px / motion_compensated`|原图 `[宽,高]` 像素或空。运动补偿标记为布尔值，当前在线适配器固定为 `false`|

### 4.2 飞机和鼻轮的公共字段

`aircraft` 和 `nose_gear` 分别为对象或 `null`。三维位置均为机位系 S 中的米。原点为第一条停位线与中心线的道面交点，+X 朝机位外，+Y 朝面向 +X 时的左侧，+Z 向上。正常进位时 X 递减。

|相对字段|说明|
|---|---|
|`category`|飞机为 `AIRCRAFT`，前轮组为 `NOSE_WHEEL_GROUP`|
|`score_3d`|三维检测分数，数值或空，不能解释为机型概率或定位精度|
|`bbox_3d.center_s_m`|框中心 `[x,y,z]`，不能代替接地点|
|`bbox_3d.size_lwh_m`|框的 `[长,宽,高]`，单位米|
|`bbox_3d.axes / yaw_deg`|尺寸轴系 `BODY`。框的偏航角为度，由 +X 向 +Y 为正。框不可用时整个 `bbox_3d` 为空|
|`bbox_2d_xyxy_px / bbox_2d_source`|原图左上、右下像素坐标 `[x1,y1,x2,y2]` 及来源。飞机框为 `DETECTED`，鼻轮框为 `PROJECTED`，后者是三维框投影。无框时两者为空|

飞机另有 `nose_anchor_s_m` 机鼻锚点 `[x,y,z]`、`heading_deg` 轨迹航向、`heading_state` 和 `heading_sigma_deg`。航向由机尾指向机头，角度按 `[-180°,180°)` 环绕，正对进位约 −180°。航向为跟踪结果，可以与单帧框的偏航角不同。当前有主目标时为 `MEASURED`，未校准的角度标准差为空。

### 4.3 机型与轮廓判断

以下均在 `aircraft.type` 下。按 `level` 解释 `label`，避免把系列当作子型号。

|字段|含义|
|---|---|
|`state / level`|当前机型决策输出 `CONFIRMED` 或 `UNKNOWN`。层级为 `SUBTYPE` 子型号、`MODEL` 系列或 `UNKNOWN`|
|`label / family / subtype`|已确认时 label 为子型号或系列名称。仅系列时 subtype 为空。未知时 label 为 `UNKNOWN`，family 和 subtype 为空|
|`confidence / uncalibrated_score`|校准置信度当前为空。后者为候选内视觉最高原始分，无视觉排序时为空，不能作为已校准置信度|
|`top_k / evidence_age_ms`|最多三个 `[子型号,分数]` 对，未做视觉排序时为空数组。证据年龄以毫秒计，当前决策填 0|
|`source`|决策路径或未能细分的原因。常见 `LIDAR_UNIQUE` 激光唯一、`CANDIDATE_CLASSIFIER` 候选内视觉分类、`CANDIDATE_TEMPLATE` 几何模板。缺类或视觉不明确时仍可能只确认系列|
|`geometry.library / policy`|机型库与轮廓判断策略版本，如 `pl-1.0` 和 `contour-1.0`|
|`geometry.features_m`|稳定几何特征对象，仅含可用项。`length_min / span_min` 是机长和翼展下界，`span` 为翼展，`nose_to_nlg` 为鼻尖至前轮轴距离，`fuselage_width` 为机身宽度，`profile` 为距鼻尖 1、2、4 米处的全宽数组。当前点云提取器不提供完整机长 `length`|
|`geometry.candidates / distances`|完整候选名称数组和按型号、特征保存的无量纲归一化残差。`top_k` 不代表全部激光候选|
|`geometry.reason`|`MATCH` 表示有候选，`INSUFFICIENT_GEOMETRY` 表示证据不足，`OUT_OF_LIBRARY` 表示无匹配，`UNSUPPORTED_UNIQUE` 表示缺乏确认唯一结果的交叉证据|
|`geometry.template_rms / visual_status`|条件字段。模板比较时可有每个候选的归一化均方根残差，模板作出选择时可附视觉不可用原因|

`type.source` 还可能为几何拒识原因、`CLASS_COVERAGE_INCOMPLETE`、`VISUAL_UNAVAILABLE`、`VISUAL_AMBIGUOUS`、`INVALID_SCORES` 或 `NO_CLASSIFIER`。确认等级由 `state / level` 判定。旧组合 `avf-001` 可带 `weights_v_l` 且缺少轮廓诊断，请按 `versions.models` 区分。

### 4.4 鼻轮位置

|字段|含义|
|---|---|
|`nose_gear.visibility`|当前输出 `BOTH_TIRES` 或 `UNKNOWN`|
|`nose_gear.contact.state`|`MEASURED` 本周期可用，`UNAVAILABLE` 不可用|
|`nose_gear.contact.definition`|`AXLE_MIDPOINT_NORMAL_PROJECTION`，双胎轮轴中点沿局部道面法向投影|
|`nose_gear.contact.point_s_m`|接地参考点 `[X,Y,Z]`，单位米。X 为相对首条停位线原点的纵向坐标，Y 为横向坐标，Z 为高程。不可用时为 `null`|
|`nose_gear.contact.ground_source / sigma_xyz_m`|有效时道面来源为 `LOCAL_FIT`，无效时为空。三轴标准差尚未校准，当前为空|
|`nose_gear.contact.reason`|有效时为空，无效时给出未检测、地面拟合失败、轮胎支撑不足等原因|

接地点原因包括 `NO_DETECTION`、`GROUND_INVALID`、`INSUFFICIENT_TIRE_SUPPORT`、`SHORT_ARC`、`AMBIGUOUS_GEOMETRY`、`AXIS_DISAGREEMENT`。只有 `contact.state=MEASURED` 且三维坐标有效时才使用。`MEASURED` 表示产生了量测，不能据此推断达到 5 cm 精度要求。

## 5. 总状态与读端处理

|`status`|典型 `reasons`|读端行为|
|---|---|---|
|`OK`|可带 `UNCERTAINTY_UNCALIBRATED`、`SCAN_UNCOMPENSATED`|目标主要字段可用。仍需检查机型层级和各字段有效性|
|`PARTIAL`|`CAMERA_MISSING`、`NO_VISUAL_MATCH`、`TYPE_UNCONFIRMED` 或接地点原因|按字段读取。机型未知时鼻轮接地点仍可能有效|
|`NO_TARGET`|`ACQUIRING` 或 `NO_TARGET`|尚在锁定或未选中主目标，不能据此断言现场无飞机|
|`AMBIGUOUS`|`AMBIGUOUS`|多个目标难以区分|
|`INPUT_INVALID`|`LIDAR_MISSING`、`INFERENCE_ERROR`|检查雷达或推理日志|
|`TIMEOUT`|`DEADLINE`|本周期未取得及时结果，不能沿用上周期量测|

后四种状态下，`track_id / aircraft / nose_gear` 均为 `null`。`reasons` 允许多项，包含提示信息时仍可为 `OK`。读端要区分“收到了无效状态”和“未收到新消息”。

## 6. 读取示例

下面使用已连到测试库的 `redis-cli`。实时界面可轮询 `latest`，每 200 ms 一次，按序号去重。轮询会重复读或漏过中间消息。要求逐条处理时使用 `XREAD`。

```sh
redis-cli --raw GET 'vdgs:test:{ZHEC:346}:demo-001:latest'
redis-cli PTTL 'vdgs:test:{ZHEC:346}:demo-001:latest'
redis-cli XRANGE 'vdgs:test:{ZHEC:346}:demo-001:results' - + COUNT 2
redis-cli XREAD COUNT 20 BLOCK 1000 STREAMS 'vdgs:test:{ZHEC:346}:demo-001:results' 0-0
```

- `GET` 的返回值直接解析一次 JSON。`XREAD` 和 `XRANGE` 从每条记录取出 `payload` 再解析一次 JSON。游标 `0-0` 从仍保留的记录开始。仅等未来消息时，首次可用 `$`，后续用已处理的最后一个 Stream ID。
- `BLOCK 1000` 是最长等待 1 秒，有消息时即可返回。不要用 Stream ID 代替事件时间。读端持久化成功处理后的最后游标，按 `(airport_id, stand_id, run_id, seq)` 去重。同一运行内序号跳变时检查漏读、裁剪或发布失败。
- 校验机场、机位、协议版本、坐标系和消息时间。在线时比较经时钟同步的当前时间与 `t_ms`，按业务允许的最大年龄拒绝过旧结果。600 ms 是缓存保留时间。业务允许的延迟限值仍需部署时确定。

下面的 Python 示例使用已有 `redis-py` 客户端，返回当前包的接地点。`max_age_ms` 由调用方传入。无值时需配合总状态和原因排查，示例只演示坐标读取。

```python
import json
import math
import time

def current_contact(client, key, airport, stand, max_age_ms):
    raw = client.get(key)
    if raw is None:
        return None
    row = json.loads(raw)
    if (row["airport_id"], row["stand_id"]) != (airport, stand):
        return None
    if (row["schema_version"], row["frame_id"]) != ("1.2", "S"):
        return None
    if row["mode"] != "ONLINE" or row["time_base"] != "UTC_UNIX_MS":
        return None
    age = time.time_ns() // 1_000_000 - row["t_ms"]
    if not 0 <= age <= max_age_ms or row["status"] not in ("OK", "PARTIAL"):
        return None
    contact = (row.get("nose_gear") or {}).get("contact") or {}
    point = contact.get("point_s_m")
    if contact.get("state") != "MEASURED" or not isinstance(point, list):
        return None
    if len(point) != 3 or not all(type(v) in (float, int) and math.isfinite(v) for v in point):
        return None
    return row["run_id"], row["seq"], point
```

## 7. 完整 JSON 示例

以下为构造的接口示例，坐标、时间、标定及场景均为示意。机型字段由 avf-002 的决策函数根据模拟几何特征生成。线上实际传输为单行 JSON。

### 7.1 激光唯一确认且鼻轮接地点可用

```json
{
  "algorithm": "AVFusion",
  "schema_version": "1.2",
  "airport_id": "ZHEC",
  "stand_id": "346",
  "run_id": "demo-001",
  "mode": "ONLINE",
  "time_base": "UTC_UNIX_MS",
  "frame_id": "S",
  "frame_ref": {
    "origin": "FIRST_STOP_CENTERLINE_INTERSECTION",
    "line_id": "demo-center",
    "line_version": "demo-v1",
    "origin_stop_id": 1,
    "x_axis": "OUTBOUND",
    "y_axis": "LEFT_FACING_OUTBOUND",
    "z_axis": "UP"
  },
  "versions": {
    "calibration": "demo-cal",
    "models": "avf-002",
    "taxonomy": "pl-1.0",
    "config": "demo-v1"
  },
  "seq": 10,
  "t_ms": 1798156802000,
  "source": {
    "video_frame_id": 100,
    "video_ms": 1798156801940,
    "lidar_scan_id": 200,
    "lidar_end_ms": 1798156801990,
    "pair_skew_ms": 0,
    "motion_compensated": false,
    "image_wh_px": [4096, 3000]
  },
  "processing_ms": 42.5,
  "status": "OK",
  "reasons": ["UNCERTAINTY_UNCALIBRATED", "SCAN_UNCOMPENSATED"],
  "track_id": "ac-001",
  "aircraft": {
    "category": "AIRCRAFT",
    "score_3d": 0.96,
    "bbox_3d": {
      "center_s_m": [62.4, 0.04, 12],
      "size_lwh_m": [72.7, 79.8, 24],
      "axes": "BODY",
      "yaw_deg": -180.0
    },
    "bbox_2d_xyxy_px": [70, 310, 4010, 2450],
    "bbox_2d_source": "DETECTED",
    "nose_anchor_s_m": [26.05, 0.04, 5.3],
    "heading_deg": -180.0,
    "heading_state": "MEASURED",
    "heading_sigma_deg": null,
    "type": {
      "label": "A380-800",
      "level": "SUBTYPE",
      "subtype": "A380-800",
      "family": "A380",
      "state": "CONFIRMED",
      "confidence": null,
      "top_k": [],
      "uncalibrated_score": null,
      "evidence_age_ms": 0,
      "source": "LIDAR_UNIQUE",
      "geometry": {
        "library": "pl-1.0",
        "policy": "contour-1.0",
        "features_m": {
          "span": 79.8,
          "fuselage_width": 7.14,
          "length_min": 62.0
        },
        "candidates": ["A380-800"],
        "distances": {
          "A380-800": {
            "fuselage_width": 0.0,
            "span": 0.03333333333333144
          }
        },
        "reason": "MATCH"
      }
    }
  },
  "nose_gear": {
    "category": "NOSE_WHEEL_GROUP",
    "score_3d": 0.83,
    "bbox_3d": {
      "center_s_m": [31.2, 0.04, 0.62],
      "size_lwh_m": [1.24, 1.35, 1.24],
      "axes": "BODY",
      "yaw_deg": -180.0
    },
    "bbox_2d_xyxy_px": [1950, 2000, 2140, 2240],
    "bbox_2d_source": "PROJECTED",
    "visibility": "BOTH_TIRES",
    "contact": {
      "state": "MEASURED",
      "definition": "AXLE_MIDPOINT_NORMAL_PROJECTION",
      "point_s_m": [31.21, 0.04, 0.0],
      "sigma_xyz_m": null,
      "ground_source": "LOCAL_FIT",
      "reason": null
    }
  }
}
```

### 7.2 推理超时

同一运行的下一周期。超时仍写入两处，避免消费者把旧接地点当作当前结果。

```json
{
  "algorithm": "AVFusion",
  "schema_version": "1.2",
  "airport_id": "ZHEC",
  "stand_id": "346",
  "run_id": "demo-001",
  "mode": "ONLINE",
  "time_base": "UTC_UNIX_MS",
  "frame_id": "S",
  "frame_ref": {
    "origin": "FIRST_STOP_CENTERLINE_INTERSECTION",
    "line_id": "demo-center",
    "line_version": "demo-v1",
    "origin_stop_id": 1,
    "x_axis": "OUTBOUND",
    "y_axis": "LEFT_FACING_OUTBOUND",
    "z_axis": "UP"
  },
  "versions": {
    "calibration": "demo-cal",
    "models": "avf-002",
    "taxonomy": "pl-1.0",
    "config": "demo-v1"
  },
  "seq": 11,
  "t_ms": 1798156802200,
  "source": {
    "video_frame_id": 101,
    "video_ms": 1798156802140,
    "lidar_scan_id": 201,
    "lidar_end_ms": 1798156802190,
    "pair_skew_ms": 0,
    "motion_compensated": false,
    "image_wh_px": [4096, 3000]
  },
  "processing_ms": 175.2,
  "status": "TIMEOUT",
  "reasons": ["DEADLINE"],
  "track_id": null,
  "aircraft": null,
  "nose_gear": null
}
```

## 8. 已验证的频率和范围

2026-12-25 在本地独立 Redis 8.0.5 通过 Unix 套接字测试，关闭 TCP 和持久化。使用实际 `serve` 和 `RedisSink`，将历史 `pilot-051-001` 回放中的识别结果作为推理替身，输入队列为空。该测试仅度量调度、序列化和写入，未包含现场设备、模型推理、远程网络和生产负载。

|检查项|结果|
|---|---|
|单机位 90 秒窗口|450 个周期，序号 0–449。Stream 共 450 条，每次 SET 后检查最新值与对应 payload，450 次一致|
|业务时间|相邻 `t_ms` 均相差 200 ms|
|Redis 到达间隔|按 449 个相邻 Stream 自动 ID 的毫秒部分计算。最小 197 ms，中位 200 ms，P95 和 P99 均 201 ms，最大 204 ms，平均 200 ms，即 5.00 Hz|
|过期和保留|末次写入后最新值剩余 599 ms，停写 700 ms 后最新值已消失。结果流未设过期，仍为 450 条|
|异常验证|重复发布同一末序号被拒绝。另用 260 ms 慢推理替身测试，两个调度周期均成功写入 TIMEOUT|
|离线文件|`pilot-051-001`、`pilot-052-001` 各 450 条，相邻业务时间均相差 200 ms。该检查不代表在线到达速率|

**未验证项**　现场持续运行时的实际到达间隔、有效识别率、多机位并发、网络中断恢复及超过 30,000 条时的实际裁剪范围。没有连接或写入生产 Redis。

本地原始间隔记录保存在工程的 `测试验证/结果/P12-001/redis_intervals.csv`，摘要为同目录的 `summary.json`。第 6 节的四条读取命令已在单独的隔离实例使用第 7 节两条消息验证。
