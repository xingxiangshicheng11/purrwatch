# 模拟器 Windows 本机运行速查（不用 Docker）

本文件只解决一件事：**在 Windows 上不装 Docker、用本机 Mosquitto 把模拟器跑起来并验证收发**。
协议细节、参数字典、LWT 说明见同目录 `README.md`（以那份为准）。

本文档命令和输出均为 2026-12-24 在本机实测，环境：Windows + Python 3.13.16 + paho-mqtt 2.2.0 + Mosquitto 2.1.x（安装路径 `D:\Mosquitto`，服务名 `mosquitto`）。

## 1. 先说清楚：该跑哪个脚本

| 文件 | 用途 | 是否对得上后台契约 |
|---|---|---|
| `simulator/sensor_sim.py` | 正式传感器节点模拟器，模拟 ESP32-S3 / BearPi 节点，主题与字段与 `docs/contracts/mqtt_topics.md` 一致 | ✅ 是 |
| `simulator/virtual_devices.py` | 虚拟智能设备模拟器（空调/风扇/加湿器/出粮器），负责状态上报、接收指令、返回 ack | ✅ 是 |
| `simulator/ai_event_sim.py` | 虚拟 AI 事件发生器，模拟 ai-service 发 `pet/ai/*` 报文（进食/饮水/禁区/多猫/异常） | ✅ 是 |
| `simulator/verify_mqtt.py` | 一键验证脚本 | ✅ 是（它测的就是 sensor_sim） |
| `simulator/tests/test_subscribe.py` | 手动订阅查看工具，不是 pytest 用例 | —— |
| `simulator/pet_sensor_sim.py` | 早期本机自测用的小脚本，主题 `pet/sensor/data`、字段 `pet_id/heart_rate/temperature` | ❌ 否，后台不订阅这个主题 |

结论：**联调一律用 `sensor_sim.py`**。`pet_sensor_sim.py` 只能证明“本机 MQTT 能发能收”，发出的数据后台收不到、也不入库，不要拿它当项目成果。

## 2. 前置条件

1. Python 已可用（仓库里没有 `.venv`，直接用系统 Python 即可）：

```powershell
python -V
```

2. 安装模拟器唯一依赖：

```powershell
python -m pip install "paho-mqtt>=2.1"
python -c "import paho.mqtt; print(paho.mqtt.__version__)"
```

3. Mosquitto 服务在跑（`D:\Mosquitto`，服务名 `mosquitto`）：

```powershell
Get-Service mosquitto
```

`Status` 必须是 `Running`；不是的话：

```powershell
net start mosquitto
```

4. Broker 允许匿名连接（本机已验证可用）。若连不上，在 `D:\Mosquitto\mosquitto.conf` 末尾加一行 `allow_anonymous true`，再 `Restart-Service mosquitto`。

> 注意：`mosquitto_sub.exe` / `mosquitto_pub.exe` 没有加入 PATH，本文一律用完整路径 `D:\Mosquitto\mosquitto_sub.exe`，不要直接敲 `mosquitto_sub`。

## 3. 启动模拟器

终端 1（目录必须在仓库根 `D:\cat\purrwatch`）：

```powershell
cd D:\cat\purrwatch
python simulator\sensor_sim.py --node-id bowls-01 --count 0
```

`--count 0` 表示一直发。实测输出：

```text
[sim bowls-01] connected to 127.0.0.1:1883; online; subscribed pet/sensor/bowls-01/cmd/sampling
```

看到这行就代表：连上 Broker、发布在线状态、已订阅采样指令。`Ctrl + C` 停止（正常退出会补发 `online: false`）。

## 4. 验证消息真的发出去了

终端 2（订阅所有设备主题）：

```powershell
D:\Mosquitto\mosquitto_sub.exe -h 127.0.0.1 -t "pet/#" -v
```

终端 3（发 3 条就退出，方便测试）：

```powershell
cd D:\cat\purrwatch
python simulator\sensor_sim.py --node-id local-test --count 3 --interval 0.3
```

实测终端 2 收到的内容：

```text
pet/sensor/local-test/status {"node_id": "local-test", "ts_ms": 1798080189927, "online": true}
pet/sensor/local-test/telemetry {"node_id": "local-test", "ts_ms": 1798080189928, "food_g": 380.0, "water_g": 1250.0, "temp_c": 24.5, "humidity": 52.0, "sampling_mode": "normal"}
pet/sensor/local-test/telemetry {"node_id": "local-test", "ts_ms": 1798080190238, "food_g": 379.5, "water_g": 1249.4, "temp_c": 24.5, "humidity": 52.1, "sampling_mode": "normal"}
```

有 `status` 和 `telemetry` 两类消息 = 链路通了。

## 5. 不连 Broker，只看数据长什么样

```powershell
python simulator\sensor_sim.py --node-id bowls-01 --count 2 --dry-run
```

实测输出：

```json
{"node_id": "bowls-01", "ts_ms": 1798080030958, "food_g": 380.0, "water_g": 1250.0, "temp_c": 24.5, "humidity": 52.0, "sampling_mode": "normal"}
{"node_id": "bowls-01", "ts_ms": 1798080031958, "food_g": 378.5, "water_g": 1248.0, "temp_c": 24.6, "humidity": 52.2, "sampling_mode": "normal"}
```

烟感节点只发烟感字段时加 `--smoke-only`（`smoke_mv` 超过用户设置 `smoke_mv_threshold` 默认 1500 mV，或 `smoke_alarm=true` 时后台生成 critical“烟雾异常”告警和回放 `anomaly_smoke` 标记）：

```powershell
python simulator\sensor_sim.py --node-id smoke-01 --smoke-mv 1800 --smoke-only --count 2 --dry-run
python simulator\sensor_sim.py --node-id smoke-01 --smoke-mv 1800 --smoke-only --count 0
python simulator\sensor_sim.py --node-id smoke-01 --smoke-alarm --smoke-only --count 0
```

实测烟感 `--dry-run` 输出：

```json
{"node_id": "smoke-01", "ts_ms": 1798160153077, "sampling_mode": "normal", "smoke_mv": 1800.0}
```

## 6. 模拟后台下发“重点采样”

终端 4，手动发一条 `focus` 指令（让节点 5 秒内提高上报频率）：

```powershell
D:\Mosquitto\mosquitto_pub.exe -h 127.0.0.1 -t "pet/sensor/bowls-01/cmd/sampling" -m '{"ts_ms":1797840000000,"mode":"focus","duration_s":5}'
```

实测结果（`--node-id focus-test`，5 秒 `focus`）：指令发出后下一条遥测 `sampling_mode` 立刻变 `focus`，报文间隔从约 1016ms 缩短到约 207ms，持续 5 秒后自动回到 `normal`，间隔恢复约 1000ms。说明下发指令和自动超时两条路径都正常。

## 7. 常用参数（真实存在的）

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--node-id` | `bowls-01` | 节点 ID，决定主题里的 `{node}` |
| `--host` / `--port` | `127.0.0.1` / `1883` | Broker 地址 |
| `--topic-prefix` | `pet` | 主题前缀 |
| `--interval` | `1.0` | `normal` 模式上报周期（秒） |
| `--focus-interval` | `0.2` | `focus` 模式上报周期（秒） |
| `--status-interval` | `10.0` | 在线心跳周期（秒） |
| `--keepalive` | `30` | MQTT keepalive（秒） |
| `--count` | `0` | 遥测条数，`0` 为持续运行（`--dry-run` 下等于 1） |
| `--run-seconds` | `0` | 跑指定秒数后正常退出，`0` 不限 |
| `--simulate-crash-after` | `0` | 发 N 条后强退，测 LWT 遗嘱离线 |
| `--max-focus-duration` | `300` | `duration_s` 上限（秒） |
| `--smoke-mv` | 不发送 | 烟感 MQ-2 ADC 电压（mV），超阈值触发烟雾异常 |
| `--smoke-alarm` | 关闭 | 上报设备侧烟雾报警 `smoke_alarm=true` |
| `--smoke-only` | 关闭 | 仅发送 `node_id`/`ts_ms`/`sampling_mode` 与烟感字段，适合烟感节点 |
| `--dry-run` | 关闭 | 不连 Broker，只打印 JSON |

## 8. 常见报错对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: No module named 'paho'` | 当前 Python 没装 paho-mqtt | `python -m pip install "paho-mqtt>=2.1"` |
| `mosquitto_sub` 提示命令不存在 | 安装目录没进 PATH | 用完整路径 `D:\Mosquitto\mosquitto_sub.exe` |
| `ConnectionRefusedError` | Mosquitto 服务没跑 | `Get-Service mosquitto` → `net start mosquitto` |
| 连上但订阅端没消息 | 主题写错 / 订阅了别的主题 | 订阅用 `pet/#`；确认 `--node-id` 一致 |
| `Get-Service` 报错（在 CMD 里敲） | `Get-Service` 是 PowerShell 命令 | 换 PowerShell 窗口，或用 `sc query mosquitto` |

## 9. 虚拟智能设备（空调 / 风扇 / 加湿器 / 出粮器）

`virtual_devices.py` 一个设备一条 MQTT 连接、一个线程：

- 上线后向 `pet/device/{device_id}/state` 上报 `online: true` + 当前状态
- 订阅 `pet/device/{device_id}/command`，执行后重发状态，再向 `pet/device/{device_id}/ack` 回执
- 每条连接单独设置 LWT，进程被强杀时由 Broker 代发 `online: false`
- 默认设备与后台 `devices` 表一致：`ac_living`、`fan_living`、`humidifier_living`、`feeder_01`

启动：

```powershell
cd D:\cat\purrwatch
python simulator\virtual_devices.py
```

只看报文不连 Broker：

```powershell
python simulator\virtual_devices.py --dry-run
```

### 实测结果（本机 Mosquitto）

同时发两条指令：`ac_living` 的 `set_temperature` 与 `feeder_01` 的 `feed`，订阅 `pet/device/#` 收到：

```text
pet/device/ac_living/state {"device_id": "ac_living", "ts_ms": 1798080701431, "online": true, "state": {"power": "off", "target_temp_c": 26}}
pet/device/ac_living/command {"command_id":"cmd-test-1","ts_ms":1798080000000,"command":"set_temperature","params":{"target_temp_c":24}}
pet/device/ac_living/state {"device_id": "ac_living", "ts_ms": 1798080705148, "online": true, "state": {"power": "off", "target_temp_c": 24}}
pet/device/ac_living/ack {"command_id": "cmd-test-1", "ts_ms": 1798080705149, "status": "success", "message": "目标温度 24℃"}
pet/device/feeder_01/state {"device_id": "feeder_01", "ts_ms": 1798080705198, "online": true, "state": {"power": "on", "last_feed_portions": 1}}
pet/device/feeder_01/ack {"command_id": "cmd-test-2", "ts_ms": 1798080705198, "status": "success", "message": "分粮 1 份"}
pet/device/ac_living/state {"device_id": "ac_living", "ts_ms": 1798080715439, "online": false, "state": {"power": "off", "target_temp_c": 24}}
```

即：状态 → 指令 → 新状态 → ack 的顺序正确，退出时补发离线状态。

### 常用参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--host` / `--port` | `127.0.0.1` / `1883` | Broker 地址，也可用环境变量 `PURRWATCH_MQTT_HOST` / `PURRWATCH_MQTT_PORT` |
| `--topic-prefix` | `pet` | 主题前缀 |
| `--devices` | 全部 | 逗号分隔的 device_id，只跑指定设备 |
| `--include-water-fountain` | 关闭 | 额外启用 `dispenser_01`，**后台暂无该设备记录，状态会被忽略** |
| `--state-interval` | `30` | 状态重发周期（秒），`0` = 只在启动和指令后上报 |
| `--ack-delay` | `0` | ack 延迟（秒），配合 `command_ack_timeout_s` 测控制超时 |
| `--fail-ack` | 关闭 | 所有指令都回 `failed`，用来触发“智能设备控制失败”告警 |
| `--fail-command` | 空 | 只让指定指令回 `failed` |
| `--offline` | 关闭 | 上报离线且不响应指令，用来触发“智能设备离线”告警 |
| `--run-seconds` | `0` | 跑指定秒数后正常退出 |
| `--dry-run` | 关闭 | 只打印示例报文 |

### 已知契约缺口

1. 后台 `devices` 表只有 4 台设备，没有饮水机（`water_fountain`）。要用 `dispenser_01`，得先在 `backend/app/seed.py` 里加设备记录，这属于 backend 模块的改动，需要和后端同学确认后再动。
2. 后台 `ingest_device_state` 遇到库里没有的 `device_id` 直接返回 `None`，既不报错也不建记录，所以新增虚拟设备必须先改 seed，否则状态发出去等于没人收。

## 10. 订阅查看工具

`simulator/tests/test_subscribe.py` 是手动联调用的订阅工具（不是 pytest 用例）：

```powershell
python simulator\tests\test_subscribe.py -t "pet/device/#"
python simulator\tests\test_subscribe.py -t "pet/#" -C 5
```

实测输出：

```text
已连接 127.0.0.1:1883，订阅 pet/device/ac_living/#，等待消息...
pet/device/ac_living/state {"device_id": "ac_living", "ts_ms": 1798081772682, "online": true, "state": {"power": "off", "target_temp_c": 26}}
pet/device/ac_living/state {"device_id": "ac_living", "ts_ms": 1798081778680, "online": false, "state": {"power": "off", "target_temp_c": 26}}
```

> 之前这版脚本把 `client.connect()` 和 `loop_forever()` 写在模块顶层，pytest 收集
> 目录时会导入这个文件，导致整个 `simulator/tests` 一直卡死。现在已改成
> `main()` + `if __name__ == "__main__"`，`pytest simulator\tests` 能正常跑完。

## 11. 虚拟 AI 事件发生器（没有摄像头时造事件）

`ai_event_sim.py` 按 `docs/contracts/mqtt_topics.md` 的 AI 两节发报文：`pet/ai/{camera}/zone` 与 `pet/ai/{camera}/event`。第一版只识别“猫”，默认发送 `cat_id=null`、`identity=uncertain`（`--cat-id` 仅作兼容保留参数，后台也会忽略个体身份）。

| 场景 | 发的报文 | 后台预期结果 |
|---|---|---|
| `feed` | 进食物区 → 基准称重 → 称重 -18g → 离开 | `suspected_eating` 事件，`weight_change_g=-18.0`，带片段路径 |
| `drink` | 进饮水区 → 基准称重 → 饮水 -25g → 离开 | `suspected_drinking` 事件 |
| `forbidden` | 进禁区 → 离开 | `zone_intrusion` 事件 + “进入禁区”告警 |
| `multi-cat` | 两个 track 进食物区（`cat_id=null, identity=uncertain`）→ 分别离开 | 两条 `identity=uncertain` 的活动记录 |
| `anomaly` | 直接发异常事件（默认 `anomaly_cat_conflict`） | 入库 + “疑似猫冲突”告警 |

```powershell
cd D:\cat\purrwatch
python simulator\ai_event_sim.py --scenario feed --camera-id cam_bowls
python simulator\ai_event_sim.py --scenario multi-cat --step-delay 0.4
python simulator\ai_event_sim.py --scenario anomaly --event-type anomaly_cat_conflict
python simulator\ai_event_sim.py --scenario feed --dry-run     # 只看报文
```

实测 `feed`（`--step-delay 0.4`）后在 `GET /api/events?camera_id=e2e-cam-feed` 拿到：

```json
{"event_type": "suspected_eating", "category": "eating", "cat_id": null,
 "identity": "uncertain", "weight_change_g": -18.0, "clip_path": "storage/clips/evt-a666c65708.mp4",
 "meta": {"zone": "food", "track_id": 1, "duration_s": 1.2}}
```

> 关键点：时间戳按步骤递推（进区 t、基准 t+1s、下降 t+2s、离开 t+3s），
> 后台只取 `enter_ts_ms ~ leave_ts_ms` 之间的读数做差，基准读数必须落在窗口内，否则融合不出事件。

## 12. 端到端链路测试（需要后台在跑）

`simulator/tests/test_e2e_mqtt.py` 是唯一需要“真环境”的用例：真 MQTT + 真后台 + 真 HTTP。
Broker 或后台不可达时整组 skip，不会让裸机跑失败。

### 启动后台（终端 1，仓库根目录）

```powershell
$env:PURRWATCH_MQTT_ENABLED="true"
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

后台启动时自动建表 + 写种子数据，库文件是 `data/purrwatch.db`（可丢弃）。

### 跑用例（终端 2）

```powershell
cd D:\cat\purrwatch
python -m pytest simulator\tests\test_e2e_mqtt.py -q
```

实测：`8 passed in 41.07s`。

| 用例 | 验证内容 |
|---|---|
| `test_sensor_telemetry_is_persisted` | `sensor_sim` 发遥测 → 入库 → `/api/telemetry/latest` 字段符合契约 |
| `test_device_online_state_and_offline_alert` | 虚拟设备上线写 `devices.online`，退出转离线并生成“智能设备离线”告警 |
| `test_manual_command_ack_roundtrip` | HTTP 下发指令 → `pending` → MQTT → 设备执行 → ack → `success`，状态刷新 |
| `test_failed_command_creates_alert` | 设备回 `failed` → 指令置 `failed` + “智能设备控制失败”告警 |
| `test_ai_feeding_event_fused_from_zone_and_weight` | AI 进食场景融合出 `suspected_eating`，带重量变化与片段路径 |
| `test_ai_forbidden_zone_creates_event_and_alert` | 进入禁区 → `zone_intrusion` + “进入禁区”告警 |
| `test_ai_multi_cat_records_are_uncertain` | 多猫同框 → 两条 `identity=uncertain` 活动记录 |
| `test_ai_anomaly_event_creates_alert` | 异常事件入库 + “疑似猫冲突”告警 |

### 断连重连用例（不需要后台）

`simulator/tests/test_reconnect.py` 自己起一个独立 Broker 占 18841 端口（不动系统里那个常驻服务），
测完杀掉，避免为了测试去停别人的 Mosquitto：

```powershell
python -m pytest simulator\tests\test_reconnect.py -q
```

实测：`1 passed in 21.18s`。流程是：起 Broker → 节点 1Hz 上报 → kill Broker → 等 4 秒 →
重启 Broker → 断言节点自动重连并继续上报。

完整测试计划与场景覆盖对照见 `simulator/tests/test_plan.md`。

## 13. 下一步（本机已具备条件）

- 后台启用 MQTT 订阅后（`PURRWATCH_MQTT_ENABLED=true`），`sensor_sim.py` 的遥测会进 `sensor_readings`，
  `virtual_devices.py` 的设备状态和 ack 会进 `devices` / `control_commands`，可从 `/api/telemetry/latest`、
  `/api/devices` 查。
- 一键验证脚本（README.md 有说明，本文件未重复实测）：

```powershell
python simulator\verify_mqtt.py
```

- 单元测试：`simulator\tests` 当前共 54 项，全通过（45 纯函数 + 8 端到端 + 1 重连）。
  只跑纯函数（不需要 Broker / 后台）：

```powershell
python -m pytest simulator\tests\test_sensor_sim.py simulator\tests\test_virtual_devices.py -q
```

全量（需要 Broker + 后台，重连用例还需要 `mosquitto.exe`）：

```powershell
python -m pytest simulator\tests -q
```

实测输出：

```text
......................................................                   [100%]
54 passed in 62.25s (0:01:02)
```

## 14. 录像 / 事件片段 / 录像清理（`scripts/media_pipeline.py`）

模拟器负责“造数据”，录像这一块由仓库根目录的 `scripts/media_pipeline.py` 负责，文档在
`scripts/README-media.md`。这里只放三行最常用的：

```powershell
# 实时节奏录 120 秒（分 4 段，落到 storage/recordings/cam_bowls/2026-12-24/）
python scripts\media_pipeline.py record --source storage\test\pattern.mp4 --camera-id cam_bowls --segment 30 --duration 120 --realtime

# 按事件时间截片段（事件 id 和 start_ts_ms 从 /api/events 取）
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id <事件id> --start-ts-ms <start_ts_ms> --duration 60

# 清 7 天前的录像（不加 --apply 只演练）
python scripts\media_pipeline.py cleanup --days 7 --apply
```

实测过的链路：`ai_event_sim --scenario anomaly` 造事件 → 后台入库带 `clip_path` → 截片段落盘 →
`GET /api/events/{id}/clip` 返回 `available:true`，`/clip/file` 返回 HTTP 200 `video/mp4`（5 494 815 字节）。
前置条件是本机装了 ffmpeg（`winget install --id Gyan.FFmpeg -e`，现为 9.1）。
