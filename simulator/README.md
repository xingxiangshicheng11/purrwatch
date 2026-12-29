# 传感器节点模拟器

`sensor_sim.py` 是 ESP32-S3 / BearPi 传感器节点的软件替身，用于在没有开发板时验证本地 MQTT 链路和接口契约。它使用和真实节点相同的主题与 JSON 字段。

## 协议行为

主题（`--topic-prefix` 默认 `pet`，`{node}` 为 `--node-id`）：

| 主题 | 方向 | 模拟器行为 |
|---|---|---|
| `pet/sensor/{node}/telemetry` | 模拟节点 → 后台 | `normal` 约 1Hz，`focus` 约 5Hz |
| `pet/sensor/{node}/status` | 模拟节点 → 后台 | 连接后发布 `online: true`，正常退出发布 `online: false`，两者均保留；连接时设置 LWT `online: false`；在线时定期发送心跳 |
| `pet/sensor/{node}/cmd/sampling` | 后台 → 模拟节点 | 订阅 `{"mode":"focus","duration_s":N}` 和 `{"mode":"normal"}` |
| `pet/sensor/{node}/cmd/weight` | 后台 → 称重模拟节点 | 订阅 `{"delta_food_g":15.0}` 等增量；出粮成功回执后增加 `food_g` |

补充约定：

- `focus` 到期后自动回到 `normal`；`duration_s` 必须是正数，超过 `--max-focus-duration`（默认 300 秒）会被截断；`normal` 可提前取消 `focus`。
- 再次收到 `focus` 会从收到时刻重新计时。
- 收到的非法 JSON 或非法指令会被忽略并打印日志，不会退出。
- 遥测 QoS 0，状态和采样指令 QoS 1。
- 模拟的重量/温湿度按经过时间变化，不会因为 `focus` 上报频率提高而加速下降。
- 这是协议模拟器，不是真实传感器；它的重量数据不能作为项目称重功能的实测结果。

## 本地运行

在仓库根目录执行，先启动 Mosquitto：

```powershell
docker compose -f deploy/docker-compose.yml up -d mosquitto
```

终端 1，订阅所有设备主题：

```powershell
docker exec -i purrwatch-mosquitto mosquitto_sub -h 127.0.0.1 -t "pet/#" -v
```

终端 2，启动一个持续运行的模拟节点：

```powershell
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id bowls-01 --count 0
```

如果只用 `bowls-01` 演示模拟称重，且温湿度由真实 `env-01` 节点提供，建议加 `--weights-only`，这样 `bowls-01` 只上报 `food_g/water_g`，不向数据库写入模拟 `temp_c/humidity`（后端也不会对 `bowls-01` 做温湿度告警）：

```powershell
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id bowls-01 --count 0 --weights-only --food-rate 0.2 --water-rate 0.3
```

终端 3，模拟后台下发 5 秒重点采样：

```powershell
docker exec -i purrwatch-mosquitto mosquitto_pub -h 127.0.0.1 -t "pet/sensor/bowls-01/cmd/sampling" -m '{"ts_ms":1797840000000,"mode":"focus","duration_s":5}'
```

订阅端应看到 `sampling_mode` 在约 5 秒内变成 `focus`、上报间隔缩短到约 0.2 秒，之后自动恢复为 `normal` 和约 1 秒间隔。

连接手机热点后，只需把 `--host` 改成笔记本在热点网段的 IP，其他命令不变；此时 `mosquitto_sub` 可以从任意局域网设备连接，不再局限于容器内的 `127.0.0.1`。

## 一键验证

确保 Mosquitto 已启动，然后运行：

```powershell
.\.venv\Scripts\python.exe simulator\verify_mqtt.py
```

脚本会启动临时节点，检查在线状态、1Hz 遥测、`focus` 约 5Hz、自动超时、`normal` 取消、正常退出离线和强制崩溃后的 LWT 离线，全部通过时退出码为 0。它不会删除或修改数据库，也不会调用后台。

单元测试不需要 Mosquitto：

```powershell
.\.venv\Scripts\python.exe -m pytest simulator\tests -q
```

## 常用参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--node-id` | `bowls-01` | 节点 ID，决定主题中的 `{node}` |
| `--host` / `--port` | `127.0.0.1` / `1883` | MQTT Broker 地址 |
| `--topic-prefix` | `pet` | 主题前缀 |
| `--interval` | `1.0` | `normal` 上报周期（秒） |
| `--focus-interval` | `0.2` | `focus` 上报周期（秒） |
| `--status-interval` | `10.0` | 在线状态心跳周期（秒） |
| `--keepalive` | `30` | MQTT keepalive（秒） |
| `--weights-only` | 关闭 | 仅上报 `food_g/water_g`，不上报 `temp_c/humidity`（与 `--smoke-only` 互斥） |
| `--food-g` / `--water-g` | `380.0` / `1250.0` | 模拟食盆/水盆初始重量（克） |
| `--temp-c` / `--humidity` | `24.5` / `52.0` | 模拟初始温度（℃）/ 湿度（%） |
| `--food-rate` / `--water-rate` | `1.5` / `2.0` | 模拟食盆/水盆每秒减少克数；设为 `0` 可保持稳定 |
| `--temp-rate` / `--humidity-rate` | `0.1` / `0.2` | 模拟温度/湿度每秒漂移量；设为 `0` 可保持稳定 |
| `--count` | `0` | 遥测条数，`0` 表示持续运行；`--dry-run` 时 `0` 等价于 1 |
| `--run-seconds` | `0` | 运行指定秒数后正常退出；`0` 表示不限制 |
| `--simulate-crash-after` | `0` | 发完 N 条遥测后直接退出，用于测试 LWT；`0` 表示关闭 |
| `--max-focus-duration` | `300` | `duration_s` 上限（秒） |
| `--dry-run` | 关闭 | 不连 MQTT，直接打印遥测 JSON |

LWT 测试示例（`--simulate-crash-after 2` 模拟进程被强制结束，不发送 MQTT DISCONNECT；Broker 发现连接异常关闭后发布遗嘱消息）：

```powershell
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id lwt-test --simulate-crash-after 2 --keepalive 4
```

## 当前边界

- 后台已具备 MQTT 订阅与遥测入库能力：启用 `PURRWATCH_MQTT_ENABLED=true` 后，模拟节点发出的遥测会进入 `sensor_readings`，可通过 `/api/telemetry/latest`、`/api/telemetry/series` 查询。`verify_mqtt.py` 只验证 Broker 与节点之间的协议行为，不直接调用后台。
- 模拟器默认使用兼容旧协议的 `bowls-01` 字段（含模拟称重）；真实三块 BearPi 节点的字段与语义以 `docs/contracts/mqtt_topics.md` 为准（`env-01` 温湿度/光照、`pir-01` PIR、`smoke-01` 原始 ADC mV，`food_g/water_g` 为 null），模拟器数据不得当作实测硬件结果。
