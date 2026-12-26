# PurrWatch N5 网络功能交付说明（N5-B 至 N5-D）

本文档汇总 N5-B Payload/Ring Buffer、N5-C IA1 单板联网、N5-D1 IS1/SF1 单板联网、N5-D2 三板并发实测的架构、协议、字段映射、恢复机制、测试结果与已知限制。证据索引见 [`n5-evidence-index.md`](n5-evidence-index.md)，最终验收报告见 [`n5-ef-final-report.md`](n5-ef-final-report.md)。

## 1. 完成情况

| 阶段 | 内容 | 状态 |
|---|---|---|
| N5-B | 板型无关 Payload 映射、固定容量 Ring Buffer、主机测试（7890 checks） | 通过 |
| N5-C | N5 网络状态任务、策略/退避、IA1（`env-01`）单板实板 330s 联网验收 | 通过 |
| N5-D1 | 共享节点身份/Topic/Client ID、IS1（`pir-01`）与 SF1（`smoke-01`）单板实板验证 | 通过 |
| N5-D2 | 三板并发 30 分钟（每板 1800 条）、热点断线恢复、Mosquitto 重启恢复 | 通过 |
| N5-EF | 后端只读审查、时间戳/LWT 评估、文档整理、全量回归、构建核验、Git 变更审查 | 完成（见最终报告） |

## 2. 网络架构

- **采样与网络解耦**：`EnvSensorTask` 以 1s 周期完成传感器采集、`[N4]` 统一帧构造和日志输出，然后调用 `n5_net_submit_frame(&frame)` 将完整 `pw_sensor_frame_t` 拷贝入 Ring；短互斥区内完成，不等待 Wi-Fi/MQTT。
- **独立网络任务**：`N5NetTask` 负责 `PwNetEnsureWifi()`（扫描/关联/DHCP）、非阻塞 SNTP `PwTimePoll()`、MQTT CONNECT/PUBLISH/PING/重连、10s `status` 心跳和 Ring 消费。
- **状态机**：`WIFI_CONNECTING → MQTT_CONNECTING → ONLINE`；任一步失败或在线期间检测到 Wi-Fi/MQTT 丢失都回到连接流程，并按 `2s→4s→8s→16s→30s` 上限退避。在线期间每 5s 校验 Wi-Fi/DHCP。
- **自建最小 MQTT 客户端**：`pw_mqtt.c` 直接基于 lwIP socket 实现 MQTT 3.1.1 子集（CONNECT/SUBSCRIBE/PUBLISH/PUBACK/PING），不使用会阻塞约 1s 的 SDK `mqtt_al`，不链接 `third_party/paho_mqtt`。
- **源码组织**：
  - `include/n5_payload.h`、`src/n5_payload.c`：板型无关字段过滤与 JSON 序列化。
  - `include/n5_ring.h`、`src/n5_ring.c`：固定容量 16 帧 Ring，drop-newest，无动态内存/无 OS 依赖。
  - `include/n5_policy.h`、`src/n5_policy.c`：退避上限与 32 位回绕安全超时判断。
  - `include/n5_identity.h`、`src/n5_identity.c`：Topic 与 Client ID 构造。
  - `include/n5_net.h`、`src/n5_net.c`：N5 网络任务。
  - `app/purrwatch_node/n1_env_main.c`：在 `N5_NET_ENABLE` 下挂接 `n5_net_start()` 和 `n5_net_submit_frame()`。
  - `app/purrwatch_node/BUILD.gn`：`n5_net=true` 仅允许 `IA1/IS1/SF1`，默认 `n5_net=false`（N4/ALL 保持离线）。

## 3. MQTT Topic 与 Payload 协议

### 3.1 Topic 与 QoS/Retain

| 用途 | Topic | 方向 | QoS / Retain |
|---|---|---|---|
| 遥测 | `pet/sensor/<node>/telemetry` | 节点 → 后端 | QoS0，非保留 |
| 状态/LWT | `pet/sensor/<node>/status` | 节点 → 后端 | QoS1，保留（LWT 同样 QoS1 + retain） |
| 采样命令（历史预留） | `pet/sensor/<node>/cmd/sampling` | 后端 → 节点 | 当前 N5 固件未订阅/未启用 focus 切换 |

### 3.2 Telemetry JSON

三种节点均发送扁平 JSON，公共字段：

```json
{"node_id":"<env-01|pir-01|smoke-01>","ts_ms":1798187022891,"...本板字段...","food_g":null,"water_g":null,"sampling_mode":"normal"}
```

- `ts_ms`：仅在 `PwTimeIsSynced()` 为真时输出；SNTP 尚未同步时**整个字段省略**（例如 SF1 启动日志 seq=1–3 无 `ts_ms`，seq=4 同步后出现），后端回退到服务器接收时间。固件不会用启动时钟伪造 Unix 时间。
- `sampling_mode`：N5 当前固定 `"normal"`，1Hz 采样。
- `food_g`、`water_g`：三种 N5 单板均固定 `null`。N4 软件模拟重量（`SIMULATED`）永不上报。
- 未连接/无效的传感器字段不出现；已连接 HW 字段仅在 `valid=1 && source=HARDWARE` 且值合法时输出。
- 禁止字段：`smoke_alarm`、任何 `ppm`/浓度字段、`beep`、`seq`、`uptime_ms`、猫身份字段均不在 N5 telemetry 中输出。

### 3.3 Status JSON 与 LWT

- 在线心跳（连接成功、之后约每 10s；QoS1 + retain）：
  `{"node_id":"...","ts_ms":...,"online":true}`
- LWT（CONNECT 时设置，QoS1 + retain，topic 为同节点 status）：
  `{"node_id":"...","ts_ms":...,"online":false}`
- 若设置 LWT 时 SNTP 尚未同步，则省略 `ts_ms`；若已同步，`ts_ms` 是**建立连接时**的时间，不是断开时刻。
- 优雅断开调用 `PwMqttDisconnect()` 会发送 MQTT DISCONNECT，从而抑制 LWT。

## 4. 三种板型字段映射

| 板型 | Node ID | 扩展板 / 采集 | Telemetry 传感器字段 | 其他字段 | 说明 |
|---|---|---|---|---|---|
| IA1 | `env-01` | E53-IA1：SHT30 温湿度、BH1750 光照 | `temp_c`（°C）、`humidity`（%RH）、`illuminance`（lux） | `food_g:null`、`water_g:null` | 仅 HARDWARE 有效值；无 PIR/MQ-2 |
| IS1 | `pir-01` | E53-IS1：PIR 数字输入 GPIO10 | `pir_motion`（bool） | `food_g:null`、`water_g:null` | 1=检测到人体/热源活动，0=IDLE；**不是猫识别/猫在场判断** |
| SF1 | `smoke-01` | E53-SF1：MQ-2 ADC Channel 5、蜂鸣器状态 | `smoke_mv`（整数，原始 ADC 毫伏值） | `food_g:null`、`water_g:null` | 仅 `smoke_mv` 原始 mV；**不换算 PPM/浓度，不发送 `smoke_alarm`**；蜂鸣器始终 OFF 且不上报 |

后端映射与告警：`temp_c`/`humidity`/`illuminance`/`pir_motion`/`smoke_mv` 直接写入 `sensor_readings` 对应可空列；`owner_id` 从已注册 `sensor_nodes` 记录取得。`food_g`/`water_g` 为 `NULL` 时不会触发低重量告警。

## 5. Node ID 与 Client ID 规划

| 板型 | Node ID | Client ID 格式 | 实板观测示例（D2） |
|---|---|---|---|
| IA1 | `env-01` | `purrwatch-env-01-<MAC12>` | `purrwatch-env-01-4c0073736cf1` |
| IS1 | `pir-01` | `purrwatch-pir-01-<MAC12>` | `purrwatch-pir-01-8200730e2edf` |
| SF1 | `smoke-01` | `purrwatch-smoke-01-<MAC12>` | `purrwatch-smoke-01-840073f25552` |
| ALL（离线兼容） | `all-01` | 禁止 `n5_net=true` 构建 | 不联网 |

- `<MAC12>` 为 Wi-Fi MAC 6 字节的小写十六进制；`GetDeviceMacAddress()` 不可用时回退 `purrwatch-<node>-n5c` 并打印告警。
- 每个节点的 Topic 与 Client ID 由同一 `N4_BOARD_NODE_ID` 派生，防止三板共用身份；`n4_board_config.h` 固定映射。
- 观察记录：D1 多次 Reset 期间曾观察到 IS1 Client ID 后缀变化；D2 同一轮运行内三节点 Client ID 稳定，热点/ Broker 重连后保持同一 Client ID。若后续出现同节点旧会话未过期导致重复 Client ID 断开，应作为独立问题评估固定 MAC 获取或会话策略。

## 6. Wi-Fi 连接与断线恢复机制

- `PwNetEnsureWifi(SSID, PASSWORD)`：
  1. 若硬件已关联（驱动自动重连）但 `dhcp_is_bound()` 未绑定，会启动/等待 DHCP；失败则 `WifiResetStation()`。
  2. 否则扫描目标 SSID（扫描完成回调即使 0 个网络也释放等待），添加或复用配置、`ConnectTo()`，等待连接回调，关联后执行 DHCP。
  3. 任一步失败/超时执行 `WifiResetStation()`：停止 DHCP、断开并关闭/复位 station（`DisableWifi`），重置事件标志。
- 网络任务在线期间每 5s 检查 Wi-Fi/DHCP；失败则打印 `wifi link lost`、断开 MQTT、回到 `WIFI_CONNECTING`。
- MQTT 连接丢失通过 `PwMqttPoll()`（断链/keepalive 30s、PING 超时 5s）检测，返回 `-1` 时打印 `mqtt connection lost`，2s 退避后重连；重连前重新校验 Wi-Fi/DHCP。
- 退避序列：`2000→4000→8000→16000→30000ms`（上限），成功进入连接状态或 ONLINE 后重置为 2s。
- D2 实测：关闭热点约 9.2–9.3s 后三节点检测到 MQTT 断开并退避扫描失败；重新开启热点后无需 Reset，约 46s 内（含 30s 退避等待）自动恢复 DHCP/MQTT/ONLINE，队列随后清空。

## 7. Ring Buffer 行为与丢帧策略

- 类型：`n5_ring_t`，容量宏 `N5_RING_CAPACITY=16`（限制 16–32），静态数组按值保存完整 `pw_sensor_frame_t`，无动态内存。
- 生产者：传感器任务调用 `n5_net_submit_frame()`；消费者：`N5NetTask` 在 ONLINE 状态逐帧 `RingPop()` 发布。两者用 `g_ring_mutex` 串行化 push/pop/统计。
- 满队列策略：**drop-newest**。队列满时拒绝新帧、保留已有 16 帧、`dropped++`，串口打印 `[N4] WARN n5 ring full; frame dropped`。
- 队列长度与累计丢包通过 `[N5] tx ... qlen=... drops=...` 输出；`qlen` 为发布后剩余数量，`drops` 为模块启动以来累计拒绝数。
- 稳态（D2 30 分钟）：三节点 `qlen` 最大 0、`drops` 新增 0（SF1 沿用此前测试累计 20）。
- 断线期间（D2 热点测试）：三节点 Ring 满后丢弃新帧；恢复后先消费队列中保留的最多 16 帧，IA1/IS1 累计 `drops 0→1`、SF1 `20→22`；随后恢复实时 1Hz。

## 8. SNTP 与时间戳处理

- **非阻塞 SNTP**：`PwTimeStart()` 配置服务器/超时（默认 1500ms/次）/重试（默认 60s）；`PwTimePoll()` 在 Wi-Fi/MQTT 任务循环中调用，使用非阻塞 UDP socket，单个服务器失败切换下一个，一轮失败按 uptime 调度下一轮；成功后 `PW_TIME_DONE` 停止重试（无运行期再同步）。
- **时间基准**：`TimeApplySync()` 将服务器时间与当前 `PwUptimeMs()` 绑定为 `g_time_base_epoch_ms` / `g_time_base_uptime_ms`；`PwEpochMs()` = 基准 + uptime 差值，带单调保护。
- **遥测时间戳**：
  - SNTP 未同步：`n5_payload` 看到 `time_valid=0`，省略 `ts_ms`；后端 `ingest_telemetry()` 回退服务器当前时间。
  - SNTP 已同步：`PublishTelemetry()` 在**发布时**调用 `pw_sensor_frame_set_time(&frame, PwEpochMs(), 1U)`，因此实时发布的帧具有真实 Unix 毫秒；但**缓存帧也会被覆盖为重新发布时的时间**（见第 11 节限制）。
- **状态/LWT 时间戳**：仅在同步后带上 `ts_ms`；LWT 的 `ts_ms` 形成于连接建立时。
- 不将 `uptime_ms` 直接当作 Unix 时间；`uptime_ms` 仅用于帧序号/日志与内部单调调度。

## 9. 后端数据入库与告警逻辑

- `mqtt_client.py` 订阅 `pet/#`；`pet/sensor/*/telemetry` 调 `ingest_telemetry()`，`pet/sensor/*/status` 调 `ingest_sensor_status()`；JSON 解析失败忽略消息。
- 入库：按 payload `node_id` 查找已注册 `SensorNode` 及其 `owner_id`，未知节点丢弃；重复 `(node_id, ts_ms)` 幂等返回旧记录并刷新在线状态。
- 在线：遥测成功写入置 `online=true` 并刷新 `last_seen_ts_ms`（取较大值）；`status online=false` 在 `was_online` 时创建 warning“传感器离线”；`monitor_loop()` 每 10s 检查超过 `offline_threshold_s`（默认 30s）的在线节点并置离线告警；后续 `online=true` 状态或遥测会恢复在线并继续处理。
- 字段隔离：后端只写 payload 提供的字段；N5 固件只发送本板字段，`food_g`/`water_g` 为 null；跨板字段全为 NULL。
- 告警：温度/湿度超限、显式权重低于阈值、烟雾异常按既有默认设置；`smoke_mv` raw mV 默认阈值 1500mV（未标定启发式）；N5 测试中体重/烟雾相关告警均未触发（仅断线测试产生预期“传感器离线”告警）。
- 审查详情与限制见 [`n5-backend-protocol-audit.md`](n5-backend-protocol-audit.md)。

## 10. 三板并发测试结果

### 10.1 N5-D2 30 分钟并发采集（2026-12-25）

- 三串口同时采集窗口 1800.0s；三节点均注册归属 demo（`owner_id=1`）。

| 指标 | IA1 `env-01` | IS1 `pir-01` | SF1 `smoke-01` |
|---|---|---|---|
| N4 样本 / 平均间隔 | 1800 / 1.0000s | 1800 / 1.0000s | 1800 / 1.0000s |
| seq 连续性 | 90→1889 | 91→1890 | 340→2139 |
| `[N5] tx` | 1800 | 1800 | 1800 |
| `qlen` 最大 / 稳态丢包 | 0 / 0 | 0 / 0 | 0 / 0（沿用 20） |
| status 心跳 | 180 | 180 | 180 |
| 后端新增行 | 1800 | 1800 | 1800 |
| 跨板/重量非空 | 0 / 0 | 0 / 0 | 0 / 0 |
| 串口错误/异板日志 | 0 / 0 | 0 / 0 | 0 / 0 |

- IA1 温湿度/光照有效：23.5–26.04℃、41.42–48.39%RH、640.8–696.7 lux；其他字段 NULL。
- IS1 `pir_motion` 全部有效（false 1800；D1 曾验证 MOTION→true）；其他字段 NULL。
- SF1 `smoke_mv` 66–72mV 全部有效；`smoke_alarm` 全 NULL；蜂鸣器全程 `beep=OFF`；其他字段 NULL。
- 三节点 `owner_id=1`、`sampling_mode=normal`；窗口内无新增告警；无 HardFault/看门狗/重启。

### 10.2 热点断线与自动恢复（三板并发）

- 关闭热点后约 9.2–9.3s 三节点均输出 `mqtt connection lost`，进入重连退避；扫描不到 SSID 后 `station reset`；三节点 Ring 满分别打印 `ring full` 20/20/21 次。
- 恢复热点后无需 Reset：IA1/IS1/SF1 分别在 46.35/46.37/46.00s 恢复 ONLINE 并开始消费队列；队列清空后恢复 1Hz。
- 丢包：IA1 `0→1`、IS1 `0→1`、SF1 `20→22`（drop-newest 预期行为）。

### 10.3 Mosquitto 重启自动恢复（三板并发）

- `docker restart purrwatch-mosquitto` 返回 0；三节点约 2.66–2.72s 检测到 `mqtt connection lost`，约 4.27–4.33s 回到 ONLINE，并在 9.69–9.95s 前各恢复至少 8 条连续 telemetry。
- 无 Reset；Mosquitto 日志确认 `purrwatch-backend` 与三路 Client 重连。

### 10.4 N5-C / N5-D1 单板补充证据

- IA1（N5-C）：330s 捕获 330 条 N4/tx，1.0000s，QMAX=0，后端累计新增 499 条，热点恢复 17.0s、Mosquitto 重启恢复 9.7s。
- IS1（N5-D1）：90s 采集 76 条复位后样本，PIR 捕获 4 次 MOTION→`pir_motion=true`；后端累计 248 条含 9 条 true；热点恢复 79.5s、Mosquitto 重启恢复 10.1s。
- SF1（N5-D1）：90s 采集 90 条，ADC 68–71mV、平均 69.86mV、beep 全 OFF；后端累计 202 条，`smoke_alarm` 全 NULL，烟雾相关告警 0；热点恢复 46.4s、Mosquitto 重启恢复 9.7s。

## 11. 已知限制与未验证事项

1. **LWT 未在 N5-D 固件上独立实测**：正常连接、热点断线恢复与 Mosquitto 重启恢复已测，但热点断线路径中 Broker 记录为客户端断开，未形成 LWT 独立证据；需要用户授权后单独做异常断开测试（步骤见最终报告）。
2. **断线缓存帧时间戳限制**：Ring 帧保留了采样时 `uptime_ms`，但 `PublishTelemetry()` 在发布时用当前 `PwEpochMs()` 覆盖 `ts_ms`；因此重连后补发的缓存帧时间戳接近**恢复发布时间**而非原始采样时间。评估结论与不修改原因见最终报告。
3. **SNTP 首次同步前**：遥测/状态省略 `ts_ms`（不伪造 Unix 时间），由后端服务器时间回退；首次同步前采集的帧在网络恢复后仍会被赋予发布时时间（若当时已同步）。
4. **SNTP 无运行期再同步**：一旦首次同步成功即停止 SNTP 轮询；时钟漂移未做长期标定。
5. **热点断线测试路径**：节点检测到连接丢失后会调用 `PwMqttDisconnect()`（尝试发送 DISCONNECT），不足以证明异常断电场景的 LWT。
6. **Client ID MAC 后缀**：D1 曾观察到不同 Reset 后 Client ID 后缀变化；D2 单次运行稳定。
7. **后端设计限制**：Topic 节点段未与 payload `node_id` 交叉校验；权重协议无 source 字段；`smoke_mv` 1500mV 阈值为既有未标定启发式；非法 `ts_ms` 类型会丢消息；`status online=true` 的 `last_seen` 未做单调保护。本阶段未修改后端生产代码。
8. **IP/串口/热点**：COM 号、热点网段与本机 IP 随环境变化，相关配置在本地 `purrwatch_config.h`（不提交）；实板验收使用的旧 COM 映射与固件 SHA 仅对应当次环境。
9. **安全与能力边界**：未制造/加热烟雾、未做 PPM/电压安全测量、未开启蜂鸣器/未测试声音、未做真实称重、PIR 不代表猫识别。
