# PurrWatch N6-A 全链路接口审查与联调方案报告

**最终状态：`N6_A_READY_WITH_GAPS`**

- 审查日期：2026-12-26
- 审查范围：BearPi-HM Nano2 固件（N5 网络 + N5-H 测试模式开关）、MQTT 协议、FastAPI/SQLite 后端、Vue 3 前端。
- 审查方式：只读源码检查、契约/交付文档核对、SQLite `mode=ro` 只读数据快照；**未修改固件、后端、前端、数据库、MQTT 或阈值，未执行 Git 写操作，未烧录或操作实板**。
- 结论摘要：固件 → MQTT → 后端 → SQLite 的数据链路和三节点身份/字段隔离已经确认；后端已具备节点列表、按节点查询最新/历史遥测及离线状态的能力。**主要缺口在前端**：当前前端没有登录/Token 机制，所有 GET 请求失败后会静默回退到 `mock/data.js`，未调用 `/api/sensor-nodes`，没有三节点实时展示、PIR/光照展示和烟感未标定说明；后端遥测/状态也没有通过 WebSocket 推送且前端未实现任何实时刷新/轮询。缺口不阻塞 N6-B 的后端/固件链路验证，但必须在 N6-C 前处理，因此判定 `N6_A_READY_WITH_GAPS`。

---

## 1. Git 状态和审查基线

### 1.1 现场 Git 状态（A1，只读）

```text
当前分支: feat/guobiru-n4-sensor-integration
HEAD:     1f47584b648178ff573ff70cee8785806f9d8e99
HEAD 说明: docs: 记录 SF1 蜂鸣器实板测试结果
HEAD 时间: 2026-12-26T15:17:41+08:00
upstream: origin/feat/guobiru-n4-sensor-integration
upstream SHA: 1f47584b648178ff573ff70cee8785806f9d8e99
ahead/behind: 0 ahead / 0 behind
```

- **与 N5-H 报告记录的关系**：N5-H 报告（`docs/experiments/n5-h-buzzer-validation-report.md`）记录的是 N5-H 执行前 HEAD `02e04246dbd044718b98e70a8caaa2ac359294d4`；现场核实当前 HEAD 已前进到 `1f47584b...`，其两个新提交为 N5-G-H 阶段提交：
  - `612d3c6f2d323b7413ca48232c721aae1b370361` `test(firmware): 添加 SF1 蜂鸣器安全测试`
  - `1f47584b648178ff573ff70cee8785806f9d8e99` `docs: 记录 SF1 蜂鸣器实板测试结果`
- 远端功能分支与本地 HEAD 一致，无分叉；N4 基线 `8bd401c7b2b34532656697ca9b170205407f0238` 为 HEAD 祖先；N5-B/C/D/EF 提交 `c20b9d5`、`1b8812b`、`02e0424` 均在历史中且未被修改。
- 执行前 `git status --short --branch --untracked-files=all`：

```text
## feat/guobiru-n4-sensor-integration...origin/feat/guobiru-n4-sensor-integration
?? docs/experiments/n5-g-git-delivery-report.md
?? docs/experiments/n5-h-git-delivery-report.md
```

- staged：空；unstaged：空；untracked：两份历史 Git 交付报告（`n5-g-git-delivery-report.md`、`n5-h-git-delivery-report.md`），均确认是 N5-G / N5-H 阶段生成的本地交付报告，保留不动。
- 无其他成员未提交改动；无进行中的 merge/rebase/cherry-pick；`git diff --check` 返回 0。
- 最近 15 条提交（执行时）：

```text
1f47584 docs: 记录 SF1 蜂鸣器实板测试结果
612d3c6 test(firmware): 添加 SF1 蜂鸣器安全测试
02e0424 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b docs: 补充 N5 多板型网络交付文档
c20b9d5 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c feat(firmware): 完成 N4 多板型传感器集成
6b7ab13 feat(backend): 接入烟感异常告警与回放自动标记 (#30)
69da78e Merge pull request #24 from xingxiangshicheng11/feat/guobiru-is1-sensors
070fb33 feat(backend): 接入烟感异常告警与回放自动标记
9ab3234 feat(backend): 第一版范围调整为只识别猫 (#28)
27a7ced feat(backend): 第一版范围调整为只识别猫
10fbe9b feat(backend): 增加多猫共享事件与消息幂等处理 (#27)
41de5af feat(backend): 增加多猫共享事件与消息幂等处理
27750e2 feat(backend): 完善设备配置、手动控制优先与自动规则指标 (#26)
44604e8 feat(backend): 完善设备配置、手动控制优先与自动规则指标
```

- 审查期间未执行 `git add/commit/push/reset/rebase/merge/stash/clean` 或切换分支。本报告为本阶段唯一新增文件（未跟踪，未提交）。

### 1.2 审查依据文件

- 固件：`firmware/bearpi-hm-nano2/src/n5_net.c`、`n5_payload.c`、`n5_ring.c`、`n5_identity.c`、`n5_policy.c`、`app/purrwatch_node/n1_env_main.c`、`e53_sf1.c`、`pw_mqtt.c`、`pw_net.c`、`BUILD.gn`。
- 契约与交付文档：`docs/contracts/mqtt_topics.md`、`docs/contracts/api.md`、`docs/contracts/db_schema.md`、`docs/experiments/n5-network-delivery.md`、`docs/experiments/n5-evidence-index.md`、`docs/experiments/n5-backend-protocol-audit.md`、`docs/experiments/n5-ef-final-report.md`、`docs/experiments/n5-h-buzzer-validation-report.md`。
- 后端：`backend/app/mqtt_client.py`、`services/ingest.py`、`services/monitor.py`、`services/rule_engine.py`、`routers/telemetry.py`、`routers/sensor_nodes.py`、`routers/ws.py`、`ws_manager.py`、`models.py`、`schemas.py`、`auth.py`、`main.py`、`config.py`、`seed.py`、各 routers。
- 前端：`frontend/src/api/client.js`、`router/index.js`、`App.vue`、`views/*.vue`、`mock/data.js`、`utils/format.js`、`vite.config.js`、`package.json`、`deploy/nginx/nginx.conf`。
- 运行数据只读快照：`data/purrwatch.db`（SQLite `mode=ro`）。

---

## 2. 固件 MQTT 协议字段表

### 2.1 三节点身份与 Topic

| 主控/扩展板 | Node ID | Topic（telemetry） | Topic（status/LWT） | Client ID | 传输语义 |
|---|---|---|---|---|---|
| BearPi A / E53-IA1 | `env-01` | `pet/sensor/env-01/telemetry` | `pet/sensor/env-01/status` | `purrwatch-env-01-<MAC12>`（回退 `purrwatch-env-01-n5c`） | telemetry QoS0 非保留；status/LWT QoS1 + retain |
| BearPi B / E53-IS1 | `pir-01` | `pet/sensor/pir-01/telemetry` | `pet/sensor/pir-01/status` | `purrwatch-pir-01-<MAC12>`（回退 `purrwatch-pir-01-n5c`） | 同上 |
| BearPi C / E53-SF1 | `smoke-01` | `pet/sensor/smoke-01/telemetry` | `pet/sensor/smoke-01/status` | `purrwatch-smoke-01-<MAC12>`（回退 `purrwatch-smoke-01-n5c`） | 同上 |
| 旧 ALL 配置 | `all-01` | 禁止 `n5_net=true` 构建 | 同上 | 不联网 | 仅离线兼容 |

- `n4_board_config.h` 固定 `IA1=env-01`、`IS1=pir-01`、`SF1=smoke-01`、`ALL=all-01`；`BUILD.gn` 断言 `n5_net=true` 仅允许 IA1/IS1/SF1，`ALL` 保持离线。
- `n5_identity.c` 生成 Topic/Client ID；Client ID 使用 Wi-Fi MAC 小写 12 位十六进制，MAC 获取失败回退 `purrwatch-<node>-n5c`。

### 2.2 Telemetry 字段对照表

| 字段 | 类型 | IA1 `env-01` | IS1 `pir-01` | SF1 `smoke-01` | 说明/约束 |
|---|---|---|---|---|---|
| `node_id` | string | 必发 `"env-01"` | 必发 `"pir-01"` | 必发 `"smoke-01"` | 由板型宏固定，不取运行时可写值 |
| `ts_ms` | uint64 毫秒 | SNTP 同步后发送 | 同左 | 同左 | SNTP 未同步时**省略整个字段**，不伪造启动时钟 Unix 时间；同步后发布时取 `PwEpochMs()`；缓存帧补发使用发布时 `ts_ms`（已知限制） |
| `temp_c` | float（2 位小数） | 有效 HARDWARE 时发送 | 不发送 | 不发送 | 仅 SHT30 `valid=1 && source=HARDWARE` 且有限值 |
| `humidity` | float（2 位小数） | 有效 HARDWARE 时发送 | 不发送 | 不发送 | 仅 SHT30 有效值 |
| `illuminance` | float（1 位小数） | 有效 HARDWARE 时发送 | 不发送 | 不发送 | 仅 BH1750 有效值，单位 lux |
| `pir_motion` | bool | 不发送 | 有效 HARDWARE 时发送 | 不发送 | `true=MOTION/人体或热源活动`，`false=IDLE`；**不代表猫识别或猫在场**；初始化/读取错误时省略 |
| `smoke_mv` | uint32 整数 | 不发送 | 不发送 | 有效 ADC 时发送 | MQ-2 ADC 原始毫伏值（0–3600，未标定），**不换算 ppm/浓度** |
| `smoke_alarm` | bool | 不发送 | 不发送 | **永不发送** | 固件无此输出路径；`n5_payload.c` 无 `smoke_alarm` 序列化代码 |
| `food_g` | null | 固定 `null` | 固定 `null` | 固定 `null` | N4 `SIMULATED` 模拟重量故意忽略，永远不作为真实重量发送 |
| `water_g` | null | 固定 `null` | 固定 `null` | 固定 `null` | 同上 |
| `sampling_mode` | string | `"normal"` | `"normal"` | `"normal"` | N5 固件固定 1Hz `normal`；未实现 focus 命令订阅 |
| `beep`/`beep_off` | — | 不发送 | 不发送 | 不发送 | 仅在 N4 串口日志/统一帧内出现，不进入 MQTT telemetry |
| `seq`/`uptime_ms` | — | 不发送 | 不发送 | 不发送 | 仅在串口 `[N4]`/`[N5]` 日志，不在协议载荷中 |

- **字段省略/无效值**：`n5_payload_from_frame()` 只对 `valid=1 && source=HARDWARE` 且有限/范围内字段置位；无效或未连接字段省略（不是伪造 0）；`food_g`/`water_g` 始终输出显式 `null`（不是省略）。`smoke_mv > 3600` 在帧层/载荷层范围拒绝；`pir_state` 非 IDLE/MOTION 省略。
- **字段隔离验证**：N5-D2 30 分钟三节点各 1800 条：`env-01` 仅温湿度/光照，`pir-01` 仅 `pir_motion`，`smoke-01` 仅 `smoke_mv`；后端跨板字段、重量字段非空计数均为 0。固件输出不含后端未知的自定义字段；除 `seq/uptime_ms/beep` 仅串口字段外，telemetry 字段与后端 `TelemetryOut` 对齐。
- **当前源码确认**：N5-H 仅增加 `buzzer_test` 编译开关、测试适配器/策略/测试文件；正式构建默认 `buzzer_test=false`，`n1_env_main.c` 只在 `BUZZER_TEST_ENABLE` 时启动测试任务；不改动 N5 网络/MQTT/ADC 逻辑。`e53_sf1.c` 无 ADC 自动触发蜂鸣器路径，`n5_payload.c` 无 `smoke_alarm=true` 输出路径。

### 2.3 Status / LWT 字段

- 在线心跳（连接成功即发，此后约每 10s；QoS1 + retain）：

```json
{"node_id":"smoke-01","ts_ms":1798268914074,"online":true}
```

- `ts_ms` 仅在当前 SNTP 已同步时输出；未同步时 `{"node_id":"...","online":true}`。
- CONNECT 时设置 LWT（同 status Topic，QoS1 + retain）：`{"node_id":"...","online":false}`（同步后连接则带连接时刻 `ts_ms`，不是断开时刻）；clean session，keepalive 30s。
- 优雅重连调用 `PwMqttDisconnect()` 发送 DISCONNECT 以抑制 LWT；异常断开 LWT 未在 N5-D 固件上独立实测（`N5_EF_READY_WITH_LIMITATIONS`）。
- 当前 MQTT 为局域网明文 TCP 1883；`deploy/mosquitto/mosquitto.conf` 配置 `allow_anonymous true`、`persistence false`，无 TLS/认证，仅适用于演示环境。

### 2.4 断线/缓存/重连数据行为

- 采集任务 1Hz 将 `pw_sensor_frame_t` 写入 16 帧 Ring；网络任务独立消费，drop-newest，满队列拒绝新帧并累计 `drops`。
- 断线时退避 `2s→4s→8s→16s→30s`；恢复后先补发 Ring 中保留的最多 16 帧，再恢复实时 1Hz；补发帧的 `ts_ms` 为发布时刻（已知限制）。
- 热点断线/恢复和 Mosquitto 重启恢复已在 N5-D2 通过；恢复后三节点自动重连并恢复 telemetry/status。
- 启动时 SNTP 未同步的阶段 `ts_ms` 省略，后端以服务器时间回退；N5-D1 SF1 启动日志已观察 seq=1–3 无 `ts_ms`、同步后出现 `ts_ms`。

---

## 3. 后端数据流和接口清单

### 3.1 MQTT → 数据库数据流

1. `mqtt_client.start_mqtt_client()` 用 Paho 客户端 `purrwatch-backend`，订阅 `pet/#`。
2. `on_message` JSON 解析；`_dispatch(topic,payload)`：
   - `pet/sensor/*/telemetry` → `ingest.ingest_telemetry(db,payload)`
   - `pet/sensor/*/status` → `ingest.ingest_sensor_status(db,payload)`
   - 另分发 AI event/zone/tracking 与 device state/ack。
3. `ingest_telemetry()`：
   - `node_id = payload.get("node_id") or "bowls-01"`；查 `SensorNode`（必须存在且 `owner_id` 非空），未知/未归属节点直接忽略。
   - `ts_ms = int(payload.get("ts_ms") or now)`；缺失/null/0 回退服务器当前时间。
   - 幂等：同 `node_id + ts_ms` 已存在则返回旧记录，仅刷新节点在线状态/last_seen。
   - 写入 `sensor_readings`（`owner_id` 来自节点）；更新 `sensor_nodes.online=True`、`last_seen_ts_ms`（取较大值）、`sampling_mode`、`updated_ts_ms`；`db.commit()`。
   - 温度/湿度超限及显式非空 `food_g`/`water_g` 低于阈值时生成告警（同标题+节点来源 60s 去重）；`smoke_alarm` 为 true 或 `smoke_mv >= smoke_mv_threshold`（默认 1500mV）时调用 `_handle_smoke_alarm()` 生成 critical“烟雾异常”告警及 `anomaly_smoke` 事件（有摄像头时），同节点 60s 去重；随后执行自动规则 `execute_auto_rules()`。
   - 不广播 telemetry 到 WebSocket；告警/事件创建时通过 `manager.broadcast_sync` 推送 `alert`/`event`。
4. `ingest_sensor_status()`：按 `node_id` 找节点；`online = bool(payload.get("online", True))`；`online` 真时写 `last_seen_ts_ms=ts_ms`；`not online && was_online` 时生成一次 warning“传感器离线”告警并推送 alert；不广播节点状态消息。
5. `monitor_loop()` 每 10s 运行 `run_offline_checks()`：对 `online=True` 且 `last_seen_ts_ms < now - offline_threshold_s*1000`（默认 30s）的节点置 `online=False` 并生成“传感器离线”告警；设备、摄像头同理；不重复告警。
6. WebSocket `/ws/events`：连接鉴权 token；目前只发送 `event`、`alert`、`device_state`、`device_ack`、`camera_state`、`tracking` 等广播；**没有 telemetry、sensor_node online/offline 状态广播**。

### 3.2 REST / WebSocket 接口清单

| 范围 | 方法与路径 | 说明 |
|---|---|---|
| 健康 | `GET /health` | 服务健康 |
| 认证 | `POST /api/auth/register`、`POST /api/auth/login`、`GET /api/auth/me` | 登录返回 Bearer Token；当前需认证接口默认要求 `Authorization: Bearer <token>` |
| 传感器节点 | `GET /api/sensor-nodes` | 当前用户全部节点（`node_id`、`name`、`location`、`online`、`last_seen_ts_ms`、`sampling_mode`、`updated_ts_ms`） |
| 传感器节点 | `POST /api/sensor-nodes`、`GET/PATCH /api/sensor-nodes/{node_id}` | 注册/查询/修改节点名称位置；节点 ID 全局唯一 |
| 遥测 | `GET /api/telemetry/latest?node_id=` | 可选 `node_id`；不传返回当前用户全局最新一条（**可能来自任一节点**）；无数据 404 |
| 遥测 | `GET /api/telemetry/series?node_id=&hours=24` | 可选 `node_id`；`hours` 1–720；按 `ts_ms` 升序返回；**仅 `hours` 相对范围，无 `from_ts_ms/to_ts_ms`** |
| 实时推送 | `WS /ws/events?token=<token>` | 鉴权后接收 event/alert/device_state/device_ack/camera_state/tracking；无 telemetry/status 推送 |
| 事件 | `GET /api/events?camera_id=&category=&event_type=&cat_id=&from_ts_ms=&to_ts_ms=&limit=&offset=`；`GET /api/events/{id}`、`/{id}/clip`、`/{id}/clip/file` | 事件历史与片段 |
| 告警 | `GET /api/alerts`、`POST /api/alerts/{id}/read` | 当前用户告警（无分页）；支持标记已读 |
| 活动 | `GET /api/activity/records`、`GET /api/activity/summary` | 区域活动记录/统计（AI zone 事件派生） |
| 摄像头 | `GET/POST /api/cameras`、`GET/PUT/PATCH /api/cameras/{id}`、`POST /{id}/heartbeat`、`GET /{id}/tracking` | 摄像头配置/心跳/跟踪快照 |
| 录像 | `GET/POST /api/recordings`、`GET /api/recordings/{id}/file` | 录像分段查询/注册/文件 |
| 智能设备 | `GET/POST /api/devices`、`GET/PUT/PATCH/DELETE /api/devices/{id}`、`PATCH /{id}/authorization`、`GET/PATCH /{id}/limits`、`POST/GET /{id}/commands` | 智能设备控制与授权（非 BearPi 传感器节点） |
| 自动规则 | `GET/POST /api/auto-rules`、`GET/PATCH/DELETE /api/auto-rules/{id}` | 自动控制规则 |
| 设置 | `GET/PUT/PATCH /api/settings`、`GET/PUT /api/settings/roi` | 用户阈值/ROI |
| 猫档案 | `GET/POST /api/cats`、`GET/PUT/PATCH/DELETE /api/cats/{id}`、`POST /{id}/reference-images`、`POST /{id}/register` | 基础档案；个体识别为后续扩展 |

### 3.3 三个节点注册、归属与当前数据快照

只读查询 `data/purrwatch.db`（审查时刻）：

- 用户：`users` 仅 `id=1, username=demo, role=user`。
- 节点 `sensor_nodes`：

| node_id | owner_id | name | location | online | last_seen_ts_ms | sampling_mode |
|---|---:|---|---|---|---:|---|
| `bowls-01` | 1 | 食盆水盆称重节点 | 餐厅食盆水盆附近 | 0 | 1797991053896 | normal |
| `env-01` | 1 | null | null | 0 | 1798190775901 | normal |
| `pir-01` | 1 | IS1 PIR 活动节点 | 客厅 | 0 | 1798190778814 | normal |
| `smoke-01` | 1 | SF1 MQ-2 电压节点 | 厨房 | 1 | 1798269747074 | normal |

- `sensor_readings` 累计：`bowls-01` 25 条、`env-01` 4421 条、`pir-01` 4076 条、`smoke-01` 4987 条；`owner_id` 均为 1。
- 最新记录：
  - `env-01`：`temp_c=26.04, humidity=42.16, illuminance=653.3`，其余传感器/重量字段 NULL；
  - `pir-01`：`pir_motion=0`，其余字段 NULL；
  - `smoke-01`：`smoke_mv=61.0, smoke_alarm=NULL`，其余字段 NULL（`last_seen` 距查询约 1.5 秒）；
  - `bowls-01`：历史旧记录（`food_g=50.0, water_g=100.0`，来自早期测试数据，不是当前三块 BearPi 节点数据）。
- 告警标题统计：`传感器离线` 21 条、`室内温度过高` 2 条、`食盆重量偏低` 1 条、`长时间未检测到活动` 1 条、`疑似水盆倾倒` 1 条、`猫A疑似进食` 1 条、`水盆重量偏低` 1 条、`摄像头离线` 1 条、`室内湿度过高` 1 条；**烟雾相关告警 0 条**。
- 设置 `app_settings` 当前 `user:1`：`temp_min_c=18, temp_max_c=30, humidity_min=30, humidity_max=70, food_low_g=80, water_low_g=150, offline_threshold_s=30, smoke_mv_threshold=1500, command_ack_timeout_s=30, recording_retention_days=7, recording_bitrate_limit_mbps=3.0`。
- 当前 `env-01`/`pir-01` 离线是未接入实板的状态；历史 N5-D2 证据证明三板并发时三节点均在线并各入库 1800 条。

### 3.4 后端关键行为/边界记录（不修改）

- **节点区分方式**：后端不按板型字段白名单校验，而是按 `node_id` 存节点、按字段可空列存数据；板型隔离依赖固件只发本板字段（以及 N5 固件 `food/water=null`）。后端可区分节点及字段实际值，但没有“env-01 禁止写入 smoke_mv”等板型级拒绝规则；若异常客户端伪造其他字段仍会被写入（现有服务信任受信局域网）。
- **跨节点混淆风险**：`_dispatch` 只按 Topic 前缀/后缀路由，不校验 Topic 中 `{node}` 与 payload `node_id` 一致；`ingest_telemetry` 在 `node_id` 缺失时默认 `bowls-01`。实际固件均发送正确 `node_id`，N5-D2 无串扰；这是 N6-B 应覆盖的边界测试/后续硬化点。
- **重复/乱序/时间戳**：
  - 相同 `(node_id, ts_ms)` 幂等返回旧记录；
  - 旧 `ts_ms` 遥测仍会插入历史表，但 `last_seen_ts_ms` 不会回退（取较大值）；
  - `ingest_sensor_status(online=true)` 无条件 `last_seen_ts_ms=ts_ms`，没有单调保护（可能被旧状态消息回退）；
  - 缺失 `ts_ms` 回退服务器接收时间；非法非数值 `ts_ms` 会在 dispatch 中抛异常并回滚丢弃该消息；负数/未来时间没有显式范围校验；
  - 遥测阈值告警按 `ts_ms` 做 60s 去重（事件时间可能为旧/缓存时间）；状态离线告警使用服务器 `now`。
- **当前告警阈值行为**：温度/湿度上下限、`food_low_g=80`、`water_low_g=150`、`smoke_mv_threshold=1500` 均为现有默认值；N5 三节点 `food_g`/`water_g` 为 null，故不触发低重量告警；`smoke_mv` 60–70mV 远低于 1500mV，且固件不发 `smoke_alarm`，当前无烟雾告警。后端 `_handle_smoke_alarm` 仍保留“`smoke_alarm=true` 或 `smoke_mv >= 1500mV` 生成 critical 烟雾异常”的既有策略；该 mV 阈值为未标定启发式，不代表 ppm/浓度，N6-A 不修改。
- **WebSocket**：`ConnectionManager` 按用户隔离；当前只广播事件/告警/设备/摄像头/跟踪，**不广播**遥测或传感器节点在线状态；前端也没有连接 `/ws/events`。
- **MQTT 安全**：Mosquitto 明文 1883、`allow_anonymous true`、无 TLS/账号；配置代码支持可选 username/password 但当前 compose 未启用；仅演示局域网可用。

---

## 4. 数据库表及关键字段

### 4.1 核心链路表

| 表 | 关键字段 | 与 N6 的关系 |
|---|---|---|
| `sensor_nodes` | `node_id` PK、`owner_id`、`name`、`location`、`online`、`last_seen_ts_ms`、`sampling_mode`、`updated_ts_ms` | 三节点身份、是否归属 demo、在线/离线状态 |
| `sensor_readings` | `id` PK、`owner_id`、`node_id`、`ts_ms`、`food_g`、`water_g`、`temp_c`、`humidity`、`illuminance`、`pir_motion`、`smoke_mv`、`smoke_alarm`、`sampling_mode` | 遥测历史；字段可空，节点+ts 唯一性由入库逻辑保证（无数据库唯一约束） |
| `alerts` | `id`、`owner_id`、`event_id`、`level`、`title`、`message`、`created_ts_ms`、`read` | 离线/烟感/温湿度/重量告警来源；当前用户隔离 |
| `events` | `id`、`owner_id`、`camera_id`、`event_type`、`category`、`start_ts_ms`、`end_ts_ms`、`meta`、`created_ts_ms` | `anomaly_smoke` 等事件；回放标记 |
| `app_settings` | `key` PK（`user:<id>`）、`value` JSON、`updated_ts_ms` | 用户阈值，当前默认见上 |
| `users` | `id`、`username`、`role`、`created_ts_ms` | Token 认证/数据归属 |
| `cameras` | `id`、`owner_id`、`status`、`last_seen_ts_ms`、`hls_url` | 实时监控/回放 |
| `devices`、`control_commands`、`auto_rules` | `id`/`command_id`、`owner_id`、`online`、`state`、`condition` 等 | 智能设备控制（与三块 BearPi 传感器节点不是同一组资源） |
| `recordings`、`activity_records`、`roi_configs` | 各自摄像头/区域/时间字段 | 回放与 AI 活动（N6 不重点改） |

- 现有 SQLite 数据库无 `sensor_readings` 的 `(node_id, ts_ms)` 唯一索引/外键；重复保护靠应用逻辑（`existing` 查询）；N6-B 可用测试验证约定，不建议在 A 阶段改表。
- `sensor_readings` 的 `owner_id` 在入库时从节点记录复制；API 查询按当前用户过滤。

---

## 5. 前端页面和接口清单

### 5.1 路由与页面

| 路由 | 视图文件 | 当前内容/调用的 API | 实时/历史与状态 |
|---|---|---|---|
| `/` | `Dashboard.vue` | `getCameras`、`getLatestTelemetry`、`getEvents`、`getAlerts`；卡片摄像头在线、室内温度/湿度、食盆/水盆重量、事件、告警 | 仅 `onMounted` 加载一次；**未区分节点**；重量卡片使用最新记录/模拟回退 |
| `/live` | `Live.vue` | `getCameras`（HLS 播放占位） | 摄像头视频占位，无传感器实时 |
| `/playback` | `Playback.vue` | `getCameras`、`getEvents(camera_id)`、`getRecordings(camera_id,date)` | 事件/录像回放占位；非传感器链路 |
| `/events` | `Events.vue` | `getEvents`、`getAlerts`、`markAlertRead` | 事件/告警；无 WebSocket/轮询 |
| `/cats` | `Cats.vue` | `getCats`、`createCat` | 猫档案基础信息 |
| `/environment` | `Environment.vue` | `getLatestTelemetry()`、`getTelemetrySeries()` | 温湿度趋势、食盆/水盆重量趋势、烟感读数卡片；**不按节点筛选**；无 PIR、无光照、无历史节点切换 |
| `/devices` | `Devices.vue` | `getDevices`、`getAutoRules`、`getCommands`、`updateAuthorization`、`sendCommand` | 智能设备控制/授权，**不包含 `/api/sensor-nodes` 或传感器节点状态** |

- `App.vue` 顶栏提供上述 7 个导航入口；无登录页/用户切换/告警 WebSocket 状态提示。
- `frontend/src/api/client.js` 只封装了摄像头、猫、事件、全局最新/序列遥测、录像、智能设备、规则、告警；**没有** `getSensorNodes`、按节点 latest/series、登录、token 管理、WebSocket 封装。
- `frontend/src/mock/data.js`：静态模拟摄像头、猫、事件（含 `anomaly_smoke`、`smoke_mv=1800`、`smoke_alarm=false`）、`latestTelemetry`（`bowls-01`，模拟重量 320.5/1250、`smoke_mv=86`、`smoke_alarm=false`）、24 小时模拟重量/温湿度序列、设备、告警、规则、指令；`getWithFallback()` 对任何请求异常直接返回这些 mock 数据。
- `frontend/src/utils/format.js`：时间、事件类型中文标签、类别、设备类型标签；无 PIR/烟感/节点状态专用文案函数。
- 构建/运行：`package.json` 使用 Vue 3 + Vue Router + Vant + ECharts + Hls.js；无前端自动化测试依赖/脚本；`vite.config.js` 代理 `/api`、`/ws` 到 `127.0.0.1:8000`；`deploy/nginx/nginx.conf` 代理 `/api/`、`/ws/` 到 backend。

### 5.2 关键前端现状结论

1. **没有登录/Token**：`client.js` 的 `fetch` 不带 `Authorization`，也没有 login 页面或 localStorage token；后端所有传感器节点/遥测/事件/告警接口都要求 Bearer Token（无 token 返回 401）。由于 `getWithFallback` 捕获错误并返回 mock，当前页面在没有手动注入 token 时实际显示的是 `mock/data.js` 演示数据，**不是三块 BearPi 的实时数据**。这是 N6-C 的首要阻塞项（对 N6-B 不阻塞后端验证）。
2. **没有三节点列表/状态展示**：前端完全不调用 `/api/sensor-nodes`；`online`/`last_seen_ts_ms` 未展示；`env-01`、`pir-01`、`smoke-01` 的节点名称/位置（当前 DB 中 env-01 名称和位置仍为 null，pir/smoke 有名称位置）没有传感器监控页。
3. **遥测接口使用方式不符合多节点**：`getLatestTelemetry()` 不带 `node_id`，后端返回用户全局最新一条；当前最新通常是 `smoke-01`，Dashboard 的“室内温度/湿度”会取到空值、重量为 null；`getTelemetrySeries()` 不带 `node_id`，返回四节点混合序列，Environment 直接把混合行用于温湿度/重量图表，图表和“最新”逻辑会串节点。
4. **字段展示缺口**：
   - IA1：温度/湿度在 Dashboard/Environment 有简单显示，光照 `illuminance` 在前后端都没有展示；
   - IS1：`pir_motion` 后端已入库/API 可返回，但前端完全没有 PIR 展示，更没有“人体/热源活动”文案；
   - SF1：Environment 显示“烟感读数 xxx mV / 未报警|烟雾报警”，但没有要求的“未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度”提示，且依赖 `smoke_alarm` 文案；没有 SF1 历史曲线/更新时间/节点在线状态卡片；
   - 模拟称重：Dashboard/Environment 有食盆/水盆重量卡片与曲线，mock fallback 会把 320.5g/1250g 等模拟值展示成普通数据，正式页面未标“模拟数据”或隐藏；真实 N5 节点传 null 时显示 `-`，无低重量告警（符合后端），但 UI 仍以真实重量名义呈现。
5. **实时机制**：前端无 WebSocket 连接、无定时轮询、无重连/离线提示；数据只在 `onMounted` 或按钮刷新时加载。后端虽提供 `/ws/events`，但不推送遥测/节点在线状态，所以即使前端接入 WS 也不能实时获得传感器变化，需要轮询或扩展后端推送（建议 N6-C 先轮询，N6-D 可选 WS/恢复）。
6. **错误/空数据/断网**：`getWithFallback` 静默吞掉网络/401/500 错误并显示 mock，用户无法知道数据是假数据还是真实数据；没有 loading 失败提示/重试状态/页面断网横幅（部分页面有“模拟/节点遥测”字样，但不是明确错误状态）；`Environment.load()` 的 `Promise.all` 若抛出非 fallback 错误（理论上 fallback 掩盖）没有 try/catch；空列表有部分空态提示；状态不显示数据新鲜度/过期判断。
7. **模拟/写死内容**：`mock/data.js` 包含固定模拟重量、模拟烟感读数/事件、模拟设备/猫/告警；`Live.vue` 视频框为框架占位；`Environment.vue` 文案“数据来源：模拟/节点遥测”；`Playback.vue` 事件片段区域为占位。N6-C/D 需要明确区分真实数据与演示数据，正式链路不得用 mock 冒充实时数据。

---

## 6. 已有能力清单

### 可直接复用

- 固件三节点 N5 网络：独立网络任务、16 帧 Ring、drop-newest、SNTP、MQTT QoS0 telemetry/QoS1 retain status/LWT、热点/ Broker 恢复；三节点 30 分钟并发与字段隔离已实板验证。
- N5 三节点 GN 配置、主机测试、正式固件归档与证据索引。
- 后端 MQTT `pet/#` 订阅/分发、三节点入库、按 owner_id 数据隔离、`sensor_nodes` 注册/查询、`telemetry/latest`（支持 `node_id`）、`telemetry/series`（支持 `node_id`、`hours`）、离线状态监控（30s 阈值）、事件/告警/设置/自动规则。
- 后端认证 `/api/auth/login`、Bearer Token、WebSocket `/ws/events` 基础设施（按用户连接管理）。
- 前端 Vue 3/Vite/ECharts 基础布局、路由、已有环境页、事件/告警/设备/猫档案/回放页面（作为既有功能保留，避免整体 UI 重构）。

### 需要修改/新增

- 前端登录/Token 注入、401/网络错误处理；去除或显式切换 mock fallback。
- 新增/改造三节点传感器页面或 Dashboard/Environment 组件：节点列表+在线状态+最新值+更新时间+历史曲线。
- 前端调用 `/api/sensor-nodes` 及按 `node_id` 的 latest/series；补齐 PIR、光照、SF1 原始 mV 及未标定说明；隐藏/标注模拟重量；不要展示“烟雾报警”误导或未经标定的烟感浓度。
- 后端新增必要测试（重复/乱序/时间戳回退/节点注册/字段隔离/离线恢复/三节点最新历史）；如需前端任意时间范围查询，再评估扩展 `from_ts_ms/to_ts_ms`；如需低延迟，再扩展遥测 WebSocket 广播（可先轮询）。
- 文档与契约同步：`docs/contracts/api.md` 补充 `node_id`/可选 `hours` 参数与前端认证约定；`mqtt_topics.md` 已有 N5 补充，可补前端展示语义；新增 N6 测试/验收文档。

### 暂时可保留（非阻塞，需明确记录）

- 后端未做板型字段白名单、Topic 节点段不交叉校验、缺失 `node_id` 默认 `bowls-01`（依赖受信固件/LAN）。
- MQTT 明文无认证无语义用于演示环境。
- 断线缓存帧 `ts_ms` 使用发布时刻；SNTP 首同步前省略 `ts_ms`。
- `smoke_mv >=1500mV` 既有后端告警阈值策略；`smoke_alarm` 不由固件设置。
- N5-H 蜂鸣器重复触发限制/SDK PWM group 问题（N5-H 已文档化，N6 不修改）。
- `bowls-01` 旧称重测试数据与 `SIMULATED` 重量数据仅作历史数据；N6 页面不得把它当作三块 BearPi 的真实重量。
- 前端视频/HLS/回放占位功能不在本次三传感器链路重点。

---

## 7. 尚存问题和风险

| 编号 | 问题/风险 | 影响 | 分类/建议 |
|---|---|---|---|
| G1 | 前端 API 无 Bearer Token/登录，所有请求 401 后回退 mock | 当前页面无法展示真实三节点数据/在线状态 | **N6-C 阻塞项（前端范围内）**；N6-B 后端口径验证不阻塞 |
| G2 | 前端无 `/api/sensor-nodes` 调用，无节点在线状态/节点列表 | 不能展示三设备在线离线 | N6-C 必做 |
| G3 | Dashboard/Environment 调用全局 latest/series 未传 `node_id` | 最新记录可能取到别的节点，图表混合多节点 | N6-C 必做按节点查询 |
| G4 | 前端不显示光照、PIR，无 PIR 人体/热源活动文案 | IA1/IS1 展示不满足目标 | N6-C 必做 |
| G5 | 烟感只显示 mV/“未报警”，缺少未标定 ADC 原始读数声明；未展示 SF1 独立更新时间/在线状态 | 可能被误解为可靠烟雾浓度/报警 | N6-C 必做；后端阈值不改 |
| G6 | 重量卡片/曲线展示模拟重量（mock fallback）且无“模拟数据”标注；Environment mock 可显示 320.5/1250 等 | 违反“模拟重量不冒充真实测量”语义 | N6-C 必做（隐藏或明确模拟标记；不得触发真实低重量告警） |
| G7 | 前端无轮询/WebSocket/重连；后端 WS 不推送 telemetry/节点状态 | 不能实时刷新，断网恢复后页面不更新 | N6-C 至少轮询 + 错误/重连状态；N6-D 联调验证 |
| G8 | `getWithFallback` 掩盖 401/断网/500 为 mock，无错误/离线提示 | 用户无法区分真实数据、空数据和模拟数据 | N6-C/D 必做；正式模式移除/显式控制 mock |
| G9 | 后端 `(node_id, ts_ms)` 只由应用逻辑去重，无数据库唯一约束；旧 ts 插入但 last_seen 不回退；`ingest_sensor_status(online=true)` last_seen 无单调保护；非法 ts 异常被回滚丢弃；无未来/负值校验 | 异常消息边界需测试；可能数据缺口/状态回退 | N6-B 测试并记录；必要时 small fix（不改变阈值） |
| G10 | Topic 节点段与 payload `node_id` 未交叉校验；缺失 node_id 默认 `bowls-01` | 受信 LAN 下实际固件正常；伪造/误配客户端可能串节点 | N6-B 边界测试/后续硬化；当前记录为设计限制 |
| G11 | `GET /api/telemetry/series` 仅支持 `hours`（1–720），无 `from_ts_ms/to_ts_ms`/limit；返回可能很大（三节点 1Hz 数小时） | 历史页面灵活性和性能受限 | N6-C 可按 `hours` 实现；若需求不满足在 N6-B/ C 评估加参数/降采样 |
| G12 | 前端无自动化测试，只有 lint/build 脚本 | 回归依赖手工/接口测试 | N6-C/E 增加可行前端检查与验收脚本或明确手工矩阵 |
| G13 | env-01 名称/位置为空（DB 当前），三节点未自动 seed 仅手动注册；新库需注册 | 前端需要健壮显示缺失名称/未知节点 | N6-B 验证节点注册/补充必要 seed 或测试夹具；N6-C UI 空值兜底 |
| G14 | 后端烟雾阈值 1500mV 是未标定启发式；若以后 MQ-2 读数升高仍可能触发 critical 告警 | 语义风险但当前 60–70mV 不触发 | 文档/展示明确；N6-A 不改阈值 |
| G15 | MQTT 明文无认证/无 TLS；断线缓存 `ts_ms` 发布时刻；SNTP 无运行期再同步 | 演示 LAN 可接受；长期/安全不满足生产 | 记录为已知边界，N6 不引入生产安全承诺 |

**不存在阻塞 N6-A 数据链路确认的问题**：三块设备→Topic→后端→SQLite 的节点身份、字段、入库和最新数据均已确认；当前主要阻塞在 N6-C 的前端接入层，而不是底层协议或节点身份。

---

## 8. 前后端字段映射表

| 业务数据 | 固件字段/来源 | MQTT Telemetry JSON | 后端 DB 列 | 后端 API 字段 | 当前前端展示 | N6-C 目标 |
|---|---|---|---|---|---|---|
| 节点身份 | `N4_BOARD_NODE_ID` | `node_id` | `sensor_nodes.node_id` / `sensor_readings.node_id` | `node_id`（`SensorNodeOut`/`TelemetryOut`） | 未按节点区分；mock 只有 `bowls-01` | 三节点固定卡片/选择器，`env-01`/`pir-01`/`smoke-01` |
| 时间戳 | N4 帧 `ts_ms` + SNTP（未同步省略） | `ts_ms`（可选） | `sensor_readings.ts_ms` | `ts_ms` | `formatTime`（Dashboard/Environment）；无数据新鲜度警告 | 显示“最新更新时间”/过期提示；注意缓存帧发布时时间限制 |
| 温度 | SHT30 | `temp_c` | `temp_c` | `temp_c` | Dashboard/Environment 显示（但取全局/混合 latest） | IA1 卡片与曲线按 `node_id=env-01` |
| 湿度 | SHT30 | `humidity` | `humidity` | `humidity` | 同上 | IA1 卡片与曲线按 `node_id=env-01` |
| 光照 | BH1750 | `illuminance` | `illuminance` | `illuminance` | **未展示** | IA1 卡片/曲线显示 lux |
| PIR 活动 | E53-IS1 GPIO10 | `pir_motion` bool | `pir_motion` | `pir_motion` | **未展示** | IS1 显示状态“人体/热源活动”/“未检测到活动”；不得用“猫在场”；最近活动时间需从 series 或后端扩展获得 |
| MQ-2 原始 ADC | E53-SF1 ADC Channel 5 | `smoke_mv` 整数 mV | `smoke_mv` | `smoke_mv` | Environment 显示“烟感读数 mV / 未报警/烟雾报警”；无声明 | SF1 卡片显示原始 mV + 固定声明“未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。”；不要把它作浓度 |
| 烟雾报警标志 | 固件永不发送 | 无 `smoke_alarm` 字段 | `smoke_alarm` 可空（后端可能由其他客户端/阈值生成） | `smoke_alarm` | 使用 `smoke_alarm` 显示“烟雾报警/未报警” | 不要在 N6 三节点页面把 ADC 原始 mV 标为“已报警/安全”；可显示“设备侧报警字段：未上报/不适用”，不得伪造 |
| 食盆重量 | N4 模拟称重（`SIMULATED`），N5 不发送 | 固定 `null` | `food_g` 可空（历史测试数据有值） | `food_g` | Dashboard/Environment 重量卡片/曲线；mock fallback 显示模拟值 320.5 等 | 正式传感器页隐藏重量或明确“模拟数据（不作真实测量）”；不展示真实低重量告警；不用 mock 冒充 |
| 水盆重量 | 同上 | 固定 `null` | `water_g` 可空 | `water_g` | 同上（mock 1250 等） | 同上 |
| 采样模式 | 固定 normal | `sampling_mode` | `sampling_mode` | `sampling_mode` | 未展示 | 可显示 1Hz/normal；不需新增页 |
| 在线状态 | N5 status/LWT | `online`（status JSON） | `sensor_nodes.online`、`last_seen_ts_ms` | `SensorNodeOut.online`/`last_seen_ts_ms` | **未调用、未展示** | 每设备在线/离线徽标 + 最近上报；离线显示明确状态 |
| 序号/运行时间/蜂鸣器 | `seq`/`uptime_ms`/`beep_off` 仅串口 | 不发送 | 不存储 | 不可查 | 不展示 | 不需要前端展示；蜂鸣器状态仅设备/测试日志，不进入传感器页面 |
| 离线告警 | N5 status offline / 后端 monitor | `online:false` / 无上报 | `alerts`（`title=传感器离线`） | `/api/alerts` | Events 页面可显示 mock/真实告警（无 token 时 mock） | N6-C 登录后可显示真实离线告警；N6-D 联调验证状态与告警不误导 |

---

## 9. N6-B 至 N6-E 任务分解

### N6-B：三板数据接入与后端验证

**目标**：在不改固件网络协议/阈值的前提下，验证三节点链路、归属、字段隔离、最新/历史查询、离线与异常记录。

**建议工作**：
1. 以只读运行库和/或隔离测试库确认 `demo` 用户下 `env-01`、`pir-01`、`smoke-01` 节点归属、在线状态和最新读数；记录当前 `env-01`/`pir-01` 离线与 `smoke-01` 在线的状态。
2. 新增后端测试 `backend/tests/test_n6_sensor_pipeline.py`（建议名）复用现有 FastAPI TestClient/隔离 DB fixture，覆盖：
   - 三节点通过 MQTT dispatch 入库：字段隔离、owner_id 归属；
   - `/api/telemetry/latest?node_id=...` 各节点返回正确字段；无 `node_id` 时只代表全局最新，不当作单节点；
   - `/api/telemetry/series?node_id=...&hours=...` 按节点/时间范围返回升序数据；
   - 节点在线/离线：status online/offline、超时 monitor 告警、恢复后在线；
   - 重复 `(node_id,ts_ms)` 幂等、旧时间戳不回退 `last_seen`、缺失 `ts_ms` 服务器回退；
   - 边界：非法 `ts_ms`、未来/负时间、Topic 与 payload `node_id` 不一致/缺失 `node_id` 的现有行为（明确记录现状，不擅自改阈值）。
3. 连续入库验证：可在三块 BearPi 接入时按既有 N5-D2 方式采集/核对（由用户另行授权实板操作），或在隔离测试中模拟三节点连续投递；统计每条节点行数、最新时间、字段 null 隔离、无烟雾告警（`smoke_mv` 低值）、无模拟重量低重量告警。
4. 如验证发现 `ingest_sensor_status(online=true)` 单调性或非法 `ts_ms` 处理确实影响 N6 验收，单独记录并在获得授权后做最小修复（不修改阈值/告警策略）；否则作为已知限制进入 N6-C。
5. 文档记录 N6-B 测试命令、实际数量、结果、数据库只读证据和未覆盖项；不修改前端。

**预计修改文件**：
- 新增 `backend/tests/test_n6_sensor_pipeline.py`（主要新增测试）；
- 可选（仅如确认必要且获授权）：`backend/app/services/ingest.py`（状态 last_seen 单调保护/异常时间处理）或 `backend/app/routers/telemetry.py`（如需 `from_ts_ms/to_ts_ms`）；默认优先不加生产修改。
- 新增/更新 `docs/experiments/n6-b-backend-validation-report.md`。
- 不修改固件、N5 阈值、MQTT 协议、数据库结构（除非另行授权）。

### N6-C：前端实时展示

**目标**：登录后可展示三块 BearPi 设备的真实数据、在线状态、最新更新时间及合理历史曲线；正确处理加载/失败/空数据/断网；不把模拟重量或未标定 ADC 冒充真实结论。

**建议工作**：
1. **认证接入**：在 `frontend/src/api/client.js` 增加 token 读取/注入、401 处理；新增登录界面（可复用 `/api/auth/login`，demo 用户仅用于本地演示时明确标识）或开发用 token 配置；正式模式不再无条件回退 mock，mock 仅显式演示开关启用。
2. **API 封装扩展**：新增 `getSensorNodes()`、`getLatestTelemetry(nodeId)`、`getTelemetrySeries(nodeId, hours)`（现有 API 已支持 `node_id`、`hours`），错误抛出供页面显示“后端未连接/加载失败”；按取消/竞态保护轮询请求。
3. **三节点展示**：复用/改造 `Dashboard.vue` 或新增 `views/Sensors.vue`（以及可选 `components/SensorCard.vue`）展示：
   - IA1 `env-01`：温度、湿度、光照 lux、最新更新时间、在线/离线；
   - IS1 `pir-01`：PIR 状态文案“人体/热源活动”/“未检测到活动”（禁止“猫在场”）、最近活动时间（可从 `series` 最近 `pir_motion=true` 计算，或 N6-B 如需要新增轻量查询）、在线状态、最新更新时间；
   - SF1 `smoke-01`：原始 ADC mV + 固定声明“未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。”、最新更新时间、在线状态；不把 `smoke_alarm` 缺失/阈值电压渲染为可靠安全结论。
   - 三节点名称/位置从 `/api/sensor-nodes` 获取，缺失名称（当前 `env-01` name/location 为 null）用节点 ID/“未配置名称”兜底。
4. **实时刷新与历史**：使用 2–5s 可配置轮询（或扩展 WS；建议 N6-C 先轮询降低后端改动），页面卸载时清理计时器；`Environment.vue` 增加节点选择器/分节点序列，展示 IA1 温湿度/光照曲线、SF1 原始 mV 曲线（可显示为原始 ADC 曲线）、IS1 活动时间线/状态；避免把不同节点序列混合。
5. **模拟重量处理**：隐藏 Dashboard/Environment 的食盆/水盆重量卡片与曲线，或明确标注“模拟数据（非真实称重）”；不得触发/展示真实低重量告警；mock 数据仅演示模式，不与真实数据混用。
6. **状态/错误处理**：加载中、空数据（无记录/节点未注册）、后端不可达、401/Token 过期、节点离线/数据过期（`last_seen_ts_ms` 超过阈值或前端轮询超时）分别显示明确状态和重试按钮；不使用 mock 静默掩盖错误。
7. **样式与兼容**：沿用现有 `styles.css` 与 `<RouterLink>`/布局风格，避免整体 UI 重构；`format.js` 增补 PIR/烟感/节点状态中文文案辅助函数。

**预计修改文件**：
- 前端核心：`frontend/src/api/client.js`、`frontend/src/App.vue`（登录/连接状态入口）、可选新增 `frontend/src/views/Login.vue` 与 `frontend/src/router/index.js`（登录路由）、`frontend/src/mock/data.js`（仅演示用途/可能从正式 fallback 移除）。
- 页面/组件：`frontend/src/views/Dashboard.vue`、`frontend/src/views/Environment.vue`（核心修改）；可选新增 `frontend/src/views/Sensors.vue`/`frontend/src/components/SensorCard.vue`（或按现有页面结构就近实现）；`frontend/src/utils/format.js`。
- 如需后端支持任意历史范围/最后活动时间：评估改动 `backend/app/routers/telemetry.py`（加 `from_ts_ms/to_ts_ms` 或专门 latest/pir 活动查询）或 `backend/app/services/ingest.py`（仅在有明确需求时）。
- 不修改固件、MQTT、阈值。

### N6-D：异常与恢复联调

**目标**：验证单设备断网、三板并发、Mosquitto 重启、后端重启、前端刷新/重新连接与恢复后的数据展示/在线状态，确认异常不造成错误数据/误导告警。

**建议工作/顺序**：
1. **三板并发前端验收**：三块 BearPi 在线时，在已登录前端检查三个卡片/曲线 1Hz 更新、在线状态、时间戳与后端 API/DB 一致；记录每个节点最新值、更新时间、无跨节点字段、无模拟值冒充。
2. **单设备断网**：断开目标板网络（按用户操作/授权），观察前端节点状态从在线上报超时变为离线、其他两节点数据不受影响、离线告警出现且不把旧数据作为实时数据；恢复后前端自动/手动刷新回在线、历史数据不混淆。
3. **Mosquitto 重启 / 后端重启**：重启 Mosquitto（`docker restart purrwatch-mosquitto`）与后端容器，前端应显示连接错误/加载失败/重试状态，恢复后轮询重新获得真实数据；前端刷新页面也能恢复；不展示 mock 当作真实；验证节点离线/恢复告警行为与旧数据不串扰。
4. **前端刷新/重新连接**：刷新浏览器后 token 保持/重新登录流程、轮询重新建立、历史曲线重新加载；WebSocket 如接入需验证 token/断开重连（若 N6-C 保持轮询，则验证轮询定时器清理与重连）。
5. **异常数据展示**：后端不可达/401/空序列/节点未注册时，前端显示明确错误/空态而非 mock；`smoke_alarm` 空值和 `smoke_mv` 低值不显示成“烟雾报警/安全浓度”；离线节点的陈旧数值带“离线/已过期”标记。

**预计修改文件**：
- 主要前端/Auth/轮询重连稳定化：`frontend/src/api/client.js`、相关 `views/*.vue`、可能 `App.vue`（全局连接/401 状态）；如 N6-C 选择轮询则此阶段一般不再大改后端。
- 后端测试（如需）：新增 `backend/tests/test_n6_fault_recovery.py`（状态超时、恢复、重复/乱序/离线告警、WebSocket 用户隔离/重连）或补现有测试；仅在确认需要时修改 `backend/app/services/ingest.py`/`monitor.py`/`ws_manager.py`（不修改阈值/告警策略）。
- 文档/证据：新增 `docs/experiments/n6-d-fault-recovery-report.md` 及日志证据索引（临时日志不入库）。
- 不修改固件、MQTT、蜂鸣器或实板配置；实板断网/重启操作遵守用户授权与安全边界。

### N6-E：最终回归与交付

**目标**：完成固件/后端/前端全链路回归、证据整理、文档更新、Git 状态检查和统一 PR 准备。

**建议工作**：
1. 回归：固件主机测试（N4/N5-B/C/D/ N5-H）及必要构建核验（不重烧）；后端全量 pytest（隔离临时 DB，实际数量）；前端 `npm run lint`、`npm run build`、页面/接口手工或自动化验收；N6-B/C/D 测试证据汇总。
2. 文档：更新 `docs/contracts/api.md`（TelemetryOut 可选 `node_id`/`hours`、前端认证说明）、`docs/contracts/mqtt_topics.md`（如补充展示语义/限制）、N5/N6 交付说明、N6 最终验收报告与证据索引；明确已知限制（MQTT 明文、缓存帧时间戳、LWT 未独立实测、N5-H 蜂鸣器重复触发限制、后端阈值语义等）。
3. Git：只读审查变更文件清单/敏感文件/构建产物/凭据、`git diff --check`；不得擅自执行 add/commit/push/PR，需用户单独授权；排除临时日志、数据库、`purrwatch_config.h`、`.fwpkg`、无用产物；保留 N5-G/N5-H 报告归属。
4. 交付：整理推荐提交分组与 PR 描述（不创建/合并 PR），等待用户审阅。

**预计修改文件**：
- 文档：`docs/contracts/api.md`、`docs/contracts/mqtt_topics.md`（按需）、新增 `docs/experiments/n6-b-*.md`、`n6-c-*.md`、`n6-d-*.md`、`n6-e-*.md`/最终报告与证据索引。
- 测试/前端构建产物仅作为脚本/测试提交（不提交 build 目录、截图或临时日志）；`frontend/package.json` 仅在确有需要增加测试/脚本时变更。
- 不修改已验收固件/驱动/后端阈值；不操作 main/PR。

---

## 10. 各阶段验收标准

### N6-B 验收标准
- `env-01`、`pir-01`、`smoke-01` 均归属 `demo`（owner_id=1），节点在线/离线状态与数据库/API 一致。
- 三节点遥测分别只写入本板字段：env-01 仅 `temp_c/humidity/illuminance`；pir-01 仅 `pir_motion`；smoke-01 仅 `smoke_mv`；三节点 `food_g/water_g` 均为 NULL；`smoke_alarm` 不由 SF1 固件产生，无烟雾相关误告警。
- `/api/telemetry/latest?node_id=<node>` 返回对应节点最新记录；`/api/telemetry/series?node_id=<node>&hours=` 按时间升序返回指定节点记录，节点间无混合。
- 重复/乱序/缺失 `ts_ms`/状态恢复测试通过或现有边界被明确记录；离线超时/恢复告警可验证。
- 后端全量 pytest 无新增失败；隔离测试不污染生产数据库；形成测试报告与只读证据。

### N6-C 验收标准
- 用户可登录或正确携带有效 Token；API 401/网络错误不再静默回退 mock，页面显示真实错误/重试状态。
- 页面同时展示三节点（`env-01`、`pir-01`、`smoke-01`）的在线/离线状态、最新数据、最新更新时间；名称/位置缺失有兜底。
- IA1 显示温度、湿度、光照；IS1 显示 PIR 状态及“人体/热源活动”文案（无“猫在场”）；SF1 显示原始 ADC mV 且包含完整声明“未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。”。
- 历史视图按节点筛选/展示（至少 IA1 温湿度/光照和 SF1 原始 mV；IS1 活动状态/最近活动时间），不把跨节点序列混合。
- 食盆/水盆重量组件隐藏或明确标注模拟数据，不冒充真实测量、不触发真实低重量告警；mock 仅显式演示模式。
- 加载、空数据、后端/网络失败、节点离线/数据过期均有明确 UI 处理；前端 lint/build 通过，关键页面人工/自动化验收记录留存。

### N6-D 验收标准
- 三板并发在线时前端三节点数据与后端/DB 一致并持续刷新；
- 单设备断网后仅该节点离线/陈旧标记，其他节点正常；恢复后自动/刷新恢复；离线告警可追溯、不产生错误数据；
- Mosquitto 重启、后端重启、浏览器刷新后前端状态/错误提示正确，恢复后重新加载真实数据；不把 mock 数据当真实数据；
- 前端与后端/WS（如有）按用户隔离、无跨节点/跨用户串扰；异常/恢复证据完整记录。

### N6-E 验收标准
- 固件/后端/前端/联调回归全部执行且结果、数量、失败/跳过原因完整记录；无删除/跳过原有测试；
- 文档与契约、限制说明、证据索引完整；无凭据/配置/数据库/临时日志进入提交；
- Git diff 只读审查通过，推荐提交/PR 内容清晰；最终状态与阻塞项明确；未授权不执行 Git 写操作。

---

## 11. 预计需要修改的文件清单

> 以下为 N6-B 至 N6-E 预计范围；N6-A 仅创建本报告，不修改以下任何文件。

### N6-B
- `backend/tests/test_n6_sensor_pipeline.py`（新增）
- `docs/experiments/n6-b-backend-validation-report.md`（新增）
- 可选（仅在测试发现必须修复且另行授权时）：`backend/app/services/ingest.py`、`backend/app/routers/telemetry.py`
- 不改固件、阈值、MQTT、数据库结构、前端业务代码。

### N6-C
- `frontend/src/api/client.js`（认证/token/错误处理、sensor-nodes/latest/series 封装、移除或显式控制 mock fallback）
- `frontend/src/App.vue`（登录/连接状态入口，可选）
- `frontend/src/router/index.js`（如新增登录路由）
- 新增 `frontend/src/views/Login.vue`（或等价登录/token 入口）
- `frontend/src/views/Dashboard.vue`
- `frontend/src/views/Environment.vue`
- 可选新增 `frontend/src/views/Sensors.vue`、`frontend/src/components/SensorCard.vue`（三节点展示组件）
- `frontend/src/utils/format.js`
- `frontend/src/mock/data.js`（仅演示开关/隔离，防止真实页面回退）
- 可选（如确认需要时间范围/最近活动查询）：`backend/app/routers/telemetry.py` 或相关后端测试
- 不改固件、MQTT、阈值、数据库。

### N6-D
- `frontend/src/api/client.js`、`frontend/src/views/*.vue`、`frontend/src/App.vue`（轮询/重连/错误态稳定化；按 N6-C 实现）
- `backend/tests/test_n6_fault_recovery.py`（新增，或扩展 N6-B 测试）
- 可选（仅确认必要时）：`backend/app/services/ingest.py`、`backend/app/services/monitor.py`、`backend/app/ws_manager.py`（不修改阈值/告警策略）
- `docs/experiments/n6-d-fault-recovery-report.md`（新增）及证据索引
- 不涉及固件/驱动/硬件重烧。

### N6-E
- `docs/contracts/api.md`、`docs/contracts/mqtt_topics.md`（按实际变更同步）
- `docs/experiments/n6-b-*.md`、`n6-c-*.md`、`n6-d-*.md`、`n6-e-final-report.md`（新增/整理）
- `frontend/package.json`（仅当加入前端自动化测试/脚本时）
- 新增前端测试文件（如引入测试框架，按实际工具链确认）
- 不修改已推送的 N5 文件，不修改 main/PR，不提交 build/日志/数据库/配置。

---

## 12. 是否具备进入 N6-B 的条件

**结论：具备进入 N6-B 的条件，但存在非阻塞缺口，最终状态 `N6_A_READY_WITH_GAPS`。**

- **可以直接复用**：
  - 固件 N5 网络、三节点 Topic/字段隔离、Ring/重连/SNTP 逻辑；
  - 后端 MQTT 订阅/入库、`sensor_nodes` 注册归属、`telemetry/latest`（可选 `node_id`）、`telemetry/series`（可选 `node_id`/`hours`）、离线监控与告警、认证；
  - 前端 Vue/ECharts 页面骨架和现有路由/样式。
- **必须在后续修改**：
  - N6-C 前端登录/Token 与真实 API 接入、移除静默 mock fallback、新增三节点展示/在线状态/字段文案/历史/错误处理/模拟重量处理；
  - N6-C 前端逐节点 latest/series 调用，避免全局混合；
  - N6-B 补充后端回归测试覆盖三板连续入库/归属/隔离/最新/历史/离线/重复乱序/时间戳回退；必要时最小化修复确认的后端边界（不改阈值）；
  - N6-D 前端轮询/断网恢复/错误状态和全链路故障联调；
  - N6-E 文档/契约更新与最终回归评审。
- **当前阻塞项**：无底层数据链路/节点身份阻塞；**N6-C 前端认证与真实数据接入是后续前端展示的阻塞项**，不影响先开展 N6-B 后端验证。
- **可暂时保留**：MQTT 明文无认证/TLS（演示 LAN）、缓存帧发布时间戳、SNTP 首次同步前省略 ts_ms、后端 1500mV 既有烟雾阈值策略、N5-H PWM group 限制、`bowls-01` 旧称重历史数据、视频/回放占位功能。

**建议下一步**：由用户审阅本报告并授权 **N6-B**；N6-B 完成后先验证后端链路和测试证据，再授权 N6-C 前端改造；在 N6-C 完成前不得宣称前端已能展示三块设备真实实时数据与在线状态。
