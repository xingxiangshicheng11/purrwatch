# MQTT 主题与消息契约

所有时间字段统一使用 Unix epoch 毫秒（`ts_ms`），由主机、传感器节点（当前 BearPi / 兼容 ESP32-S3）与手机保持时间同步。JSON 编码使用 UTF-8。

多用户数据归属与身份约定：MQTT 主题不携带用户账号；`camera_id`、`device_id`、`node_id` 必须全局唯一，后台通过数据库记录映射所属用户；未知 ID、未关联用户的消息会被忽略。传感器 Topic 按 `pet/sensor/<node_id>/telemetry|status` 解析，Topic 中的 `<node_id>` 必须与 payload `node_id` 一致；缺失或非法 `node_id` 的消息会被拒绝，不再默认写入 `bowls-01`。

## 主题总览

| 主题 | 方向 | 说明 |
|---|---|---|
| `pet/sensor/{node}/telemetry` | 传感器节点（BearPi/ESP32）→ 后台 | 温湿度、光照、PIR、烟感原始 ADC 与采样模式遥测（旧模拟器/旧节点可含重量字段） |
| `pet/sensor/{node}/status` | 传感器节点 → 后台 | 在线/离线状态与心跳（`online:true/false`），LWT 检测异常离线 |
| `pet/sensor/{node}/cmd/sampling` | 后台 → 节点 | 采样模式指令（当前 N5 三节点固件未启用 focus 切换） |
| `pet/sensor/{node}/cmd/weight` | 后台 → 称重模拟器 | 模拟盆重增量指令（出粮成功后向 `bowls-01` 增加 `delta_food_g`） |
| `pet/ai/{camera}/zone` | AI → 后台 | 猫进入/离开区域事件 |
| `pet/ai/{camera}/event` | AI → 后台 | 疑似进食、疑似饮水、异常事件 |
| `pet/ai/{camera}/tracking` | AI → 后台 | 实时猫检测框、跟踪 ID 与可选身份字段，用于前端画面框选跟随；是否返回个体身份取决于 AI 能力 |
| `pet/ai/{camera}/config/roi` | 后台 → AI | ROI 配置变更通知，AI 收到后刷新区域配置 |
| `pet/device/{device_id}/state` | 设备 → 后台 | 智能设备状态上报 |
| `pet/device/{device_id}/command` | 后台 → 设备 | 手动/自动控制指令 |
| `pet/device/{device_id}/ack` | 设备 → 后台 | 指令执行回执 |

## sensor telemetry

以下是旧称重模拟节点/旧协议示例（`bowls-01` 含模拟称重字段）；当前 N5/N6 三节点只发送各自板型字段，具体见下文三节点约定：

```json
{
  "node_id": "bowls-01",
  "ts_ms": 1797840000000,
  "food_g": 320.5,
  "water_g": 1250.0,
  "temp_c": 24.6,
  "humidity": 52.0,
  "illuminance": 320.0,
  "pir_motion": false,
  "sampling_mode": "normal"
}
```

- `sampling_mode`: `normal` 或 `focus`
- 平时约 1Hz 上传；重点采样 5～10Hz
- `food_g`、`water_g`：N5/N6 三块 BearPi 节点固定上报 `null`；旧节点/模拟器可携带模拟重量，但不能当作真实硬件称重数据。
- `illuminance`（光照强度，单位 lux）、`pir_motion`（人体/热源活动，单位布尔）为可选字段，可空；由 IA1/IS1 扩展板提供时后台可用于自动规则指标。
- `smoke_mv`（MQ-2 原始 ADC 电压，单位 mV）、`smoke_alarm`（旧设备/模拟器显式报警布尔值）为可选字段，可空。**当前 SF1 固件只发送 `smoke_mv`，不发送 `smoke_alarm`**；`smoke_mv` 不换算 ppm/浓度。
- 以下是旧节点/模拟器的通用烟感示例（`smoke_alarm` 仅为旧协议兼容字段，不代表当前 SF1 行为）：

```json
{
  "node_id": "smoke-legacy",
  "ts_ms": 1797840000000,
  "smoke_mv": 1800.0,
  "smoke_alarm": true,
  "sampling_mode": "normal"
}
```

- 后端既有通用烟感规则：显式 `smoke_alarm=true` 或 `smoke_mv >= smoke_mv_threshold`（默认 1500 mV）时生成 critical“烟雾异常”告警和 `anomaly_smoke` 事件（关联用户第一路摄像头，供回放时间轴自动标记），同节点 60 秒内去重。**该阈值是未标定 ADC 电压的启发式策略，不代表已标定烟雾浓度；SF1 正常室内读数远低于阈值，不触发烟雾告警。**
- 超出当前称重能力范围的可选测量字段（如光照、红外等）需先同步契约后再扩展，后台应忽略未知字段。

### 当前三节点约定（N5/N6 固件：IA1 / IS1 / SF1）

| 板型 | Node ID | 只上报的传感器字段 | 说明 |
|---|---|---|---|
| E53-IA1 | `env-01` | `temp_c`、`humidity`、`illuminance` | 温度 ℃、相对湿度 %RH、光照 lux；仅 `valid=1 && source=HARDWARE` 的有效值 |
| E53-IS1 | `pir-01` | `pir_motion`（bool） | PIR 人体/热源活动检测；**不代表猫识别、猫在场或猫行为识别** |
| E53-SF1 | `smoke-01` | `smoke_mv`（MQ-2 原始 ADC 毫伏整数） | 仅未经标定的原始 ADC 读数（mV），**不代表 ppm 或准确烟雾浓度；不发送 `smoke_alarm`**；普通室内实测约 58–76 mV（不同阶段/环境有差异） |

- 三种 N5/N6 节点的 `food_g`、`water_g` 始终显式发送 `null`；N4 软件模拟称重（`SIMULATED`）不会作为真实重量上报，不参与真实硬件告警。
- N5/N6 遥测不发送 `ppm`、`beep`、`seq`、`uptime_ms` 等字段；SF1 不发送 `smoke_alarm`；未连接/采集失败的传感器字段省略，后端保持可空。
- **后端字段隔离（N6-B）**：`env-*` 只接受 `temp_c/humidity/illuminance`，`pir-*` 只接受 `pir_motion`，`smoke-*` 只接受 `smoke_mv/smoke_alarm`（保留显式旧协议兼容）；越权字段忽略，`food_g/water_g` 不会写入这三类节点；无前缀旧节点（如 `bowls-01`）保持兼容。
- **后端时间戳/异常处理（N6-B）**：缺失/null/0/空串 `ts_ms` 使用服务器接收时间；非法类型、负数、布尔值拒绝；合法正数使用原值。相同 `(node_id, ts_ms)` 重复遥测幂等；旧时间戳不覆盖最新数据/不回退节点最近在线时间。
- **时间戳同步**：N5 固件只在 SNTP 同步成功后发送 `ts_ms`；同步前省略该字段（不把启动时钟伪装为 Unix 时间），后端按接收时间回退。断线缓存帧在恢复发布时使用发布时刻的 `ts_ms`，并非原始采样时间（已知限制）。
- **LWT/status**：节点以 QoS1 + retain 发布 `status`，并设置同主题 QoS1 + retain 的 LWT `{"node_id":"...","online":false}`；若同步后建立连接则 LWT 携带连接时刻的 `ts_ms`（非断开时刻）；后端收到离线状态或超时未上报会生成“传感器离线”告警，节点恢复上报后自动更新为在线。
- **在线状态与数据新鲜度**：`status online=true` 或有效遥测更新节点 `online=true`/`last_seen_ts_ms`；离线状态/超时/单节点连接中断后标记 `offline` 并生成“传感器离线”告警（同一次离线不重复）。前端必须区分 `ONLINE/OFFLINE/UNKNOWN` 与旧数据 `STALE`，保留的历史数据不得表述为实时数据。
- **SF1 当前实测**：N3/N4 阶段约 72–76 mV，N5 阶段约 66–72 mV，N6-D 阶段约 58–63 mV；均为普通室内空气原始 ADC 读数，未进行烟雾/加热/PPM 标定。

## sensor status

```json
{
  "node_id": "bowls-01",
  "ts_ms": 1797840000000,
  "online": true
}
```

## sampling command

```json
{
  "ts_ms": 1797840000000,
  "mode": "focus",
  "duration_s": 15
}
```

- 传感器节点收到 `focus` 后提高采样频率，超过 `duration_s` 自动恢复 `normal`；收到 `normal` 可提前恢复，`duration_s` 上限由节点配置

## weight command（称重模拟）

```json
{
  "ts_ms": 1797840000000,
  "delta_food_g": 15.0
}
```

- 仅称重模拟器 `sensor_sim.py` 使用；收到后把 `delta_food_g` 累加到下一次遥测的 `food_g`（`delta_water_g` 可选），不会修改真实 BearPi 三节点的 `null` 重量字段
- 后台在 `pet_feeder` 的 `feed` 指令收到设备 `ack status=success` 后发布到 `pet/sensor/{PURRWATCH_SENSOR_NODE_ID}/cmd/weight`；`params.portions` 为份数，1 份 = 15 g（如 `portions=1` 对应 `delta_food_g=15.0`）
- 指令失败、超时或重复 `ack` 不会重复发布增量指令

## AI zone

```json
{
  "camera_id": "cam_bowls",
  "ts_ms": 1797840000000,
  "zone": "food",
  "state": "enter",
  "track_id": 12,
  "cat_id": null,
  "identity": "uncertain",
  "confidence": 0.86
}
```

- `zone`: `food`、`water`、`forbidden`
- `state`: `enter`、`leave`
- 身份字段为可选：AI 仅识别猫时发送 `cat_id=null`/`identity=uncertain`，后端按未知猫记录；AI 具备个体识别能力时可发送 `identity=confirmed` 与 `cat_id`（推荐 cats.id 字符串，兼容猫名/旧别名 `cat_a` 等）或 `cat_name`，后端在 `PURRWATCH_AI_IDENTITY_MODE=auto`（默认）下校验属于当前用户猫档案后规范化保存，无法匹配或跨用户时回退 `cat_id=null`、`identity=uncertain`；`cat_only` 模式强制忽略身份
- 后台根据 `enter`/`leave` 记录活动时长，用于水盆倾倒融合判断与无活动/活动量下降关注提醒
- 同一摄像头同一区域同时有多只猫（多个 `track_id` 重叠）时，后台等全部离开后生成一条共享整体事件；重复的同一 `enter` 消息会被忽略
- 相同时间戳的重复遥测消息按幂等处理，不会重复入库或让节点最近在线时间倒退

## AI tracking

实时画面中每个猫检测框与跟踪 ID，建议 2～5 FPS 上报；没有猫时 `detections` 为空数组。是否返回猫身份由 AI 能力决定：只有猫检测时 `cat_id`/`cat_name` 为 `null`、`identity=uncertain`；支持个体识别时可按下方说明上报。

```json
{
  "camera_id": "cam_bowls",
  "ts_ms": 1797840000000,
  "frame_width": 1920,
  "frame_height": 1080,
  "detections": [
    {
      "track_id": 12,
      "bbox": [0.12, 0.30, 0.20, 0.45],
      "cat_id": null,
      "cat_name": null,
      "identity": "uncertain",
      "confidence": 0.86
    }
  ]
}
```

- `bbox`：归一化 `[x, y, w, h]`，左上角为原点，范围 0～1；
- `track_id`：临时跟踪目标 ID，同一只猫连续出现时保持不变；前端在无身份时显示“猫”或“猫 #12”，确认身份时显示猫名（可用“猫名 #track_id”区分多目标）；
- `cat_id`、`cat_name`：可选身份字段。`identity=confirmed` 时后端在 `auto` 模式（默认）下按当前用户猫档案匹配并规范化返回；仅识别猫时留空/`null`，后端输出 `cat_id=null`、`cat_name=null`；
- `identity`：`confirmed`（AI 确认并匹配猫档案成功）或 `uncertain`（未提供、无法匹配、跨用户或 `cat_only` 模式）；
- 后台每路摄像头只保留最新跟踪结果，并通过 WebSocket `tracking` 推送；超过 3 秒未更新时查询接口返回空检测框和 `stale=true`。

## AI event

> 以下为 `pet/ai/{camera}/event` 通用字段示例。行为 A 下 AI 只发送后端融合未覆盖的纯视觉异常（如 `prolonged_stay`、`cat_conflict`、`abnormal_activity`）；`suspected_eating`、`suspected_drinking`、`anomaly_bowl_tipped`、`zone_intrusion` 由后端根据 `zone` + 重量遥测生成，AI 不再重复发送。

```json
{
  "event_id": "evt-20261222-0001",
  "camera_id": "cam_bowls",
  "ts_ms": 1797840000000,
  "event_type": "suspected_eating",
  "category": "eating",
  "cat_id": null,
  "identity": "uncertain",
  "confidence": 0.82,
  "start_ts_ms": 1797839900000,
  "end_ts_ms": 1797840020000,
  "weight_change_g": -18.0,
  "meta": {
    "zone": "food",
    "duration_s": 120
  }
}
```

- `category`: `eating`、`drinking`、`anomaly`
- 事件类型示例：`suspected_eating`、`suspected_drinking`、`cat_conflict`、`zone_intrusion`、`prolonged_stay`、`abnormal_activity`
- 身份字段可选：AI 仅识别猫时事件 `identity=uncertain`、`cat_id=null`（或 `"unknown"`）；AI 支持个体识别时发送 `identity=confirmed` 与可匹配当前用户猫档案的 `cat_id`/`cat_name`，后端在 `auto` 模式下保留并规范化 `cat_id`，否则回退未知；`cat_only` 模式强制未知
- 多猫共用容器时后端只生成一条整体事件并附带 `meta.shared=true`、`meta.track_ids`，该整体事件统一未知猫/身份不确定
- 是否把事件归因到某只猫取决于 AI 视觉进度和 `PURRWATCH_AI_IDENTITY_MODE` 配置；后端已兼容两种输出
- **P1 接入事件归属（行为 A，已确认）**：AI 只通过 `tracking`/`zone` 上报 `food`/`water`/`forbidden` 访问；后端 `ingest_ai_zone` 结合重量遥测生成 `suspected_eating`、`suspected_drinking`、`anomaly_bowl_tipped`、`zone_intrusion` 及对应告警和多猫共享整体事件。AI 不再重复发送这些 `event`；AI `event` 仅用于后端融合路径未覆盖的纯视觉异常（如 `prolonged_stay`、`cat_conflict`、`abnormal_activity`）。没有重量读数时后端不生成进食/饮水/倾倒事件；AI 配置 `feeding.enabled` 与 `anomalies.zone_intrusion.enabled` 默认 false，显式开启仅用于无后台的纯视觉离线实验，与后台联调会重复。
- 异常事件统一作为“疑似/需关注”，不作为疾病诊断

## AI ROI config

后台保存 `PUT /api/settings/roi` 成功后发布最新 ROI；MQTT 发布失败不影响保存结果。

```json
{
  "camera_id": "cam_bowls",
  "ts_ms": 1797840000000,
  "updated_ts_ms": 1797840000000,
  "zones": {
    "food": [0.1, 0.45, 0.35, 0.4],
    "water": [0.55, 0.45, 0.35, 0.4],
    "forbidden": [[0.05, 0.05, 0.2, 0.2], [0.72, 0.1, 0.2, 0.25]]
  }
}
```

- AI 服务可订阅 `pet/ai/+/config/roi` 或单个摄像头主题，收到后刷新对应摄像头 ROI
- AI 服务启动、断线重连或未收到推送时，可调用 `GET /api/settings/roi` 主动拉取配置
- `zones` 结构与 `GET /api/settings/roi` 返回的 `zones` 一致：`food`/`water` 为单个归一化矩形 `[x, y, w, h]`；`forbidden` 为多个归一化矩形数组 `[[x, y, w, h], ...]`，AI 命中任意禁区矩形即判定进入禁区
- P1 双运行时 AI 接入沿用以上主题与字段：后台保存 ROI 及 MQTT 重连时以 QoS1 + retain 发布最新 ROI 快照；AI 在线实例只接受匹配 `camera_id` 且 `updated_ts_ms` 递增的配置，未收到有效 ROI 时只上报 tracking 与无区域依赖的异常规则。P1 采用行为 A（后端融合为唯一事件源），事件归属与去重规则见 `docs/P1_INTEGRATION.md`。

## 智能设备

状态上报：

```json
{
  "device_id": "ac_living",
  "ts_ms": 1797840000000,
  "online": true,
  "state": {
    "power": "off",
    "target_temp_c": 26
  }
}
```

控制指令：

```json
{
  "command_id": "cmd-0001",
  "ts_ms": 1797840000000,
  "command": "turn_on",
  "params": {
    "target_temp_c": 26
  }
}
```

执行回执：

```json
{
  "command_id": "cmd-0001",
  "ts_ms": 1797840000000,
  "status": "success",
  "message": "ok"
}
```

- 手动控制不要求自动控制授权；自动控制规则必须先获得逐设备授权
- `ac` 的 `turn_on` 指令可同时携带 `target_temp_c`（16–30°C），虚拟设备会同时更新电源与目标温度；`set_temperature` 仅更新目标温度。风扇仅支持开关指令，不包含档位字段
- 后台在 MQTT 启用时下发控制指令并将指令记录置为 `pending`，收到 `ack` 后更新为 `success` 或 `failed`；失败时生成告警
- 指令超过设置项 `command_ack_timeout_s`（默认 30 秒）未收到 `ack` 时，后台置为 `failed` 并生成控制失败告警；迟到 `ack` 不覆盖超时结果
- 控制器实现可选 ESP32-C3+红外模块或智能插座，也可先用虚拟 MQTT 设备模拟
