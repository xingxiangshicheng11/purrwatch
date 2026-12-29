# 模拟器与虚拟设备 测试计划

范围：`simulator/` 模块（传感器节点模拟器、虚拟智能设备、虚拟 AI 事件发生器）及其与后台的端到端链路。
协议以 `docs/contracts/mqtt_topics.md`、`docs/contracts/api.md` 为准。

## 1. 环境要求

| 层 | 要求 |
|---|---|
| Broker | Mosquitto，默认 `127.0.0.1:1883`，允许匿名；服务状态 Running |
| 后台 | `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`，启动前设 `PURRWATCH_MQTT_ENABLED=true` |
| 依赖 | `python -m pip install -r backend/requirements.txt`（含 fastapi / httpx / paho-mqtt / pytest） |
| 重连用例 | 需要 `mosquitto.exe`（通过 PATH 或 PURRWATCH_MOSQUITTO_EXE 指定），用例会自起一个独立实例占 18841 端口，不碰系统服务 |

后台启动时自动建表 + 写种子数据，库文件 `data/purrwatch.db` 属可丢弃的测试库。

## 2. 自动化用例

### 2.1 纯函数单元测试（不需要 Broker 和后台）

```powershell
python -m pytest simulator\tests\test_sensor_sim.py simulator\tests\test_virtual_devices.py -q
```

45 项。覆盖遥测报文结构、采样模式切换、指令解析（非法 JSON / 缺字段）、状态映射
（`turn_on` / `set_temperature` / `feed` / `toggle` / 未知指令）、主题拼接。

### 2.2 端到端链路测试（需要 Broker + 后台）

```powershell
python -m pytest simulator\tests\test_e2e_mqtt.py -q
```

8 项，实测 41 秒。环境缺失整组 skip。

| 用例 | 验证点 |
|---|---|
| `test_sensor_telemetry_is_persisted` | 模拟节点发遥测 → 入库 → `/api/telemetry/latest` 字段符合契约 |
| `test_device_online_state_and_offline_alert` | 虚拟设备上线写 `devices.online`；退出转离线并生成“智能设备离线”告警 |
| `test_manual_command_ack_roundtrip` | HTTP 下发指令 → `pending` → MQTT → 执行 → ack → `success`，设备状态刷新 |
| `test_failed_command_creates_alert` | 设备回 `failed` → 指令置 `failed` + “智能设备控制失败”告警 |
| `test_ai_feeding_event_fused_from_zone_and_weight` | AI 进食场景（进区 + 称重下降）→ 融合出 `suspected_eating`，带 `weight_change_g` 和片段路径 |
| `test_ai_forbidden_zone_creates_event_and_alert` | 进入禁区 → `zone_intrusion` 事件 + “进入禁区”告警 |
| `test_ai_multi_cat_records_are_uncertain` | 两只不同 track 同框 → 两条 `identity=uncertain`、`cat_id=null` 的活动记录 |
| `test_ai_anomaly_event_creates_alert` | 异常事件上报 → 入库 + “疑似猫冲突”告警 |

### 2.3 断连重连测试（需要 mosquitto.exe，不需要后台）

```powershell
python -m pytest simulator\tests\test_reconnect.py -q
```

1 项，实测 21 秒。自起独立 Broker（18841）→ 节点按 1Hz 上报 → kill Broker → 等 4 秒 →
重启 Broker → 断言节点自动重连并继续上报；找不到 exe 或端口被占时 skip。

### 2.4 全量

```powershell
python -m pytest simulator\tests -q
```

实测结果见本轮交付说明（禁止用未跑过的数字对外声称）。

## 3. 计划场景覆盖对照

| 场景 | 覆盖方式 | 状态 |
|---|---|---|
| 设备离线 | `backend/tests/test_realtime_pipeline.py::test_device_state_and_offline_timeout`＋`test_e2e_mqtt.py::test_device_online_state_and_offline_alert` | 已覆盖（函数级 + 端到端） |
| 控制失败 | `backend/tests/test_command_timeout.py`＋`test_e2e_mqtt.py::test_failed_command_creates_alert` | 已覆盖 |
| 热点断开 | `test_reconnect.py`（Broker 挂掉→重启→自动重连） | 已覆盖（端到端） |
| 多猫 | `test_e2e_mqtt.py::test_ai_multi_cat_records_are_uncertain`＋后端 `test_event_engine_rules` | 已覆盖（端到端 + 函数级） |
| 遮挡 | 以“进入禁区/长时间停留”代表此类异常：`test_e2e_mqtt.py::test_ai_forbidden_zone_creates_event_and_alert` | 部分覆盖（真正“摄像头被遮挡”无独立事件类型，需 AI 服务支持） |
| 重量波动 | `test_e2e_mqtt.py::test_ai_feeding_event_fused_from_zone_and_weight`＋后端 `test_event_fusion.py` | 已覆盖 |
| 7 天清理 | `backend/tests/test_recordings_clips.py` 的 cleanup 两条 | 已覆盖（函数级） |
| 事件片段 | `backend/tests/test_recordings_clips.py::test_event_clip_available_and_file` | 已覆盖（函数级，真实 ffmpeg 切片未验证） |
| 点击标记跳转 | 见第 4 节 | **未实现**，前端待补 |

## 4. 点击标记跳转：现状与验收清单

代码现状（`frontend/src`）：

- `Playback.vue` 有时间轴标记（`markerPosition`）和时间轴内点选事件，但只在页面内展示详情；
- `Events.vue` 点击事件只在下方展开详情，没有跳转；
- `router/index.js` 的 `/playback` 不接收任何 query 参数（没有 `camera_id` / `date` / `event_id`）。

也就是说：**“在事件列表点一条 → 跳到回放并定位到那一段”这条链路目前不存在**，属前端改动，
需要前端同学做，后端字段已经齐（`clip_path`、`start_ts_ms`、`end_ts_ms`、`camera_id`）。

前端改完后按下面清单验收（手工，每步留一张截图作证据）：

1. 事件列表点一条进食事件 → 跳到 `/playback`，摄像头自动切到该事件 `camera_id`，日期自动切到事件当天；
2. 时间轴标记落在事件 `start_ts_ms` 对应位置（按当日 0 点比例计算），误差不超过 ±1 分钟；
3. 详情区显示该事件类型、开始/结束时间、`weight_change_g`（为 `null` 时显示 `-`）；
4. 有 `clip_path` 的事件能播放片段；没有片段时给“无片段”提示且不报错；
5. 告警列表的“标记已读”点击后按钮变“已读”，刷新页面仍是已读状态。

## 5. 本轮不覆盖的部分

1. **真实硬件**：本模拟器测试范围不覆盖真实 BearPi 硬件；真实三节点实板验证见 `docs/hardware/n4-board-validation-report.md`、`docs/experiments/n5-network-delivery.md` 与 `docs/experiments/n6-d-integration-recovery-report.md`，无硬件时节点行为用 `sensor_sim.py` 替代。
2. **摄像头与 AI 推理**：`ai-service/` 的检测精度需真实视频源；本轮只保证其 MQTT 报文能被后台正确解析（用 `ai_event_sim.py` 造数据）。
3. **前端交互**：除第 4 节清单外，其余页面属 frontend 范围。
4. **真实 ffmpeg 切片**：片段接口的“文件不存在/存在”两种情况都有测试，但没有真跑录像切片段（依赖媒体目录和录像源）。
