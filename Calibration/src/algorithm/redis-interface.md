# Calibration 标定结果接口

**VDGS　/　Redis v1　/　2026-12-25**　适用于单机自动标定和人工标定。

设备安装完成后运行一次 Calibration。求解成功时，程序先保存本地结果，随后按机场和机位发布一份完整配置并退出。业务进程在启动或明确重载时读取配置，无需逐帧调用标定程序。

### 读取一个机位

| 项目 | 约定 |
|---|---|
| Redis 类型 | Hash。每个机场和机位组合保留一份当前值 |
| Key | `vdgs:calibration:<airport>:<stand>` |
| 固定字段 | `calibration.json` |
| Value | 本地 `calibration.json` 的原始 UTF-8 字节，含完整 JSON 对象 |
| 生命周期 | 不设过期时间。重复发布相同字节保持原值。更新需提供旧值摘要 |
| 标识 | 机场为四位大写代码。机位用算法返回的规范字符串，保留前缀与前导零 |

以花湖机场 346 机位为例，使用一条命令读取全部数据。

```redis
HGET vdgs:calibration:ZHEC:346 calibration.json
```

wellocean 上使用 `westwell` 账户，通过本机 Unix 套接字访问 DB 0。以下命令可在任意目录执行。示例机位需要先完成发布，安装程序不会预填标定数据。

```bash
ROOT="$HOME/mingqi_workspace/VDGS/Calibration"
"$ROOT/bin/vdgs-redis-cli" HGET vdgs:calibration:ZHEC:346 calibration.json
"$ROOT/bin/vdgs-redis-cli" PTTL vdgs:calibration:ZHEC:346
```

`HGET` 返回空值表示尚无该字段。`PTTL` 返回 `-1` 表示键无过期时间，`-2` 表示键不存在。以字段读取结果判断有无标定。连接失败时不能推断机位未标定。

### 使用边界

完整标定使用 `vdgs.calibration.v1`。另有 `stand_line.json` 字段供未标定机位查询模板，见末节。原图、叠加图、点云、人工标记、`extrinsics.json` 诊断和 `run.json` 清单留在本地。一个机位如果有多套设备，需分配独立 Redis 实例或数据库，本版键中不含设备号。

**写入成功仅表示数据已保存。** `approved` 保持 `false`。停止线匹配只核对条数，无法证明机位身份或外参绝对精度。业务侧需按现场流程确认机位、设备和标定结果后再启用。

## 01　单次发布与重标定

### 从设备运行

wellocean 的启动脚本默认启用本地 Redis。每次求解指定一个新目录。自动分支使用固定相机配置，人工分支使用与图像匹配的内参、原图、标注和 OT128 数据。以下文件路径为示例。

```bash
CAL="$HOME/mingqi_workspace/VDGS/Calibration/bin/vdgs-calibration"
"$CAL" auto --airport ZBAA --stand G336 --video ./rgb.mp4 \
  --output ./run-g336 --redis

"$CAL" manual --airport ZHEC --stand 346 --capture ./capture \
  --image ./frame.png --annotation ./annotation.json \
  --start 60 --end 180 --output ./run-346 --no-redis
```

`--no-redis` 仅生成本地结果，适合先审核后发布。`--start` 和 `--end` 使用采集开始后的秒数，包含起点，排除终点。批量 `auto --fleet` 忽略环境中的发布设置，显式传入 `--redis` 会报参数错误。

### 发布已保存的结果

```bash
"$CAL" publish --run ./run-346
```

只读取同一目录的 `run.json` 和 `calibration.json`，检查成功状态、匹配状态、文件摘要、机场机位、矩阵和传感器关系。存在 `match_failed.json` 时拒绝发布。补发不需要视频或点云，不改动原文件。目录必须来自可信的标定流程。

### 替换已有配置

先从当前字段的原始字节取得 SHA-256，结合现场审核记录确认要替换的版本。把经确认的 **64 位小写十六进制** 摘要作为参数。不要自动取最新摘要再无条件重试。下一页给出了字节读回示例。

```bash
"$CAL" publish --run ./run-346-new --replace-sha256 "$OLD_SHA256"
```

同一值重试返回 `unchanged`。不同值须与指定的旧版本对应，旧值缺失、版本不符或存在过期时间均拒绝替换。程序用 `WATCH` 监视整键，在事务中写入、读回并核对字节与键的有效期，保留其他字段。历史版本请在本地留存。

### 从源码运行

将上述 `"$CAL"` 换成工程根目录下的 `python -B -m algorithm`。安装 `requirements-lock.txt`。源码在设置 `VDGS_REDIS_URL` 后默认启用单次发布，未设置时默认仅保存文件。显式要求发布却缺少连接地址会返回 4。

## 02　业务读取与坐标变换

### Python 读取示例

在 wellocean 上使用 `$HOME/mingqi_workspace/VDGS/Calibration/current/.venv/bin/python` 执行。下例只读取并校验数据，打印可供人工核对的版本摘要，不修改设备配置。读取失败时停止加载，避免以默认矩阵替代缺失的标定。

```python
import hashlib, json
from pathlib import Path
import redis

root = Path.home() / "mingqi_workspace/VDGS/Calibration"
airport, stand = "ZHEC", "346"
key = f"vdgs:calibration:{airport}:{stand}"
with redis.Redis(unix_socket_path=str(root / "redis/redis.sock"),
                 socket_timeout=3, decode_responses=False) as db:
    raw = db.hget(key, "calibration.json")
if raw is None:
    raise LookupError(key)
doc = json.loads(raw.decode("utf-8"))
if (doc["schema"], doc["airport"], doc["stand"]) != (
        "vdgs.calibration.v1", airport, stand):
    raise ValueError("unexpected calibration")
if doc["match"]["status"] != "matched":
    raise ValueError("unmatched")
print(hashlib.sha256(raw).hexdigest())
print(doc["status"], doc["approved"])
T = doc["T_stand_from_lidar"]
```

按原始字节计算摘要，保留空格、缩进及文件尾换行。重新序列化 JSON 或对终端显示文本计算摘要都可能改变结果。生产接入还应核对设备配置、分辨率、变换链和现场审核记录。

### 矩阵与方向

`T_A_from_B` 为按行保存的 4×4 数组，平移单位为米，左乘齐次列向量。例 `p_stand = T_stand_from_lidar @ [x, y, z, 1]ᵀ`。点云原始坐标必须属于同一台已标定的 OT128。

| 坐标系 | 轴向与使用约定 |
|---|---|
| `stand` | 原点为靠航站楼一端的 T 形交点。+X 远离航站楼，面向 +X 的左侧为 +Y，+Z 向上 |
| `lidar` | OT128 传感器系。+Z 向上，方位角从 +Y 朝 +X 增加 |
| `camera` | OpenCV 光学系。+X 向右，+Y 向下，+Z 向前 |
| 像素 | 左上角像素中心为 (0, 0)，u 向右，v 向下，尺寸为 [宽, 高] |

闭环关系为 `T_stand_from_camera @ T_camera_from_lidar = T_stand_from_lidar`。变换到相机系后只投影正深度点。原图使用 `camera` 的 K 和畸变，去畸变图使用 `rectified_camera`，不要重复校正。

### S 系停位线与机型

`calibration.json` 内的 `stand_line` 与 `stand_line.json` 使用同一份 `vdgs.stand-line.v1` 属性。`frame_id=S` 对应原有 `stand` 坐标系，原外参矩阵无需再平移或换轴。`frame_ref.origin=FIRST_STOP_CENTERLINE_INTERSECTION`，即第一条靠楼停位线与中线的交点。`origin_stop_id=1` 为整数。三个轴分别为 `x_axis=OUTBOUND`、`y_axis=LEFT_FACING_OUTBOUND` 和 `z_axis=UP`。

`frame_ref.line_id` 为 `<airport>:<stand>`。`line_version` 是有序 `template_stops` 整体的 SHA-256。使用 Python `json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)` 的 UTF-8 字节，包含机型与几何，不包含实测值。读取配置时同时核对机位、版本和模板标识。

| `stops[]` 属性 | 读取规则 |
|---|---|
| `stop_id`、`stop_uid` | 模板整数 ID，从 1 开始。限定名为 `<airport>:<stand>:<layout_id>:<id>`。同一模板下，观测变化不改变 ID |
| `aircraft`、`aircraft_labels`、`aircraft_known` | 保留机型原串，按空白分词，保留斜杠组合。空串对应空数组和 false。机型来自模板，未经视觉识别 |
| `template_x_m`、`template_y_range_m` | 模板纵向位置与横向范围，单位米 |
| `template_center_s_m`、`template_endpoints_s_m` | 中线交点 [x,0,0] 与模板两端点。单侧线的交点位于中线，不取线段几何中点 |
| `observed_x_m`、`observed_center_s_m` | 图像峰值纵向位置及其在中线上的交点 [x,0,0]，不提供实测线长 |
| `observed_minus_template_x_m` | 实测 X 减模板 X，正值表示更远离航站楼。仅供复核，不能当作相对真值的误差 |
| `attributes_source`、`observation_source` | 属性来自 `template_stops`。自动观测为 `image_peak_from_first_stop`，人工为 `image_peak_from_marked_O`，无观测时为空 |
| `status` | 有观测为 `candidate`，无观测为 `template_only`。两种状态均未批准选线 |

自动标定的 `origin_source=first_image_peak`，首个观测 X 为 0。人工标定的 `origin_source=marked_O`，以手标的 T 形交点 O 为原点，保留视觉首峰相对 O 的偏移。只有模板时 `origin_source=template`。两组数据按 X 严格递增配对，`association=ascending_x_order`，`match_scope=stop_count_only`。条数一致不代表机型、位置或长度通过验证。仅有模板时两项均为 null。`approved` 与 `stand_identity_verified` 均为 false。

### 已封存结果离线升级

以下命令在 wellocean 的 `Calibration/src` 开发区运行。`--run` 仅需旧版原始 `run.json` 和 `calibration.json`。升级程序核对原始摘要与状态，用原文件中的模板和观测补充字段，不查询现行机位库，不重算外参，不发布 Redis。

```bash
.venv/bin/python -B -m algorithm upgrade --run ./old --output ./extended
.venv/bin/python -B -m tests.validation --run ./extended --output ./checked
```

必须使用源目录外的新目录。`extended/run.json` 使用 `vdgs.stand-line-upgrade.v1`，记录原清单和原结果的 SHA-256。`scope=upgraded_product` 仅核对新清单与结果，视频和点云复核仍使用原完整目录。经确认后使用 `publish --run ./extended`，替换已有值仍需核对旧摘要。

## 03　JSON 字段字典

所有字段都位于同一个 JSON 对象内。下表中点号表示嵌套层级。接收方应拒绝未知的协议版本，并允许同版本新增可选字段。

### 身份、来源与匹配状态

| 字段 | 类型和语义 |
|---|---|
| `schema`、`translation_unit` | 固定字符串 `vdgs.calibration.v1`、`m` |
| `airport`、`stand`、`layout_id` | 机场、机位和模板标识，均为字符串 |
| `mode`、`status`、`approved` | `auto` 对应 `estimated`，`manual` 对应 `manual_review`。两种模式均为布尔值 `false` 表示待审核 |
| `algorithm_sha256` | 求解器及配置指纹。更新参数使用完整文件摘要，两者用途不同 |
| `provenance` | `solver`、`rig_source`、`profile_status` 记录算法和配置来源。`input_height_used` 表示是否使用输入高度，`independent_ground_truth_verified` 为 false |
| `match` | `status=matched`，`scope=stop_count_only`。`expected_count` 等于 `observed_count`，`stand_identity_verified` 为 false |
| `stand_line` | `template_stops` 保存模板停止线及其机型和几何信息。`observed_x_m` 按 X 递增保存实测位置，单位米。条数相同仍可能有位置偏差 |

### 传感器与空间信息

| 字段 | 类型和语义 |
|---|---|
| `coordinate_convention` | `notation`、`stand`、`camera`、`lidar`、`pixel` 的文字约定 |
| `lidar`、`ground` | 雷达 `model=OT128`，`frame=lidar`。自动地面来源 `nominal_installation`，含 `constraints`。人工来源 `measured_ot128`，含 `normal`、`height_m`、`tilt_deg` |
| `camera` | 含 `id`、`schema`、`stream`、`status`、`model`、`pixel_origin`、`image_size`、`rectification`。`K` 为 3×3 像素内参，`distortion` 按 `distortion_order` 排列为 [k1, k2, p1, p2, k3] |
| `rectified_camera` | 维持原 `K` 和 `image_size`，`distortion` 五项为零 |
| `T_stand_from_lidar`、`T_lidar_from_stand` | 雷达到机位及其逆变换。`T_lidar_from_lidar` 为单位矩阵 |
| `T_stand_from_camera`、`T_camera_from_stand` | 相机到机位及其逆变换 |
| `T_camera_from_lidar`、`T_lidar_from_camera` | 雷达到相机及其逆变换 |
| `position_in_stand_m` | `lidar` 和 `camera` 分别为传感器在机位系的位置 [x, y, z] |
| `blender` | `T_stand_from_blender_camera` 可用于机位世界系中的相机 `matrix_world`，已做轴向转换。`usage` 为使用说明 |

## 04　返回码与运行维护

### 发布回执

发布成功时标准输出最后一行为 JSON，失败回执在标准错误。下例为隔离实例写入测试的真实回执，已调整排版。求解阶段退出时可能只有诊断信息。

```json
{
  "field": "calibration.json",
  "result": "created",
  "key": "vdgs:calibration:ZHEC:346",
  "sha256": "4f6bbd0d547ba0bbb3aa22c41950840eb405973f08e91da9daa7c3f6be260eb4"
}
```

`result` 为 `created`、`unchanged`、`replaced` 或 `error`。失败时有 `error` 字段，未通过本地校验时省略键和摘要。`sha256` 指本次待发布文件的摘要。`run.json.exit_code` 只描述本地求解，调用端还需检查进程退出码。

| 退出码 | 含义与处理 |
|---|---|
| 0 | 请求的步骤已完成。启用 Redis 时应同时看到成功回执 |
| 2 | 参数、输入、求解或本地校验错误。`invalid_run` 需检查目录、摘要和结果完整性。`upgrade_required` 需先离线升级 |
| 3 | 求解时停止线匹配失败，不写 Redis。检查 `match_failed.json` |
| 4 | `invalid_redis_url`、`missing_redis_client`、`redis_unconfirmed` 或 `concurrent_change_or_disconnect`。检查连接与键类型，先读回核对再补发。断连时服务端可能已提交 |
| 5 | `version_conflict`、`missing_previous`、`key_has_ttl` 或 `field_has_ttl`。检查旧版本及有效期，保留现场值，禁止自动覆盖 |

### 连接与落盘

wellocean 采用用户服务 `vdgs-calibration-redis.service`，只打开本机私有套接字 `/home/westwell/mingqi_workspace/VDGS/Calibration/redis/redis.sock`，TCP 端口关闭。启用 AOF 和 `appendfsync always`，使用 `noeviction`。持久化文件保存在 `redis/data/`，仍需另行备份标定目录。只有 Redis 需要常驻。服务随 westwell 用户管理器启动，无人登录的冷启动阶段不保证可用。

```bash
systemctl --user is-active vdgs-calibration-redis.service
"$HOME/mingqi_workspace/VDGS/Calibration/bin/vdgs-redis-cli" PING
```

可通过环境变量 `VDGS_REDIS_URL` 指定 `unix:///绝对路径`、`redis://host:6379/0` 或 `rediss://host:6379/0`。不接受查询参数或片段。连接与读写超时各 3 秒。凭证由部署环境注入，不写入结果。自管实例需另行保证持久化、访问控制和无过期策略。写端需允许 WATCH、UNWATCH、MULTI、EXEC、HGET、HSET、PTTL 和支持该命令时的 HPTTL。


## 05　全机场停位线目录

### 同时读取模板和标定

```redis
HMGET vdgs:calibration:ZHEC:346 stand_line.json calibration.json
```

第一个字段返回 `vdgs.stand-line.v1` 机位线对象，直接读取 `frame_ref` 和 `stops[]`。第二个字段仅在成功发布实际标定结果后存在。使用同一条命令获得一致快照。不要以键是否存在判断机位是否标定。

| 目录字段 | 含义 |
|---|---|
| `observation_status` | `template_only` 仅模板，`observed` 有观测 |
| `measurement_source` | `MISSING` 无观测，`SIMULATION` 仿真，`FIELD_UNVERIFIED` 待核验现场结果，`UNVERIFIED` 来源未确定 |
| `missing_field_observation` | 仅待核验现场结果为 false。仿真数据与缺少现场实测均为 true |
| `calibration_sha256` | 配套标定原始字节的 SHA-256。无标定为 null |
| `translation_unit` | 米，取值为 `m` |

缺少观测时，整表及逐条的 `observed_x_m`、逐条的 `observed_center_s_m` 和残差均为空值。模板交点仍可查询。机型空串表示此线未提供机型。目录不能替代设备外参、现场审核或选线许可。

### 初始化与补充

在安装根目录运行。默认只检查，增加 `--write` 后仅补缺失的目录字段。可用 `--airport ZHEC` 指定单一机场。

```bash
cd "$HOME/mingqi_workspace/VDGS/Calibration"
PYTHONPATH="$PWD/current" current/.venv/bin/python -B -P \
  -m management.stand_catalog --socket "$PWD/redis/redis.sock" --write
```

批量初始化会在写入前核对机位库和已有数据，发现冲突时停止。不会创建标定文件或覆盖已有目录。单机位成功发布时，程序在同一事务中维护两个字段并核对读回内容。重复发布相同标定可补齐缺少的目录。旧版结果请先执行离线升级，直接发布会返回 `upgrade_required`。两个字段和机位键均不设置过期时间。
