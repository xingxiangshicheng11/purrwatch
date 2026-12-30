# 数据库表结构约定

当前框架使用 SQLite（路径由 `PURRWATCH_DB_PATH` 控制，默认 `data/purrwatch.db`），后续可迁移 PostgreSQL。以下为表与主要字段约定。

多用户隔离说明：`cats`、`cameras`、`devices`、`sensor_nodes`、`sensor_readings`、`events`、`activity_records`、`recordings`、`alerts`、`control_commands`、`auto_rules`、`roi_configs` 均包含 `owner_id` 字段指向所属用户；旧库启动时自动补列并把历史数据归属默认 `demo` 用户。

## users

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 用户 ID |
| username | TEXT UNIQUE | 登录用户名 |
| password_hash | TEXT | 加盐密码哈希（PBKDF2-SHA256） |
| role | TEXT | 角色，默认 `user`（预留给后续管理员扩展） |
| token_version | INTEGER | Token 版本号，默认 0；修改密码时递增，使旧 Token 立即失效 |
| display_name | TEXT | 页面显示昵称，可空；不影响登录账号 `username` |
| avatar_data_url | TEXT | 头像图片 data URL（jpeg/png/webp，上限 300KB），可空 |
| created_ts_ms | INTEGER | 创建时间 |

默认演示账号：`demo` / `demo123456`。

## cats

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 猫 ID |
| name | TEXT | 名称 |
| breed | TEXT | 品种，可空 |
| age | INTEGER | 年龄，可空 |
| weight_kg | FLOAT | 体重，可空 |
| gender | TEXT | 性别，可空 |
| tag | TEXT | 一句话简介，可空 |
| reference_images | JSON/TEXT | 参考图片路径列表；预留给后续个体识别扩展，第一版不参与识别 |
| created_ts_ms | INTEGER | 创建时间 |

## cameras

| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 摄像头 ID，如 `cam_bowls` |
| name | TEXT | 摄像头名称 |
| location | TEXT | 安装区域 |
| rtsp_url | TEXT | RTSP 地址 |
| hls_url | TEXT | HLS 播放地址 |
| status | TEXT | `online` / `offline` |
| last_seen_ts_ms | INTEGER | 最近心跳上报时间，可空；超过离线阈值判定离线 |
| created_ts_ms | INTEGER | 创建时间 |

## devices

| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 设备 ID |
| name | TEXT | 设备名称 |
| device_type | TEXT | 任意设备类型字符串；示例 `ac` / `fan` / `humidifier` / `dehumidifier` / `pet_feeder` / `water_fountain` / `air_purifier`，不限制为预置枚举 |
| room | TEXT | 房间，可空；设备列表可按 room 筛选 |
| brand | TEXT | 品牌，可空 |
| model | TEXT | 型号，可空 |
| online | BOOLEAN | 是否在线 |
| state | JSON/TEXT | 设备状态，任意 JSON 对象，用于保存该设备自定义字段 |
| last_seen_ts_ms | INTEGER | 最近状态/心跳上报时间，可空；超过离线阈值判定离线 |
| manual_override_ts_ms | INTEGER | 最近一次手动控制暂停自动规则的时间，可空；重新授权后清空 |
| created_ts_ms | INTEGER | 创建时间 |

## device_authorizations

| 字段 | 类型 | 说明 |
|---|---|---|
| device_id | TEXT PK | 设备 ID |
| authorized | BOOLEAN | 是否授权自动控制 |
| updated_ts_ms | INTEGER | 更新时间 |

## auto_rules

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 规则 ID |
| device_id | TEXT | 设备 ID |
| description | TEXT | 规则描述 |
| condition | JSON/TEXT | 条件表达式 |
| enabled | BOOLEAN | 是否启用 |
| created_ts_ms | INTEGER | 创建时间 |

## control_commands

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 指令 ID |
| command_id | TEXT | 指令业务 ID |
| device_id | TEXT | 设备 ID |
| command | TEXT | 指令内容 |
| params | JSON/TEXT | 参数 |
| status | TEXT | `pending` / `success` / `failed` |
| message | TEXT | 执行回执信息 |
| issued_ts_ms | INTEGER | 下发时间 |
| acked_ts_ms | INTEGER | 回执时间，可空 |

## sensor_readings

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 自增 ID |
| node_id | TEXT | 传感器节点 ID |
| ts_ms | INTEGER | 时间戳 |
| food_g | FLOAT | 食盆重量，可空；N5/N6 三块 BearPi 固定为 NULL；旧节点/模拟器数值不得当作真实硬件称重 |
| water_g | FLOAT | 水盆重量，可空；N5/N6 三块 BearPi 固定为 NULL；软件模拟称重为 `SIMULATED` |
| temp_c | FLOAT | 温度 ℃，可空（IA1） |
| humidity | FLOAT | 相对湿度 %RH，可空（IA1） |
| illuminance | FLOAT | 光照强度 lux，可空（IA1/BH1750） |
| pir_motion | BOOLEAN | PIR 人体/热源活动，可空（IS1）；不代表猫识别/猫在场 |
| smoke_mv | FLOAT | MQ-2 未经标定的原始 ADC 读数 mV，可空（SF1）；不代表 ppm 或准确烟雾浓度 |
| smoke_alarm | BOOLEAN | 旧协议/模拟器显式烟感报警状态，可空；当前 SF1 固件不发送 |
| sampling_mode | TEXT | `normal` / `focus` |

## events

| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 事件 ID |
| camera_id | TEXT | 摄像头 ID |
| event_type | TEXT | 事件类型 |
| category | TEXT | `eating` / `drinking` / `anomaly` |
| cat_id | TEXT | 猫 ID，可空；第一版统一为 NULL，字段保留给后续个体识别/历史数据兼容 |
| identity | TEXT | `confirmed` / `uncertain`；第一版统一为 `uncertain` |
| confidence | FLOAT | 置信度 |
| start_ts_ms | INTEGER | 开始时间 |
| end_ts_ms | INTEGER | 结束时间 |
| weight_change_g | FLOAT | 重量变化，可空 |
| clip_path | TEXT | 事件片段路径，可空 |
| meta | JSON/TEXT | 附加信息 |
| created_ts_ms | INTEGER | 入库时间 |

## activity_records

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 自增 ID |
| camera_id | TEXT | 摄像头 ID |
| zone | TEXT | 活动区域：`food` / `water` / `forbidden` |
| cat_id | TEXT | 猫 ID，可空；第一版统一为 NULL，字段保留给后续个体识别/历史数据兼容 |
| identity | TEXT | `confirmed` / `uncertain`；第一版统一为 `uncertain` |
| track_id | TEXT | AI 跟踪 ID，可空 |
| enter_ts_ms | INTEGER | 进入区域时间 |
| leave_ts_ms | INTEGER | 离开区域时间，可空（进行中或异常中断时为空） |
| duration_s | FLOAT | 停留时长（秒），可空 |
| created_ts_ms | INTEGER | 入库时间 |

## pir_activity_records

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 自增 ID |
| owner_id | INTEGER | 所属用户 ID |
| node_id | TEXT | PIR 节点 ID（如 `pir-01`） |
| start_ts_ms | INTEGER | 夜间热源活动区间开始时间 |
| end_ts_ms | INTEGER | 活动区间结束时间，进行中为 NULL |
| last_true_ts_ms | INTEGER | 最近一次 `pir_motion=true` 时间，用于 10 秒宽限合并 |
| duration_s | FLOAT | 活动时长（秒），关闭时写入 |
| alert_id | INTEGER | 本次活动区间对应的告警 ID（可空） |
| created_ts_ms | INTEGER | 入库时间 |
| updated_ts_ms | INTEGER | 更新时间 |

## recordings

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 自增 ID |
| camera_id | TEXT | 摄像头 ID |
| file_path | TEXT | 录像文件路径 |
| start_ts_ms | INTEGER | 分段开始时间 |
| end_ts_ms | INTEGER | 分段结束时间 |
| size_mb | FLOAT | 文件大小估算 |
| status | TEXT | `ready` / `recording` / `deleted` |

## alerts

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 自增 ID |
| event_id | TEXT | 关联事件 ID，可空 |
| level | TEXT | `info` / `warning` / `critical` |
| title | TEXT | 标题 |
| message | TEXT | 内容 |
| created_ts_ms | INTEGER | 创建时间 |
| read | BOOLEAN | 是否已读 |

## app_settings

| 字段 | 类型 | 说明 |
|---|---|---|
| key | TEXT PK | 设置分组键：多用户下为 `user:{user_id}`；旧版 `system` 记录迁移给 `demo` 用户 |
| value | JSON | 设置项 JSON：温湿度上下限、食水低重量提醒值、离线阈值、录像保留天数、烟感电压阈值等（每个用户独立） |
| updated_ts_ms | INTEGER | 更新时间 |

默认值：`temp_min_c=18`、`temp_max_c=30`、`humidity_min=30`、`humidity_max=70`、`food_low_g=80`、`water_low_g=150`、`offline_threshold_s=30`、`command_ack_timeout_s=30`、`recording_retention_days=7`、`smoke_mv_threshold=1500.0`、`pir_night_enabled=true`、`pir_night_start="22:00"`、`pir_night_end="07:00"`。

## care_item_states

| 字段 | 类型 | 说明 |
|---|---|---|
| owner_id | INTEGER PK | 所属用户 ID |
| item_key | TEXT PK | 待办项稳定键（如 `cat3-ref`、`cat3-w`） |
| done | BOOLEAN | 是否已完成 |
| updated_ts_ms | INTEGER | 更新时间 |

## roi_configs

| 字段 | 类型 | 说明 |
|---|---|---|
| camera_id | TEXT PK | 摄像头 ID |
| zones | JSON | 食盆/水盆/禁区 ROI 配置 |
| updated_ts_ms | INTEGER | 更新时间 |

## device_limits

| 字段 | 类型 | 说明 |
|---|---|---|
| device_id | TEXT PK | 设备 ID |
| daily_operation_limit | INTEGER | 每日操作次数限制，可空表示不限制 |
| single_feed_limit | FLOAT | 单次出粮/出水量限制，可空表示不限制 |
| updated_ts_ms | INTEGER | 更新时间 |

## sensor_nodes

| 字段 | 类型 | 说明 |
|---|---|---|
| node_id | TEXT PK | 传感器节点 ID，如 `env-01`（E53-IA1）、`pir-01`（E53-IS1）、`smoke-01`（E53-SF1）；旧称重模拟节点 `bowls-01` 保留兼容 |
| name | TEXT | 节点名称，可空 |
| location | TEXT | 节点位置，可空 |
| online | BOOLEAN | 后端判定节点是否在线（ONLINE/OFFLINE 的数据来源；UNKNOWN 由前端在缺少状态时处理） |
| last_seen_ts_ms | INTEGER | 最近心跳/遥测时间；在线状态与数据新鲜度需区分，旧数据标注为 STALE |
| sampling_mode | TEXT | `normal` / `focus` |
| updated_ts_ms | INTEGER | 更新时间；`sensor_readings` 与节点表均按 `owner_id` 做多用户隔离 |
