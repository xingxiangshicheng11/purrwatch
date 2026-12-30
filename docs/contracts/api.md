# REST / WebSocket 接口契约

基础地址：`http://<host>:8000`。接口由 FastAPI 自动生成 OpenAPI 文档：`/docs`、`/openapi.json`。

## 认证与数据隔离

除 `/health`、`/api/auth/register`、`/api/auth/login`、`/docs` 外，所有接口均需登录。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/auth/register` | 用户自助注册，body: `{"username": "alice", "password": "pass123456"}`；用户名重复返回 409，返回 token 与用户信息 |
| POST | `/api/auth/login` | 用户名密码登录，body 同上；失败返回 401 |
| POST | `/api/auth/password` | 修改当前用户密码，body: `{"current_password": "旧密码", "new_password": "新密码"}`；旧密码错误返回 400，新密码长度 6～128 位不符合返回 422；修改成功后该用户此前签发的 Token 立即失效，需重新登录，登录后使用新密码 |
| GET | `/api/auth/me` | 获取当前登录用户信息（包含 `display_name`、`avatar_data_url`） |
| PATCH | `/api/auth/me` | 修改当前用户显示昵称 `display_name`（2～16 个字符）或头像 `avatar_data_url`（`data:image/jpeg\|png\|webp;base64,...`，上限 300KB）；登录账号 `username` 不变 |

- 登录响应：`{"access_token": "...", "token_type": "bearer", "user": {"id": 1, "username": "alice", "display_name": null, "avatar_data_url": null, "role": "user", "created_ts_ms": ...}}`
- 请求认证：默认使用请求头 `Authorization: Bearer <token>`；WebSocket `/ws/events`、录像/片段文件 URL 以及参考图读取 URL 支持 `?token=<token>` 查询参数（方便浏览器 `<img>`/`<video>`/WebSocket 连接）。
- 默认演示账号：首次启动自动创建 `demo` / `demo123456`，原有演示数据（猫、摄像头、设备、事件、告警、录像、规则、设置）归属该账号。
- 数据隔离：猫档案、摄像头、设备、传感器节点、事件、活动记录、告警、设置、ROI、录像/片段、自动规则、指令记录全部按当前用户隔离；普通用户不能查看或修改其他用户数据（越权访问返回 404）。
- 用户角色字段 `role` 预留给后续管理员扩展；当前所有用户权限一致。
- 现有 MQTT 主题不增加用户字段：`camera_id`、`device_id`、`node_id` 全局唯一，后台通过 ID 查所属用户；未知 ID 的消息会被忽略。
- AI 身份模式：`PURRWATCH_AI_IDENTITY_MODE` 默认 `auto`（AI 提供确认身份且匹配当前用户猫档案时保留，否则未知猫）；设置为 `cat_only` 时强制未知/身份不确定。是否支持个体识别取决于 AI 视觉进度，后端不再写死为只识别猫。

## AI 身份识别兼容模式（重要）

后端不再写死“只识别猫”，由环境变量 `PURRWATCH_AI_IDENTITY_MODE` 和 AI 实际上报内容决定：

- `auto`（默认）：
  - AI 只上报检测框/`track_id`，或 `cat_id=null`、`identity=uncertain`：按未知猫记录，`cat_id=null`、`cat_name=null`、`identity=uncertain`；
  - AI 上报 `identity=confirmed` 且 `cat_id` 或 `cat_name` 能匹配当前用户的猫档案（兼容 `cats.id` 字符串、猫名、旧别名 `cat_a` 等）：后端校验归属并规范化保存 `cat_id`（猫档案 ID 字符串），保留 `identity=confirmed`；跟踪接口同时返回猫档案 `cat_name`；
  - AI 上报的身份无法匹配、未提供或属于其他用户：安全回退为 `cat_id=null`、`cat_name=null`、`identity=uncertain`，不会跨用户归因。
- `cat_only`：无论 AI 上报什么，后端强制 `cat_id=null`、`cat_name=null`、`identity=uncertain`（保守验收模式）。

补充约定：

- 当前 AI 视觉阶段仍可能只输出猫检测；是否启用个体身份取决于 AI 视觉进度，后端已兼容两种输出，不需要再改代码。
- 多猫共用区域仍生成一条整体事件并标记 `meta.shared=true`、`meta.track_ids`，该整体事件统一 `cat_id=null`、`identity=uncertain`；烟感等无视觉身份来源的事件也保持未知猫。
- 猫档案基础 CRUD 与参考图上传接口保留；第一版不做个体识别，未实现特征注册接口。
- 事件/活动中的 `cat_id`、`identity` 为可选归属字段：确认身份时可按猫查询/统计趋势；未知猫时归入 `unknown/uncertain`。

## 健康检查

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务健康检查 |

## 摄像头

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/cameras` | 当前用户的摄像头列表，包含 `rtsp_url`、`hls_url`、在线状态和 `last_seen_ts_ms` |
| POST | `/api/cameras` | 新增摄像头配置：`id`（可选，自动生成）、`name`、`location`、`rtsp_url`、`hls_url`；新摄像头初始为 `offline`，重复 ID 返回 409；支持同一账号配置多路摄像头 |
| GET | `/api/cameras/{camera_id}` | 摄像头详情（仅本人） |
| PUT / PATCH | `/api/cameras/{camera_id}` | 修改摄像头名称、位置、RTSP/HLS 地址 |
| POST | `/api/cameras/{camera_id}/heartbeat` | 集成脚本（如 `scripts/camera_heartbeat.py`）/MediaMTX 上报心跳，body: `{"online": true, "ts_ms": ...}`；更新状态并推送 `camera_state`，超过 `offline_threshold_s` 未上报自动标记离线并告警 |
| GET | `/api/cameras/{camera_id}/tracking` | 获取该摄像头最新实时跟踪结果（检测框、`track_id`）；第一版 AI 配置 `identity.enabled=false`，默认返回 `cat_id=null`/`identity=uncertain`，不做多猫个体身份识别；后端保留 `PURRWATCH_AI_IDENTITY_MODE=auto|cat_only` 兼容旧模拟器，但当前前端不展示按猫归因；无数据或超过 3 秒未更新时 `stale=true`、`detections=[]` |

传感器节点简单配置接口（仅本人数据）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/sensor-nodes` | 当前用户的传感器节点列表 |
| POST | `/api/sensor-nodes` | 新增节点：`node_id`（全局唯一，重复 409；前端约定必须以 `env-` / `pir-` / `smoke-` 开头，如 `env-02`，以便按板型字段隔离与展示）、`name`、`location` |
| GET | `/api/sensor-nodes/{node_id}` | 节点详情 |
| PATCH | `/api/sensor-nodes/{node_id}` | 修改节点名称、位置 |

跟踪响应示例：

```json
{
  "camera_id": "cam_bowls",
  "ts_ms": 1797840000000,
  "frame_width": 1920,
  "frame_height": 1080,
  "stale": false,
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

- 前端以 `track_id` 区分多个临时跟踪目标；`identity=confirmed` 且 `cat_name` 非空时显示猫名，否则显示“猫”或“猫 #track_id”；多目标时可用“猫名 #track_id”辅助区分。
- `auto` 模式下后端校验 AI 上报的 `cat_id`/`cat_name` 是否属于当前用户猫档案，匹配则规范化返回，否则回退未知/身份不确定；`cat_only` 模式忽略身份字段。示例中 `cat_id=null`、`identity=uncertain` 表示 AI 当前未提供身份。

## 猫档案（基础信息）与后续个体识别扩展

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/cats` | 猫档案列表（基础信息记录，不参与第一版识别） |
| POST | `/api/cats` | 新增猫档案 |
| GET | `/api/cats/{cat_id}` | 单个猫档案 |
| PUT / PATCH | `/api/cats/{cat_id}` | 编辑猫档案（名称、品种、年龄、体重、性别 `gender`、一句话 `tag` 等） |
| DELETE | `/api/cats/{cat_id}` | 删除猫档案及其关联参考图记录 |
| POST | `/api/cats/{cat_id}/reference-images` | 上传参考图片（`multipart/form-data`，字段 `files`，可多张）；仅支持 jpg/jpeg/png/webp/gif，其他扩展名返回 422；保留给后续个体识别扩展，第一版不参与识别 |
| GET | `/api/cats/{cat_id}/reference-images/{filename}` | 读取已上传的参考图片文件流；需登录且猫档案属于当前用户，支持 `?token=<token>`；仅允许读取已登记在 `reference_images` 中且位于该猫目录下的图片文件（jpg/jpeg/png/webp/gif），文件不存在、越权或路径非法返回 404 |
| DELETE | `/api/cats/{cat_id}/reference-images/{filename}` | 删除单张参考图片（同时移除磁盘文件和 `reference_images` 记录并返回更新后的猫档案）；安全校验与 GET 相同，未登记或不存在返回 404 |

新增/编辑请求示例：

```json
{
  "name": "猫A",
  "breed": "中华田园猫",
  "age": 2,
  "weight_kg": 4.2,
  "gender": "母",
  "tag": "慢热 · 爱蹭腿",
  "reference_images": []
}
```

档案待办勾选状态通过 `/api/care` 持久化：`GET /api/care` 返回 `{item_key: bool}`；`PUT /api/care/{item_key}` body `{"done": true}` 更新并返回最新映射。

事件身份约定：`auto` 模式下 AI 上报 `identity=confirmed` 且 `cat_id`/`cat_name` 匹配当前用户猫档案时，事件保存解析后的 `cat_id` 和 `identity=confirmed`；未提供、无法匹配或属于其他用户时回退 `cat_id=null`、`identity=uncertain`；`cat_only` 模式强制未知。多猫共用容器仍记录整体事件并标记 `meta.shared=true` 与 `meta.track_ids`，该整体事件统一未知猫/身份不确定。参考图特征比对与个体识别能力仍取决于 AI 视觉进展。

## 事件与告警

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/events` | 事件列表，可按 `camera_id`、`category`、`event_type`、`cat_id`、`from_ts_ms`、`to_ts_ms` 过滤，支持 `limit`、`offset` 分页；`cat_id` 过滤兼容猫档案 ID/旧别名/猫名，身份未知的事件统一按 `cat_id=null` 记录 |
| GET | `/api/events/{event_id}` | 事件详情 |
| GET | `/api/events/{event_id}/clip` | 事件片段信息，返回 `available` 与可播放地址 `clip_url`；没有 `clip_path` 返回 404 |
| GET | `/api/events/{event_id}/clip/file` | 获取事件片段 MP4 文件；片段不存在或路径非法返回 404 |
| GET | `/api/events/{event_id}/snapshot` | 获取事件抓拍 JPG 文件（`storage/snapshots/{camera_id}/{event_id}.jpg`）；AI 管线在事件产生时保存，文件不存在返回 404 |
| GET | `/api/alerts` | 告警列表，支持可选 `date=YYYY-MM-DD` 按北京时间当天筛选 `created_ts_ms`；不传返回全部，非法日期返回 422 |
| POST | `/api/alerts/{alert_id}/read` | 标记告警已读 |

事件响应字段：`id`、`camera_id`、`event_type`、`category`、`cat_id`、`identity`、`confidence`、`start_ts_ms`、`end_ts_ms`、`weight_change_g`、`clip_path`、`clip_available`、`snapshot_available`、`meta`。`clip_available` 表示片段文件已实际生成，`snapshot_available` 表示抓拍文件已存在；前端据此决定是否展示播放片段与真实缩略图。

`GET /api/events` 时间范围按“事件时间段与查询范围有交集”过滤：`end_ts_ms >= from_ts_ms` 且 `start_ts_ms <= to_ts_ms`；`from_ts_ms > to_ts_ms` 返回 `422`；结果按 `start_ts_ms` 倒序、`id` 倒序排列。

`cat_id` 与 `activity` 查询约定：`auto` 模式下已确认身份的事件/活动保存规范化的猫档案 ID（`cats.id` 字符串）和 `identity=confirmed`，可按猫过滤/统计；未知或 `cat_only` 模式下统一 `cat_id=null`、`identity=uncertain`。查询兼容猫档案 ID、猫名称和旧别名（`cat_a`、`cat_b`、`cat_c`…）；跨用户猫 ID 不会被采用。

事件片段响应字段：`event_id`、`clip_path`、`available`、`clip_url`、`message`；片段文件存在时 `available=true` 且 `clip_url=/api/events/{event_id}/clip/file`，否则 `available=false`、`clip_url=null`。片段文件只允许从 `storage/clips/` 下读取，缺失或路径越界返回 `404`。

## 活动记录与历史统计

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/activity/records` | 活动记录列表，可按 `camera_id`、`cat_id`、`zone`、`from_ts_ms`、`to_ts_ms` 过滤，支持 `limit`、`offset` 分页；未知猫身份记录归入 `unknown` |
| GET | `/api/activity/pir-records` | 夜间 PIR 热源活动区间记录，可按 `node_id`、`from_ts_ms`、`to_ts_ms` 过滤，支持 `limit`（默认 500，最大 2000）；返回 `id`、`node_id`、`start_ts_ms`、`end_ts_ms`、`last_true_ts_ms`、`duration_s`、`alert_id`、`created_ts_ms`、`updated_ts_ms` |
| GET | `/api/activity/summary` | 活动统计/趋势汇总，支持 `from_ts_ms`、`to_ts_ms`、`bucket=day\|hour`、`camera_id`、`cat_id`、`zone`；未知猫身份归入 `counts_by_cat.unknown` |

活动记录响应字段：`id`、`camera_id`、`zone`、`cat_id`、`identity`、`track_id`、`enter_ts_ms`、`leave_ts_ms`、`duration_s`、`created_ts_ms`。

- `GET /api/activity/records` 时间范围按“活动时段与查询范围有交集”过滤，未离开的记录 `leave_ts_ms` 为 `null`；结果按 `enter_ts_ms` 倒序、`id` 倒序排列。
- `GET /api/activity/pir-records` 同样按“活动时段与查询范围有交集”过滤；进行中的区间 `end_ts_ms` 为 `null`。夜间 PIR 活动按连续检测时段合并，连续无活动超过 10 秒后关闭；每个活动区间只发送一次告警，同一节点 60 秒内防抖不重复推送。
- `GET /api/activity/summary` 不传时间范围时默认统计最近 7 天；`bucket` 默认 `day`，按 `enter_ts_ms` 落入的时间桶统计；`bucket` 数组会补齐没有活动的空桶。
- 汇总响应字段：`from_ts_ms`、`to_ts_ms`、`bucket`、`total_count`、`total_duration_s`、`counts_by_zone`、`counts_by_cat`、`buckets`；每个桶包含 `bucket_start_ts_ms`、`bucket_end_ts_ms`、`count`、`total_duration_s`、`counts_by_zone`、`counts_by_cat`。
- 时长 `total_duration_s` 只累加已有 `duration_s` 的记录，未结束记录不计入时长但计入次数；已确认身份的记录按猫档案 ID 归类，未知身份归入 `counts_by_cat.unknown`。
- `from_ts_ms > to_ts_ms` 返回 `422`；一次请求产生的桶数量超过 2000 时返回 `422`，请缩小时间范围或改用 `day` 桶。

## 事件融合与关注提醒约定

- 后台根据 `pet/ai/{camera}/zone` 的进入/离开事件记录活动记录（`activity_records`），保存区域、`track_id` 与停留时长；`auto` 模式下根据 AI 上报的 `identity=confirmed` 与猫档案匹配结果决定是否填充 `cat_id`/`identity=confirmed`，否则 `cat_id=null`、`identity=uncertain`；`cat_only` 模式强制未知。
- 多猫共用区域：同一摄像头同一区域同时有 ≥2 只猫活动时，等所有相关猫都离开后只生成一条整体事件；事件标记 `cat_id=null`、`identity=uncertain`、`meta.shared=true`、`meta.track_ids=[...]`、`meta.duration_s`，重量变化只记录一次整体变化，不分别分摊给每只猫；参与的活动记录同样强制 `cat_id=null`、`identity=uncertain`。单猫区域事件在 `auto` 模式下可按确认身份归因，否则未知。水盆区域共享且下降 ≥100g 时生成一条共享的疑似水盆倾倒异常事件。
- 消息幂等与乱序：同一传感器节点相同 `node_id + ts_ms` 的重复遥测只保存一次；重复的 AI 区域 `enter` 被忽略；相同 `event_id` 只入库一次；旧时间戳遥测不会把节点最近在线时间回退。
- 疑似水盆倾倒：水盆区域离开事件期间水盆重量下降 ≥ 100g 时，生成 `event_type=anomaly_bowl_tipped`、`category=anomaly` 事件，并生成 `critical` 告警“疑似水盆倾倒”；该次不再生成疑似饮水事件。
- 长时间未检测到活动：最近一次活动（活动记录或事件）距今 ≥ 6 小时时，生成 `warning` 告警“长时间未检测到活动”；同一次无活动期间不重复告警，有新活动后重新计时。
- 活动量明显下降：最近 24 小时活动次数 ≤ 前 7 天日均活动次数 × 50% 时，生成 `warning` 告警“活动量明显下降”；近 7 天日均活动次数为 0 时不提醒，24 小时内不重复告警。
- 上述关注提醒仅作为日常关注提示，不作为疾病诊断结论。

## 遥测与历史曲线

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/telemetry/latest?node_id=<node_id>` | 当前用户指定节点的最新一条遥测；未找到返回 `404`；不传 `node_id` 时返回当前用户全局最新一条（前端三节点页面必须传 `node_id`） |
| GET | `/api/telemetry/series?node_id=<node_id>&hours=24` | 当前用户指定节点在最近 `hours` 小时内的历史遥测，按 `ts_ms` 升序返回数组；`hours` 范围 `1..720`，越界返回 `422`；未找到返回空数组 |

遥测字段（`TelemetryOut`）：`id`、`node_id`、`ts_ms`、`food_g`、`water_g`、`temp_c`、`humidity`、`illuminance`（光照，单位 lux，可空）、`pir_motion`（人体/热源活动，可空）、`smoke_mv`（MQ-2 原始 ADC mV，未标定，可空）、`smoke_alarm`（旧设备/后端规则字段，可空）、`sampling_mode`。

### 当前三节点字段映射（N5/N6）

| 节点 | 板型 | 有效字段 | 语义/限制 |
|---|---|---|---|
| `env-01` | E53-IA1 | `temp_c`、`humidity`、`illuminance` | 温度 ℃、相对湿度 %RH、光照 lux；其余传感器字段为 null |
| `pir-01` | E53-IS1 | `pir_motion` | PIR 人体/热源活动检测；**不是猫识别/猫在场/猫行为识别**；null 表示暂无有效数据 |
| `smoke-01` | E53-SF1 | `smoke_mv` | **未经标定的 MQ-2 原始 ADC 读数（mV），不代表 ppm 或准确烟雾浓度**；当前固件不发送 `smoke_alarm`（通常为 null） |

- 三节点 `food_g`、`water_g` 固定为 `null`；软件模拟称重为 `SIMULATED`，不是真实硬件称重，也不参与真实硬件低重量告警。
- 节点列表 `GET /api/sensor-nodes` 返回 `node_id`、`name`、`location`、`online`、`last_seen_ts_ms`、`sampling_mode`、`updated_ts_ms`；前端必须区分节点在线状态（ONLINE/OFFLINE/UNKNOWN）与数据更新时间，离线节点保留最后有效数据时应标注旧数据（STALE），不得表述为实时数据。
- MQTT 身份/字段隔离：Topic 节点段必须与 payload `node_id` 一致；缺失/非法 `node_id` 被拒绝；`env-*`/`pir-*`/`smoke-*` 按板型字段白名单入库，旧无前缀节点保持兼容。
- 前端优先通过 WebSocket `/ws/events` 接收 `type="telemetry"` 遥测和 `type="sensor_state"` 节点在线状态实时更新；WS 断开时自动退回 HTTP 轮询兜底（连接期间低频、断开后 5 秒），并仍支持手动/周期刷新节点列表与 latest。前端正式页面默认只使用真实 API（`REAL`），401/403/404/500/网络错误不得静默回退 Mock。

烟感旧规则兼容约定：旧设备/模拟器上报显式 `smoke_alarm=true`，或 `smoke_mv >= smoke_mv_threshold`（默认 `1500` mV，可按用户设置修改）时，后台生成 `critical` 告警“烟雾异常”，并生成 `event_type=anomaly_smoke`、`category=anomaly` 的事件，关联当前用户第一路摄像头（无摄像头时仅生成告警），`cat_id=null`、`identity=uncertain`、`clip_path=null`，`meta` 包含 `source=smoke_sensor`、`node_id`、`smoke_mv`、`smoke_alarm`、`threshold_mv`；事件可在回放时间轴自动显示“烟雾异常”标记。同一烟感节点 60 秒内重复烟雾读数去重。该 1500 mV 阈值是未标定 ADC 电压的启发式策略，不代表已标定烟雾浓度；SF1 固件只发原始 `smoke_mv`，普通室内读数不触发该告警。

## 录像与回放

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/recordings?camera_id=&date=YYYY-MM-DD&include_deleted=false` | 指定摄像头和日期的录像分段列表；默认隐藏 `status=deleted` 的已清理记录，传 `include_deleted=true` 可查看全部 |
| POST | `/api/recordings` | 注册/更新录像分段索引，供录像脚本在生成分段后写入 `recordings` 表 |
| POST | `/api/recordings/scan` | 扫描当前用户摄像头在 `storage/recordings/` 下的 `segments.csv` 并登记/更新录像分段，返回最新录像列表 |
| GET | `/api/recordings/{recording_id}/file` | 获取录像分段 MP4 文件；记录不存在、已删除或文件缺失返回 404 |

录像分段字段：`id`、`camera_id`、`file_path`、`start_ts_ms`、`end_ts_ms`、`size_mb`、`status`、`available`、`play_url`。

`POST /api/recordings` 请求体示例：

```json
{
  "camera_id": "cam_bowls",
  "file_path": "storage/recordings/cam_bowls/2026-12-24/cam_bowls_120000.mp4",
  "start_ts_ms": 1798080000000,
  "end_ts_ms": 1798080120000,
  "size_mb": 2.5,
  "status": "ready"
}
```

- `camera_id` 必须存在，否则返回 404；`end_ts_ms` 必须大于 `start_ts_ms`，否则返回 422；
- `file_path` 必须位于 `storage/recordings/` 下，越界路径返回 422；
- `size_mb` 可省略，文件存在时由后台按实际文件大小计算；
- 同一 `camera_id` 下相同 `file_path` 或相同 `start_ts_ms`/`end_ts_ms` 视为同一分段，重复上报会更新原记录而不是新增；
- 返回 `RecordingOut`，包含 `available`、`play_url`。

- `available` 表示记录未删除且 `storage/recordings/` 下文件实际存在；`play_url` 在可播放时为 `/api/recordings/{recording_id}/file`，否则为 `null`。
- 录像文件接口只允许读取 `storage/recordings/` 下的合法路径，缺失或路径越界返回 404。
- 后台清理任务按数据库设置 `recording_retention_days` 删除过期普通录像文件，并将对应 `recordings` 记录状态更新为 `deleted`（保留数据库记录）；`storage/clips/` 下的事件片段不随普通录像清理删除。

## 智能设备与授权

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/devices` | 当前用户设备列表，包含在线状态、`state`、授权状态以及 `room`/`brand`/`model`；支持 `?room=客厅` 按房间筛选 |
| POST | `/api/devices` | 新增设备，支持任意 `device_type` 与自定义 `state`；`id` 可省略由后台生成，重复返回 409 |
| GET | `/api/devices/{device_id}` | 查看单个设备详情 |
| PUT / PATCH | `/api/devices/{device_id}` | 修改设备 `name`、`device_type`、`online`、`state` |
| DELETE | `/api/devices/{device_id}` | 删除设备，并级联删除其授权、操作限制、自动规则和指令记录 |
| PATCH | `/api/devices/{device_id}/authorization` | 设置自动控制授权，body: `{"authorized": true}` |
| POST | `/api/devices/{device_id}/commands` | 下发手动控制指令，body: `{"command": "turn_on", "params": {}}`；`ac` 支持 `turn_on`/`set_temperature` 携带 `target_temp_c`（16–30°C，超出拒绝）；MQTT 启用时发布控制指令并先返回 `pending`，收到回执后更新为 `success`/`failed`；MQTT 未启用时保持演示模式立即成功（仅更新本地状态，未真实下发设备） |
| GET | `/api/devices/{device_id}/commands` | 查询设备控制指令记录、执行回执与失败信息；支持可选 `date=YYYY-MM-DD` 按北京时间当天筛选 `issued_ts_ms`，`limit` 默认 50、范围 1～500 |
| GET | `/api/devices/{device_id}/limits` | 查询设备操作限制及今日已执行次数 `used_today`（按北京时间当天统计 `pending` 和 `success` 指令） |
| PATCH | `/api/devices/{device_id}/limits` | 设置现有智能宠物设备操作限制，body 示例：`{"daily_operation_limit": 5, "single_feed_limit": 1}`；返回包含 `used_today`；超限指令拒绝并返回失败原因。`pet_feeder` 的 `single_feed_limit` 单位为份（1 份 = 15 g，前端按克展示并换算），`water_fountain` 单位为 mL |
| GET | `/api/auto-rules` | 自动控制规则列表 |
| POST | `/api/auto-rules` | 新增自动控制规则 |
| PATCH | `/api/auto-rules/{rule_id}` | 修改规则条件或启用/停用规则 |
| DELETE | `/api/auto-rules/{rule_id}` | 删除自动控制规则 |

设备新增示例：

```json
{
  "id": "air_purifier_01",
  "name": "客厅空气净化器",
  "device_type": "air_purifier",
  "room": "客厅",
  "brand": "Demo",
  "model": "AP-01",
  "online": false,
  "state": {
    "power": "off",
    "mode": "auto"
  },
  "authorized": false
}
```

- `id` 可选，需匹配 `[A-Za-z0-9_-]{1,64}`；不填时后台生成 `dev-xxxxxxxxxx`；
- `device_type` 不限制为预置类型，可使用任意非空字符串；通用指令 `turn_on`/`turn_off`/`toggle` 适用于任意设备，`feed`/`dispense_water`/`set_temperature` 等由设备类型和参数解释；`ac` 的 `turn_on` 可同时携带 `target_temp_c` 设置目标温度（16–30°C）；风扇仅支持 `turn_on`/`turn_off`，不包含档位控制；
- `state` 为任意 JSON 对象，可保存该设备自定义状态字段；
- `room`、`brand`、`model` 可选，设备列表支持按 `room` 筛选；
- 删除设备时级联删除 `device_authorizations`、`device_limits`、`auto_rules`、`control_commands` 中关联记录，返回 204。

自动控制执行约定：系统默认不自动控制设备；只有设备已获得自动控制授权且规则启用时才执行规则；取消授权后立即停止自动控制。现有智能出粮器/饮水机等设备的指令执行前必须校验操作限制（每日操作次数、单次出粮量/出水量等），超限拒绝并记录失败原因。动作 `notify`（界面“仅提示，不自动执行”）触发时不向设备下发控制指令，而是生成一条 `warning` 级“自动规则提醒”告警并通过 WebSocket `alert` 推送。

出粮模拟约定：`pet_feeder` 的 `feed` 指令使用 `params.portions`（份，1 份 = 15 g；默认 1 份）。MQTT 启用时设备返回 `ack status=success` 后，后台向称重模拟节点发布 `pet/sensor/{PURRWATCH_SENSOR_NODE_ID}/cmd/weight`（`{"delta_food_g": portions × 15}`，默认节点 `bowls-01`），模拟盆中重量在下一次遥测中增加对应克数；失败、超时或重复回执不增加重量。

自动规则防重复触发约定：同一规则默认冷却时间为 60 秒（可在规则 `condition` 中用 `cooldown_s` 覆盖），冷却期内不重复下发指令；同一设备存在 `pending` 指令时跳过自动触发，避免温度持续超限时每秒重复控制；规则条件或描述变更后会重新计时。

自动规则持续时间约定：`condition.sustain_s` 表示条件必须连续满足的秒数（缺省 0 表示立即触发）；条件中断后计时清零，触发后重新计时。后台监控循环约每 10 秒检查一次，实际触发时间约有 10 秒粒度。规则执行参数通过 `condition.params` 传递（例如空调 `{"target_temp_c": 24}`），规则引擎会把参数随指令下发给设备。

手动控制优先约定：`DeviceAuthorization.authorized` 控制的是**自动控制授权**，手动控制不要求先授权（设备在线即可下发，前端不再以未授权阻止手动操作）；手动控制成功后自动控制授权会被取消并记录 `manual_override_ts_ms`；若已启用的自动规则条件仍满足，后台只生成“自动控制已暂停，请重新授权”告警提醒（同一次手动覆盖只提醒一次），不自动执行控制；用户重新调用授权接口设置为 `authorized=true` 后清除手动覆盖，自动规则恢复执行。

自动规则可用指标：`temp_c`、`humidity`、`food_g`、`water_g`、`illuminance`、`pir_motion`、`activity_count`（当前用户近 24 小时活动记录数）；`condition` 可选 `time_range: ["22:00", "07:00"]` 表示仅在**北京时间**该时间段内生效，支持跨午夜区间。

摄像头/传感器节点配置与离线：用户可通过上述简单配置接口维护自己的摄像头和传感器节点；摄像头心跳超时（按当前用户的 `offline_threshold_s`）会标记 `offline`、生成“摄像头离线”告警并推送 `camera_state` WebSocket 消息。

离线检测约定：后台按设置项 `offline_threshold_s` 定时检查传感器节点与智能设备的最近上报时间，超时后标记离线并生成离线告警（同一次离线不重复告警）；收到 `pet/sensor/{node}/status` 的离线状态或设备状态上报 `online: false` 时也立即标记离线并告警。前端可通过 WebSocket 收到 `alert` 与 `device_state` 推送。

指令超时约定：MQTT 启用时控制指令处于 `pending` 后，超过设置项 `command_ack_timeout_s`（默认 30 秒）仍未收到设备 ack，后台将该指令更新为 `failed`、写入超时原因和 `acked_ts_ms`，生成“智能设备控制失败”告警并通过 WebSocket 推送 `device_ack`；超时后的迟到 ack 不覆盖超时结果。

## 设置与 ROI 配置

设置与 ROI 按当前登录用户隔离：每个用户拥有独立的阈值、离线/超时阈值、录像保留天数、码率上限和摄像头 ROI 配置。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/settings` | 获取当前用户的提醒阈值、设备离线阈值、指令 ack 超时阈值、录像保留天数（默认 7 天）、码率上限、烟感电压阈值 `smoke_mv_threshold`（默认 1500 mV）、夜间 PIR 设置 `pir_night_enabled` / `pir_night_start` / `pir_night_end` 等设置 |
| PUT / PATCH | `/api/settings` | 修改设置（温湿度范围、食水低重量提醒值、设备离线阈值、指令 ack 超时阈值、录像保留天数、码率上限、烟感电压阈值、夜间 PIR 检测开关与 `HH:MM` 起止时间等）；夜间起止时间格式非法或起止相同返回 422 |
| GET | `/api/settings/roi?camera_id=` | 获取指定摄像头的食盆/水盆/禁区 ROI 配置 |
| PUT | `/api/settings/roi` | 保存 ROI 配置；持久化成功后向 `pet/ai/{camera_id}/config/roi` 发布最新 ROI，MQTT 发布失败不影响保存；AI 也可轮询 `GET /api/settings/roi` 刷新 |

ROI 配置示例：

```json
{
  "camera_id": "cam_bowls",
  "zones": {
    "food": [0.1, 0.45, 0.35, 0.4],
    "water": [0.55, 0.45, 0.35, 0.4],
    "forbidden": [[0.05, 0.05, 0.2, 0.2], [0.72, 0.1, 0.2, 0.25]]
  }
}
```

ROI 结构约定（前后端与 AI 统一）：

- `food`、`water`：单个归一化矩形 `[x, y, w, h]`，坐标范围 0～1；
- `forbidden`：多个归一化矩形组成的数组 `[[x, y, w, h], ...]`，可以为空数组；AI 判断目标锚点命中任意一个禁区矩形即视为进入禁区；
- 前端按此结构保存多个禁区矩形，AI 端按“任一禁区命中”处理，不能把 `forbidden` 当成单个矩形解析。

## WebSocket

- 路径：`/ws/events?token=<token>`
- 用途：向当前登录用户推送新事件、异常提醒、设备状态变化、摄像头状态变化（`type="camera_state"`，包含 `camera_id`、`status`、`online`、`last_seen_ts_ms`）、传感器遥测（`type="telemetry"`，包含 `node_id`、`ts_ms`、各测量字段与 `sampling_mode`）、传感器节点状态（`type="sensor_state"`，包含 `node_id`、`online`、`last_seen_ts_ms`、`sampling_mode`）、夜间 PIR 活动区间（`type="pir_activity"`，包含 `id`、`node_id`、`start_ts_ms`、`end_ts_ms`、`last_true_ts_ms`、`duration_s`）和实时跟踪结果；未带有效 token 的连接会被拒绝，推送按用户隔离

实时跟踪消息示例：

```json
{
  "type": "tracking",
  "data": {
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
}
```

- 前端收到 `type="tracking"` 时按 `camera_id` 更新对应视频上的框选层，标签显示“猫”或“猫 #track_id”；
- 收到空 `detections` 或超过 3 秒没有新跟踪消息时清除该摄像头上的旧框；
- 页面刷新或切换摄像头时先调用 `GET /api/cameras/{camera_id}/tracking` 获取最新快照。

## 统一约定

- 所有时间使用 epoch 毫秒 `ts_ms`
- 资源不存在返回 `404`，请求参数错误返回 `422`
- 前端开发服务器通过 Vite 代理访问 `/api` 与 `/ws`
- 支持同一账号配置多路摄像头；每路 `hls_url` 由 MediaMTX 提供并需独立配置心跳；未配置视频流地址时监控页提示“未配置视频流地址”
- 告警仅在 Web 页面打开时通过 WebSocket 展示，不做手机 App、小程序或锁屏推送；环境阈值告警去重按“告警标题 + 传感器节点”区分，水盆倾倒告警去重按摄像头区分，避免多节点/多摄像头互相吞告警
- 首版不做主机断电主动提醒（仅设备离线/网络断开检测）；烟感接入按上文约定：当前 SF1 仅上送未标定的 MQ-2 原始 ADC mV（不代表 ppm/准确烟雾浓度，固件不发送 `smoke_alarm`），后端旧显式 `smoke_alarm=true`/1500 mV 启发式规则仅作旧协议兼容且未标定；漏水传感器首版不实现，保留扩展接口
