# REST / WebSocket 接口契约

基础地址：`http://<host>:8000`。接口由 FastAPI 自动生成 OpenAPI 文档：`/docs`、`/openapi.json`。

## 健康检查

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务健康检查 |

## 摄像头

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/cameras` | 摄像头列表，包含 `rtsp_url` 与 `hls_url` |

## 猫档案与个体识别

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/cats` | 猫档案列表 |
| POST | `/api/cats` | 新增猫档案 |
| GET | `/api/cats/{cat_id}` | 单个猫档案 |

新增请求示例：

```json
{
  "name": "猫A",
  "breed": "中华田园猫",
  "age": 2,
  "weight_kg": 4.2,
  "reference_images": []
}
```

## 事件与告警

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/events` | 事件列表，可按 `camera_id`、`category`、`event_type`、`limit` 过滤 |
| GET | `/api/events/{event_id}` | 事件详情 |
| GET | `/api/events/{event_id}/clip` | 事件片段地址（演示阶段返回占位/404） |
| GET | `/api/alerts` | 告警列表 |
| POST | `/api/alerts/{alert_id}/read` | 标记告警已读 |

事件响应字段：`id`、`camera_id`、`type`、`category`、`cat_id`、`identity`、`confidence`、`start_ts_ms`、`end_ts_ms`、`weight_change_g`、`clip_path`、`meta`。

## 遥测与历史曲线

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/telemetry/latest` | 最新一条传感器数据 |
| GET | `/api/telemetry/series?hours=24` | 历史曲线数据 |

遥测字段：`node_id`、`ts_ms`、`food_g`、`water_g`、`temp_c`、`humidity`、`sampling_mode`。

## 录像与回放

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/recordings?camera_id=&date=YYYY-MM-DD` | 指定摄像头和日期的录像分段列表 |

录像分段字段：`id`、`camera_id`、`file_path`、`start_ts_ms`、`end_ts_ms`、`size_mb`、`status`。

## 智能设备与授权

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/devices` | 设备列表及授权状态 |
| PATCH | `/api/devices/{device_id}/authorization` | 设置自动控制授权，body: `{"authorized": true}` |
| POST | `/api/devices/{device_id}/commands` | 下发手动控制指令，body: `{"command": "turn_on", "params": {}}` |
| GET | `/api/devices/{device_id}/commands` | 查询设备控制指令记录 |
| GET | `/api/auto-rules` | 自动控制规则列表（预留） |

## WebSocket

- 路径：`/ws/events`
- 用途：向前端推送新事件、异常提醒和设备状态变化

## 统一约定

- 所有时间使用 epoch 毫秒 `ts_ms`
- 资源不存在返回 `404`，请求参数错误返回 `422`
- 前端开发服务器通过 Vite 代理访问 `/api` 与 `/ws`
