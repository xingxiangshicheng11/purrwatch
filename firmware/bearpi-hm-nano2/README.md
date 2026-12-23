# BearPi-HM Nano 2 传感器节点（PurrWatch）

实际硬件固件：**BearPi-HM Nano 2（WS63E）+ E53_IA1 扩展板**，作为 MQTT 传感器节点 `env-01`。本目录是固件源码；SDK 中的实际构建目录为 `device/board/bearpi/bearpi_hm_nano_2/app/purrwatch_node/`。

> `firmware/esp32-s3-sensor/` 是项目书早期硬件方案留下的 ESP32-S3 骨架，不是当前实际运行硬件。

## 硬件与接线

| 项目 | 内容 |
|---|---|
| 主控 | BearPi-HM Nano 2，WS63E，OpenHarmony mini / LiteOS-M |
| 扩展板 | E53_IA1（智慧农业） |
| 温湿度 | SHT30，7-bit I2C 地址 `0x44` |
| 总线 | I2C1，400 kHz，SDA = GPIO16，SCL = GPIO15，pin function 2 |
| 扩展板其他器件 | BH1750 光照（当前固件未实现）、板载电机（项目不用） |
| 串口日志 | CH340，`COM3`，115200 bps（烧录时 BurnTool 使用 921600） |
| 网络 | 2.4 GHz 手机热点，手机、笔记本、开发板同一局域网 |

E53_IA1 一次插一块即可；板载 I2C 上拉和 3.3V 电平沿用官方例程，不需要额外电平转换。

## 源码结构

| 文件 | 说明 |
|---|---|
| `app/purrwatch_node/purrwatch_main.c` | 节点任务：采样调度、`focus`/`normal` 状态机、MQTT 报文构造、状态心跳 |
| `app/purrwatch_node/pw_mqtt.c/.h` | 本地 MQTT 3.1.1 over lwIP 客户端：CONNECT+遗嘱、SUBSCRIBE、PUBLISH、PING、断线检测 |
| `app/purrwatch_node/pw_net.c/.h` | Wi-Fi STA 连接/DHCP、单调 uptime、非阻塞 SNTP 状态机（UDP/123，失败每 60s 重试） |
| `app/purrwatch_node/sensor_transport.c/.h` | SHT30 I2C 传输层；转换等待改用 RTOS `osDelay` |
| `app/purrwatch_node/sensor_service.c/.h` | 一次测量事务与最近有效值状态 |
| `app/purrwatch_node/sht3x_codec.c/.h` | SHT3x 原始帧解码、CRC 校验 |
| `app/purrwatch_node/purrwatch_config.example.h` | 配置模板（不含真实密码） |
| `app/purrwatch_node/BUILD.gn` | OpenHarmony 构建配置 |
| `build/purrwatch_env01_all.fwpkg` | 最近一次构建并烧录验证的固件副本（本地生成，不提交 git） |

### 为什么不用 SDK 自带的 `mqtt_al`

本 SDK 预编译的 `libiot_link.a` 中，`mqtt_al_publish` 对 QoS0 遥测也会阻塞约 **1000 ms**，实测导致 1Hz 变成约 2s、5Hz 变成约 1.2s，无法满足契约。因此节点改用 `pw_mqtt.c` 直接走 lwIP socket 实现最小 MQTT 3.1.1 客户端，发布耗时实测为 0ms 级；不再依赖 `third_party/paho_mqtt` 和 `mqtt_al`，也避免了链接期 Paho 符号重复。

SDK 的 `lwip_sntp_start` 未编入当前镜像，所以 `pw_net.c` 里用 UDP/123 实现了非阻塞 SNTP 状态机，主服务器 `203.107.6.88`，备选 `119.29.28.28`。

## 通信行为

节点 ID：`env-01`；主题前缀：`pet`。

| 主题 | 方向 | 行为 |
|---|---|---|
| `pet/sensor/env-01/telemetry` | 节点 → 后台 | QoS0；`normal` 1000 ms，`focus` 200 ms（5Hz） |
| `pet/sensor/env-01/status` | 节点 → 后台 | QoS1 + retain；连接后发 `online:true`，每 10s 心跳；连接时设置 LWT `online:false` |
| `pet/sensor/env-01/cmd/sampling` | 后台 → 节点 | 订阅 QoS1；支持 `focus` + `duration_s`、`normal` |

遥测示例（无称重硬件，`food_g` / `water_g` 固定为 `null`）：

```json
{"node_id":"env-01","ts_ms":1797990210427,"food_g":null,"water_g":null,"temp_c":24.21,"humidity":48.34,"sampling_mode":"normal"}
```

状态示例：

```json
{"node_id":"env-01","ts_ms":1797990207437,"online":true}
```

### 采样规则

- `normal`：每 1000 ms 测一次并上报。
- 收到 `focus`：立即测一次，之后每 200 ms 一次；`duration_s` 到期自动回到 `normal`；超过 300s 截断。
- 收到 `normal`：立即取消 `focus`，下一拍恢复 1Hz。
- 非法 JSON、缺失 `mode`、非正数/非数字 `duration_s` 会被忽略并在串口打印，不会退出。
- 每次 SHT30 测量包含 20 ms 转换等待；CRC 或读取失败时不发布旧值，打印错误并跳过本次遥测。

### 时间戳与非阻塞 SNTP 重试

- Wi-Fi 就绪后发起首次 SNTP 请求；SNTP 由主循环中的非阻塞状态机 `PwTimePoll()` 驱动，**不会阻塞**传感器采集、MQTT 收发或状态心跳。每次请求用 `MSG_DONTWAIT` 检查回包，单个服务器超时为 `PURRWATCH_NTP_TIMEOUT_MS`（默认 1500 ms），先主服务器、后备选服务器。
- 一轮全部失败后，以本轮首次发起时刻为基准，经过 `PURRWATCH_TIME_RETRY_MS`（默认 60000 ms，使用单调 uptime）再开始下一轮；即使 MQTT 一直在线也会持续重试，直到 SNTP 成功或设备重启。成功后状态机进入终止状态，不再发起无意义的对时请求。
- SNTP 成功时以“服务器时间 + 单调 uptime”生成 `ts_ms`，同步后为真实 Unix 毫秒；首次同步前回退到板载 `gettimeofday`（从启动计时，非真实墙钟），串口会打印 SNTP 失败/重试日志。同步前的遥测和首次在线状态的 `ts_ms` 可能是启动时钟值；同步成功后的下一帧遥测即恢复真实 Unix 毫秒。
- `PwEpochMs()` 带单调保护：若未来启用运行期间重新校时，新的时间基准不会让已输出时间戳回退。
- LWT 的 `online:false` 报文中的 `ts_ms` 是建立连接时的值，不是断开时刻；后台/前端判定离线应使用 Broker 收到遗嘱的时间。这一点与模拟器的行为一致。

## 配置

真实热点和 Broker 配置在 `purrwatch_config.h`，**不进 git**。从模板复制并填写：

```c
#define PURRWATCH_WIFI_SSID "你的2.4GHz热点名"
#define PURRWATCH_WIFI_PASSWORD "热点密码"
#define PURRWATCH_MQTT_HOST "笔记本在热点网段的IPv4"
#define PURRWATCH_MQTT_PORT 1883
#define PURRWATCH_NODE_ID "env-01"
```

注意事项：

- `PURRWATCH_MQTT_HOST` 必须是热点网段内笔记本的 IP，不能写 `127.0.0.1`；本次联调为 `10.186.25.124`。热点重连后若 DHCP 改变了笔记本 IP，需要重新编译烧录。
- Broker 在本机 Docker 的 Mosquitto 上：`docker compose -f deploy/docker-compose.yml up -d mosquitto`。
- Windows 防火墙需允许 TCP 1883 入站；手机热点需关闭客户端隔离。

## 构建（VMware 虚拟机内）

SDK 路径：`/home/bearpi/project/bearpi-hm_nano_2`。

1. 把本目录 `app/purrwatch_node/` 复制到 `device/board/bearpi/bearpi_hm_nano_2/app/purrwatch_node/`。
2. 在 `device/board/bearpi/bearpi_hm_nano_2/app/BUILD.gn` 的 `lite_component("app")` 中启用：
   ```gn
   "purrwatch_node:purrwatch_node",
   ```
   并注释掉原来的示例项（如 `lab02_board`）。
3. 准备 `purrwatch_config.h`（见上）。
4. 构建：

```bash
export PATH=$HOME/tools:$HOME/tools/cc_riscv32_musl/bin:$HOME/.local/bin:$PATH
cd ~/project/bearpi-hm_nano_2
hb build -f
```

产物：

```text
out/bearpi_hm_nano_2/bearpi_hm_nano_2/ws63-liteos-app/ws63-liteos-app_all.fwpkg
```

本次验证固件副本已复制到 `firmware/bearpi-hm-nano2/build/purrwatch_env01_all.fwpkg`（SHA-256 见同目录 `.sha256` 文件）。不要直接从 `Z:` 映射路径选刚覆盖的文件，RaiDrive 可能仍缓存旧版本；烧录前核对文件大小和时间，或使用本地副本。

## 烧录

1. 打开 BurnTool，Setting 里波特率设 `921600`，端口选 `COM3`。
2. 选择本地 `purrwatch_env01_all.fwpkg`。
3. 勾选 **Auto burn** 和 **Auto disconnect**。
4. 点 **Connect**，然后**短按一次开发板 Reset 键**进入下载握手。
5. 烧录完成后再次短按 Reset，运行新固件。

若出现 `CCWait zero ACK overtime`，说明下载模式握手超时：关闭/重开 BurnTool，重新选择 COM3 和固件，点 Connect 后立即短按 Reset；必要时重新插拔 USB。

## 板级验证记录（2026-12-23）

环境：BearPi-HM Nano 2 + E53_IA1，2.4GHz 热点 `14`，笔记本 `10.186.25.124`，本地 Mosquitto（Docker），串口 115200。

| 项目 | 实测结果 |
|---|---|
| 编译 | `hb build -f` 成功 |
| 温湿度 | 串口和 MQTT 均得到有效值，约 24.0–24.2℃ / 48–49%RH（未与标准仪表比对） |
| normal 周期 | MQTT 到达间隔约 1.00s，`ts_ms` 增量 1000ms |
| focus 周期 | 下发 `focus, duration_s=3` 后约 0.2s 内切到 focus，实测 200ms 间隔（5Hz），3.0s 后自动回 normal |
| normal 取消 | `focus, duration_s=30` 后下发 `normal`，约 0.2s 内恢复 normal 和 1Hz |
| 时间戳 | SNTP 成功后 `ts_ms` 为真实 Unix 毫秒（如 `1797990210427`），不再是启动后毫秒 |
| SNTP 失败重试（受控测试） | 测试固件仅将 NTP 服务器临时改为本机测试服务（UDP 11123，前 2 次请求故意不回应、第 3 次正常回应）：服务端日志（Docker 容器 UTC 时间）为 `02:51:50 DROP`、`02:51:52 DROP`、`02:52:50 REPLY`，即首轮失败后约 60s 重试成功；期间 MQTT 保持在线、遥测约 1Hz、10s 状态心跳无中断；`ts_ms` 由启动时钟（如 `62612`）在同步成功后切换为真实 Unix 毫秒（`1797994370703`）并保持单调递增。测试后已恢复正式 NTP 配置与正式固件 |
| LWT | 复位/重启时 Broker 发布 `status {"online":false}`，重启后重新发布 `{"online":true}` |
| 串口日志 | 115200 正常输出 tx/mode 转换日志；修复前 `vsnprintf_s failed` 和 PAHO 调试刷屏已消失 |
| 发布耗时 | 自建 MQTT 客户端发布耗时实测 0ms 级（旧 `mqtt_al_publish` 约 1000ms） |
| 后台入库 | 启动本地后端（`PURRWATCH_MQTT_ENABLED=true`）后，`GET /api/telemetry/latest?node_id=env-01` 返回真实温湿度，`food_g`/`water_g` 为 `null`，`sampling_mode` 正常入库 |
| MQTT 重连 | 重启本地 Mosquitto 后，节点自动重连并重新发布 `online:true`，约 1Hz 遥测恢复；期间约 10s 的 MQTT 中断符合 2s 重试节奏 |
| 最终正式固件 | 测试后重新烧录正式固件（NTP 端口 123，公共 SNTP）：复位瞬间 LWT `online:false`，重启后约 0.1s 内 `online:true`；SNTP 成功后 `ts_ms` 为真实 Unix 毫秒，normal 1Hz 正常 |

尚未验证/未实现：

- 未做 24 小时连续运行、热点 IP 变化后的恢复测试。
- 手机热点关闭移动数据导致 Wi-Fi 断开后，板子自身的 Wi-Fi 重连循环未能恢复连接（日志持续 `connect failed or timed out`），需短按 Reset 才重新上线；Wi-Fi 断线自恢复仍需后续单独修复（不属于本次 SNTP 重试改动）。
- E53_IA1 的 BH1750 光照未接入；IS1 红外、SF1 烟雾、SC2 六轴等其他扩展板未写固件。
- 无称重传感器，`food_g`/`water_g` 为 `null`，进食饮水联动未在实物上实现。
- 后台 main 已具备 MQTT 订阅和遥测入库（`PURRWATCH_MQTT_ENABLED=true`）；本次已验证真实节点遥测可入库并经 `/api/telemetry/latest` 查询，但前端页面展示、`status`/LWT 离线状态在后台侧的持久化行为尚未核对。
- 当前时间戳来自公共 SNTP；若热点无外网，需要与后台约定局域网对时方式。
