# MQTT 主题与消息契约

所有时间字段统一使用 Unix epoch 毫秒（`ts_ms`），由主机、ESP32 与手机保持时间同步。JSON 编码使用 UTF-8。

多用户数据归属约定：MQTT 主题不携带用户账号；`camera_id`、`device_id`、`node_id` 必须全局唯一，后台通过数据库记录映射所属用户；未知 ID 的消息会被忽略。

## 主题总览

| 主题 | 方向 | 说明 |
|---|---|---|
| `pet/sensor/{node}/telemetry` | ESP32/节点 → 后台 | 重量、温湿度、烟感电压/报警与采样模式遥测 |
| `pet/sensor/{node}/status` | ESP32 → 后台 | 在线/离线心跳，LWT 检测异常离线 |
| `pet/sensor/{node}/cmd/sampling` | 后台 → ESP32 | 采样模式指令 |
| `pet/ai/{camera}/zone` | AI → 后台 | 猫进入/离开区域事件 |
| `pet/ai/{camera}/event` | AI → 后台 | 疑似进食、疑似饮水、异常事件 |
| `pet/ai/{camera}/tracking` | AI → 后台 | 实时猫检测框与跟踪 ID，用于前端画面框选跟随；第一版只识别“猫”，不识别个体身份 |
| `pet/ai/{camera}/config/roi` | 后台 → AI | ROI 配置变更通知，AI 收到后刷新区域配置 |
| `pet/device/{device_id}/state` | 设备 → 后台 | 智能设备状态上报 |
| `pet/device/{device_id}/command` | 后台 → 设备 | 手动/自动控制指令 |
| `pet/device/{device_id}/ack` | 设备 → 后台 | 指令执行回执 |

## sensor telemetry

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
- `food_g`、`water_g`：未接入对应称重传感器的节点（如仅带温湿度的 `env-01`）上报 `null`，后台按可空字段处理
- `illuminance`（光照强度）、`pir_motion`（人体/热源活动）为可选字段，可空；由 IA1/IS1 等扩展板提供时后台可用于自动规则指标
- `smoke_mv`（烟感 MQ-2 ADC 电压 mV）、`smoke_alarm`（设备侧报警布尔值）为可选字段，可空；烟感节点可使用独立 `node_id`（如 `smoke-01`），只上报 `node_id`/`ts_ms`/`sampling_mode` 与烟感字段
- 烟感示例：

```json
{
  "node_id": "smoke-01",
  "ts_ms": 1797840000000,
  "smoke_mv": 1800.0,
  "smoke_alarm": true,
  "sampling_mode": "normal"
}
```

- 烟感触发条件：`smoke_alarm=true` 或 `smoke_mv >= smoke_mv_threshold`（默认 1500 mV）；后台生成 critical“烟雾异常”告警和 `anomaly_smoke` 事件（关联用户第一路摄像头，供回放时间轴自动标记），同节点 60 秒内去重
- 超出当前称重能力范围的可选测量字段（如光照、红外等）需先同步契约后再扩展，后台应忽略未知字段

### N5 单板节点补充约定（IA1 / IS1 / SF1）

| 板型 | Node ID | 只上报的传感器字段 | 说明 |
|---|---|---|---|
| IA1 | `env-01` | `temp_c`、`humidity`、`illuminance` | E53-IA1 SHT30/BH1750；仅 `valid=1 && source=HARDWARE` 的有效值 |
| IS1 | `pir-01` | `pir_motion`（bool） | E53-IS1 PIR；仅表示人体/热源活动，**不代表猫识别或猫在场** |
| SF1 | `smoke-01` | `smoke_mv`（原始 MQ-2 ADC 毫伏整数） | 仅原始 ADC mV，**不换算 PPM/浓度，不发送 `smoke_alarm`**；普通室内基线约 66–72 mV |

- 三种 N5 节点的 `food_g`、`water_g` 始终显式发送 `null`；N4 软件模拟重量（`SIMULATED`）不会作为真实重量上报。
- N5 遥测不发送 `smoke_alarm`、`ppm`、`beep`、`seq`、`uptime_ms` 等字段；未连接/采集失败的传感器字段省略，后端保持可空。
- **时间戳**：N5 固件只在 SNTP 同步成功后发送 `ts_ms`；同步前省略该字段（不把启动时钟伪装成 Unix 时间），后端按接收时间回退。断线缓存帧在恢复发布时使用发布时刻的 `ts_ms`，并非原始采样时间（已知限制）。
- **LWT/status**：节点以 QoS1 + retain 发布 `status`，并设置同主题 QoS1 + retain 的 LWT `{"node_id":"...","online":false}`；若同步后建立连接则 LWT 携带连接时刻的 `ts_ms`（非断开时刻）；后端收到离线状态或超时未上报会生成“传感器离线”告警，节点恢复上报后自动更新为在线。
- 后端既有 `smoke_mv >= 1500 mV` 告警阈值是未标定 ADC 电压的启发式策略，不代表已标定烟雾浓度；SF1 当前实测 66–72 mV 不会触发烟雾告警。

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
- 第一版只识别“猫”这一类别，不区分个体；AI 上报 `cat_id`/`identity` 时后端也会忽略并统一记录为 `cat_id=null`、`identity=uncertain`；`cat_id`/`identity` 字段保留给后续个体识别扩展
- 后台根据 `enter`/`leave` 记录活动时长，用于水盆倾倒融合判断与无活动/活动量下降关注提醒
- 同一摄像头同一区域同时有多只猫（多个 `track_id` 重叠）时，后台等全部离开后生成一条共享整体事件；重复的同一 `enter` 消息会被忽略
- 相同时间戳的重复遥测消息按幂等处理，不会重复入库或让节点最近在线时间倒退

## AI tracking

实时画面中每个猫检测框与跟踪 ID，建议 2～5 FPS 上报；没有猫时 `detections` 为空数组。第一版只识别到“猫”，不返回具体猫身份。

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
- `track_id`：临时跟踪目标 ID，同一只猫连续出现时保持不变；前端用“猫”或“猫 #12”显示，不显示猫名；
- `cat_id`、`cat_name`：第一版固定为 `null`，字段保留给后续个体识别扩展；即使 AI 上报具体值，后台也会清空；
- `identity`：第一版固定为 `uncertain`；`confirmed` 留给后续个体识别扩展；
- 后台每路摄像头只保留最新跟踪结果，并通过 WebSocket `tracking` 推送；超过 3 秒未更新时查询接口返回空检测框和 `stale=true`。

## AI event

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
- 第一版所有事件统一 `identity: uncertain`、`cat_id: null`（或 `"unknown"`）；多猫共用容器时后端只生成一条整体事件并附带 `meta.shared=true`、`meta.track_ids`
- 个体识别（把事件归因到某只猫）为后续扩展，第一版验收不要求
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
    "forbidden": []
  }
}
```

- AI 服务可订阅 `pet/ai/+/config/roi` 或单个摄像头主题，收到后刷新对应摄像头 ROI
- AI 服务启动、断线重连或未收到推送时，可调用 `GET /api/settings/roi` 主动拉取配置
- `zones` 结构与 `GET /api/settings/roi` 返回的 `zones` 一致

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
- 后台在 MQTT 启用时下发控制指令并将指令记录置为 `pending`，收到 `ack` 后更新为 `success` 或 `failed`；失败时生成告警
- 指令超过设置项 `command_ack_timeout_s`（默认 30 秒）未收到 `ack` 时，后台置为 `failed` 并生成控制失败告警；迟到 `ack` 不覆盖超时结果
- 控制器实现可选 ESP32-C3+红外模块或智能插座，也可先用虚拟 MQTT 设备模拟
