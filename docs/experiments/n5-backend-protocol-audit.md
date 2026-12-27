# N5-EF 后端协议与告警只读审查报告

## 1. 审查范围与原则

- 审查对象：PurrWatch 后端 MQTT 分发、传感器遥测/状态入库、离线监控、告警与规则引擎；固件 N5 一帧数据的实际输出作为对照证据。
- 审查方式：只读阅读源码 + 在隔离 SQLite 临时库上运行后端测试与新增 N5 协议回归测试。**未修改后端生产代码、默认设置或告警阈值，未伪造数据。**
- 关键文件：
  - `backend/app/mqtt_client.py`：MQTT 连接、`pet/#` 订阅、`topic -> ingest` 分发。
  - `backend/app/services/ingest.py`：`ingest_telemetry`、`_handle_smoke_alarm`、`ingest_sensor_status`。
  - `backend/app/services/monitor.py`：`check_offline_sensor_nodes`、`run_offline_checks`。
  - `backend/app/services/settings_manager.py`：默认阈值。
  - `backend/app/routers/sensor_nodes.py`：节点注册/归属/查询。
  - `docs/contracts/mqtt_topics.md`、`docs/contracts/db_schema.md`、`docs/contracts/api.md`：既有协议与接口契约。
- 对照固件：`firmware/bearpi-hm-nano2/include/n5_payload.h`、`src/n5_payload.c`、`src/n5_net.c`、`src/n5_identity.c`。

## 2. 逐项审查结论

| # | 审查项 | 结论 | 说明与证据 | 分类 |
|---|---|---|---|---|
| 1 | MQTT Topic 与 Node ID 解析 | 能正确路由 `pet/sensor/{node}/telemetry` 与 `/status` | `mqtt_client._dispatch()` 用 `startswith("pet/sensor/")` + `endswith("/telemetry")` / `"/status"` 识别；`ingest_telemetry()`/`ingest_sensor_status()` 使用 payload 内 `node_id` 查 `SensorNode`；未知/未归属节点返回 `None`，不落库。**注意：Topic 中的 `{node}` 段未与 payload `node_id` 做一致性校验。** | 当前设计限制（LAN 内受信 Broker，依赖固件保证一致；建议后续硬化） |
| 2 | 三种节点注册、归属与在线状态 | 通过 | 节点经 `/api/sensor-nodes` 创建时归属当前登录用户、初始 `online=false`；消息入库只按已存在且 `owner_id` 非空的节点写入。D2 实测 `env-01`、`pir-01`、`smoke-01` 均 `owner_id=1`（demo）且在线。 | 无缺陷 |
| 3 | IA1 温湿度、光照字段映射 | 通过 | `temp_c`、`humidity`、`illuminance` 直接映射为可空列；N5 固件只发送 `valid=1 && source=HARDWARE` 且有限浮点值。D2 30 分钟 1800 条均有效，范围 23.5–26.04℃ / 41.42–48.39% / 640.8–696.7 lux，其他传感器字段为 NULL。 | 无缺陷 |
| 4 | IS1 PIR 字段映射 | 通过（语义边界明确） | `pir_motion` 仅接受 JSON bool 或数值 0/1，其余置 `None`；`n5_payload.c` 仅由 `PW_PIR_STATE_MOTION` 输出 `true`，且注释与固件日志明确 PIR 仅代表人体/热源活动，**不代表猫识别或猫在场**。D1 触发捕获 `MOTION` 4 次/`true` 4 次；D2 30 分钟 1800 条全部 `false` 且无非法值。 | 无缺陷 |
| 5 | SF1 MQ-2 原始 ADC 字段映射 | 通过（保留既有后端阈值策略） | 固件仅输出整数 `smoke_mv`（原始 ADC 毫伏值，66–72 mV），从不发送 `smoke_alarm`、`ppm` 或 `beep`；后端 `ingest_telemetry()` 只接受有限非布尔数值并保留 1 位小数，非法值落为 `None`。默认 `smoke_mv_threshold=1500.0` 远高于当前基线；D2 无任何“烟雾”相关告警。 | 无缺陷；阈值含义见第 9 项（设计限制/文档说明） |
| 6 | 无效字段、null 与缺失字段处理 | 基本通过 | 缺失可空字段保持 `None`，不沿用旧值；`pir_motion`/`smoke_alarm` 对非 bool、非 0/1 输入降级为 `None`；`smoke_mv` 非数值/NaN/Inf 降级为 `None`；未知 JSON 字段被忽略。**限制**：`food_g`/`water_g` 未做数值/来源校验（见第 8 项）。 | 无缺陷；权重来源为当前设计限制 |
| 7 | `ts_ms` 缺失时的服务器时间回退 | 通过（有健壮性边界） | `ingest_telemetry()`：`ts_ms = int(payload.get("ts_ms") or now)`；缺失、`null`、0 时使用服务器当前时间；`ingest_sensor_status()` 同样回退 `_now_ms()`。固件在 SNTP 未同步时**省略 `ts_ms`**（D1 SF1 启动 seq=1–3 日志可证），不把启动时钟伪装成 Unix 时间；后端回退到接收时间。**边界**：非数值 `ts_ms` 会抛异常并被 `_dispatch` 静默回滚丢弃；负值未做范围校验。 | 无实际缺陷；健壮性为设计限制 |
| 8 | 模拟重量是否可能触发低重量告警 | N5 路径不会；依赖固件显式发送 null | `n5_payload.c` 故意忽略 `food_meta`/`water_meta`，JSON 固定 `"food_g":null,"water_g":null`；`ingest_telemetry()` 只有在 `food_g is not None and food_g < food_low_g`（默认 80g）或 `water_g < water_low_g`（默认 150g）时才产生“食盆/水盆重量偏低”告警。D2 三节点所有记录权重均为 NULL，未产生低重量告警；新增测试验证 null 不告警、显式 79.9/149.9 才告警。**限制**：协议无 `source=SIMULATED` 字段，后端无法识别其他客户端伪造的数值权重。 | 无实际缺陷；来源标记缺失为设计限制 |
| 9 | SF1 原始 `smoke_mv` 是否可能错误触发烟雾告警 | 当前实测不会；后端保留既有电压阈值策略 | `_handle_smoke_alarm()` 触发条件为 `smoke_alarm is True` **或** `smoke_mv >= smoke_mv_threshold`（默认 1500 mV，用户可配）；命中后生成 critical“烟雾异常”告警及 `anomaly_smoke` 事件（关联用户首路摄像头）。SF1 固件从不设置 `smoke_alarm`，当前 66–72 mV 远低于 1500 mV；D2 烟雾相关告警为 0。**该阈值是未标定 ADC 电压的启发式，不是 PPM/浓度换算**；后端契约 `docs/contracts/mqtt_topics.md` 与测试 `test_smoke_sensor.py` 已明确此行为，本阶段按约束不修改阈值/策略。 | 当前设计限制（仅文档说明，不改后端） |
| 10 | MQTT 重连期间离线告警与恢复逻辑 | 通过 | 遥测在线时置 `node.online=True` 并以较大 `last_seen_ts_ms` 更新；`status online=false` 时仅当 `was_online` 为真产生一次“传感器离线”告警；`monitor.check_offline_sensor_nodes()` 超过 `offline_threshold_s`（默认 30s）置离线并告警，已离线不重复告警；随后 `status online=true` 或任意遥测可将节点恢复在线并刷新 `last_seen`。D2 热点/Mosquitto 测试中产生的 6 条离线告警均属预期，恢复后节点在线且无告警抑制。**限制**：`ingest_sensor_status(online=true)` 直接赋值 `last_seen_ts_ms=ts_ms`（无单调保护）；LWT 未在 N5-D 固件上独立实测。 | 无实际缺陷；单调性/LWT 为限制与未验证项 |
| 11 | 三节点间数据串扰或归属错误 | 未发现 | 三块板 Topic、Client ID、Node ID 各自独立；后端按 payload `node_id` 找节点并取其 `owner_id`；D2 30 分钟三节点各入库 1800 条，`env-01` 仅温湿度/光照、`pir-01` 仅 PIR、`smoke-01` 仅 `smoke_mv`，跨板/重量字段非空计数均为 0；串口无跨板日志。 | 无缺陷 |

## 3. 问题分类汇总

### 3.1 实际缺陷

- **未发现会阻塞 N5 联网交付的后端实际缺陷。** 三种 N5 节点的真实数据均可正确接收、归属、隔离和恢复；未修改后端生产代码/阈值。

### 3.2 当前设计限制（不在本阶段修改）

1. **Topic 节点段未与 payload `node_id` 交叉校验**：后端信任 payload `node_id`；缺失时 `ingest_telemetry()` 默认 `bowls-01`（历史兼容）。在受信局域网 Broker 下运行正常，但后续应增加主题/负载一致性校验并移除 N5 场景对默认值的依赖。
2. **权重无来源字段**：`food_g`/`water_g` 的 SIMULATED/HARDWARE 隔离完全由固件 `n5_payload.c` 保证；后端无法区分其他客户端直接发送的数值权重。
3. **`smoke_mv` 阈值告警为既有启发式**：后端可在 `smoke_mv >= smoke_mv_threshold` 时生成 critical“烟雾异常”；该阈值不代表标定浓度，当前 SF1 固件不上报 `smoke_alarm`，仅上报原始 ADC mV。
4. **输入健壮性**：非法 `ts_ms` 类型会回滚丢弃该条消息；`ingest_sensor_status(online=true)` 未做 `last_seen_ts_ms` 单调保护；`food_g`/`water_g` 未做类型校验。
5. **LWT 的 `ts_ms` 为连接建立时生成**（若当时已同步 SNTP），不是断开时刻；后端离线告警 `created_ts_ms` 使用服务器时间，不依赖该字段。

### 3.3 仅需文档说明的事项

- `smoke_mv` 必须表述为“未标定 MQ-2 ADC 毫伏值”，不得表述为烟雾浓度/PPM，也不得宣称已通过烟雾安全认证。
- `pir_motion` 只表示人体/热源活动，不代表猫识别。
- N5 固件 `food_g`/`water_g` 固定为 `null`；真实称重尚未接入。
- N5 固件在 SNTP 未同步时省略 `ts_ms`，由后端使用服务器时间回退。
- 断线缓存帧时间戳限制（见 `n5-network-delivery.md` 与 `n5-ef-final-report.md`）以及 LWT 未独立实测状态。

## 4. 本阶段新增后端回归测试

新增 `backend/tests/test_n5_backend_protocol.py`（仅测试代码，不含生产逻辑修改），覆盖：

1. `_dispatch` 接收三种 N5 节点遥测并正确归属 demo 用户、字段隔离；
2. 未知节点消息被忽略，非法 `pir_motion`/`smoke_mv`/`smoke_alarm` 字段降级为 `NULL`；
3. `ts_ms` 缺失时回退服务器时间，显式 `ts_ms` 保持权威；
4. N5 `food_g`/`water_g` 为 null 时不触发低重量告警；
5. 显式重量边界：80/150g 不告警，79.9/149.9g 触发低重量告警；
6. `smoke_mv` 边界：70、1499.9 mV 不触发烟雾告警，1500.0 mV 按既有策略生成 critical 告警且 `smoke_alarm` 仍为 null；
7. 状态离线告警、超时离线与恢复在线后遥测继续刷新节点状态。

运行结果（隔离临时 SQLite 库、MQTT 禁用）：

- 新增测试文件：`7 passed`；
- 后端全量测试：`89 passed, 1 warning`（唯一 warning 为第三方 Starlette `TestClient` 弃用提示），0 failed / 0 skipped。
