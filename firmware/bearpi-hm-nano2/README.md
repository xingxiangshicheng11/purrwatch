# BearPi-HM Nano 2 传感器节点（PurrWatch）

实际硬件固件：**BearPi-HM Nano 2（WS63E）+ E53_IA1 / E53_IS1 扩展板**。本目录是固件源码；SDK 中的实际构建目录为 `device/board/bearpi/bearpi_hm_nano_2/app/purrwatch_node/`。

**当前本地构建已包含 N1 环境采集与 N2 PIR 检测**：读取 SHT30 温湿度、BH1750 光照和 E53-IS1 PIR 活动状态并通过串口输出，不连接 Wi-Fi/SNTP/MQTT。此前 PR #5 的 MQTT 节点源码（`purrwatch_main.c`、`pw_net.c`、`pw_mqtt.c`）保留在本目录中，供后续 N5 阶段重新启用。

E53-IS1 PIR 用于感知监测区域内的运动活动，是 PurrWatch 智能家居自动化的活动感知输入；其采集结果未来可作为自动化规则的触发输入，并可结合 IA1 温度等环境数据判断是否满足空调等设备的控制条件。当前 N2 阶段仅完成 PIR 底层采集，不负责规则判断、MQTT 通信或空调控制。

> `firmware/esp32-s3-sensor/` 是项目书早期硬件方案留下的 ESP32-S3 骨架，不是当前实际运行硬件。

## 硬件与接线

| 项目 | 内容 |
|---|---|
| 主控 | BearPi-HM Nano 2，WS63E，OpenHarmony mini / LiteOS-M |
| 扩展板 | E53_IA1（智慧农业）、E53_IS1（人体红外感应） |
| 温湿度 | SHT30，7-bit I2C 地址 `0x44` |
| 总线 | I2C1，400 kHz，SDA = GPIO16，SCL = GPIO15，pin function 2 |
| 光照 | BH1750，7-bit I2C 地址 `0x23`（连续高分辨率模式，原始值 / 1.2 得 lux） |
| PIR 活动检测 | E53-IS1 D_OUT 接 GPIO10，普通 GPIO 输入、内部上拉；高电平 `MOTION`，低电平 `IDLE` |
| 扩展板其他器件 | E53_IA1 板载电机、E53-IS1 板载蜂鸣器（本项目均不使用） |
| 串口日志 | CH340，`COM3`，115200 bps（烧录时 BurnTool 使用 921600） |
| 网络 | 2.4 GHz 手机热点，手机、笔记本、开发板同一局域网 |

E53_IA1 与 E53_IS1 共用 E53 接口，当前一次插接一块；板载 I2C 上拉和 3.3V 电平沿用官方例程，不需要额外电平转换。IA1 + IS1 同时接入的联合测试推迟到 N4 多传感器整合阶段。

## 源码结构

| 文件 | 说明 |
|---|---|
| `app/purrwatch_node/n1_env_main.c` | **N1/N2 本地采集入口**：每秒一轮 SHT30 + BH1750 + IS1 PIR，串口输出 `[ENV] ...` 和 `[PIR] ...` |
| `app/purrwatch_node/bh1750.c/.h` | BH1750 最小驱动：0x23 地址、上电 + 连续高分辨率模式、两字节读取与 raw/1.2 换算；不在主循环等待 180ms |
| `app/purrwatch_node/is1_pir.c/.h` | E53-IS1 PIR 最小驱动：GPIO10 普通输入 + 内部上拉、1Hz 电平读取、`MOTION`/`IDLE`/`ERROR` 状态；不启用蜂鸣器/中断 |
| `app/purrwatch_node/sensor_transport.c/.h` | I2C1（GPIO15/16）初始化与 SHT30 传输层；转换等待使用 RTOS `osDelay` |
| `app/purrwatch_node/sensor_service.c/.h` | SHT30 一次测量事务与最近有效值状态（N1 直接复用） |
| `app/purrwatch_node/sht3x_codec.c/.h` | SHT3x 原始帧解码、CRC 校验（N1 直接复用） |
| `app/purrwatch_node/BUILD.gn` | N1/N2 构建配置：当前只编译本地采集 + SHT30/BH1750/IS1 PIR，不编译 MQTT/网络源码 |
| `app/purrwatch_node/purrwatch_main.c` | 原 MQTT 节点任务（N5 预留，当前本地构建不参与编译） |
| `app/purrwatch_node/pw_mqtt.c/.h` | 原本地 MQTT 3.1.1 客户端（N5 预留，当前本地构建不参与编译） |
| `app/purrwatch_node/pw_net.c/.h` | 原 Wi-Fi/SNTP 支持（N5 预留，当前本地构建不参与编译） |
| `app/purrwatch_node/purrwatch_config.example.h` | 原 MQTT 配置模板（N5 使用；本地采集阶段不需要真实配置） |
| `build/purrwatch_n2_is1_env.fwpkg` | 当前 N2 PIR 本地采集固件副本（本地生成，不提交 git） |
| `build/purrwatch_n1_env.fwpkg` | N1 本地采集历史固件副本（本地生成，不提交 git） |
| `build/purrwatch_env01_all.fwpkg` | 原 MQTT 节点固件副本（N5 参考，本地生成，不提交 git） |

## N1 本地环境采集（当前构建）

- **SHT30**：复用已有 SHT30 驱动，I2C1 地址 `0x44`；每轮执行单次高重复性测量（`0x24 0x00`）、20 ms 转换等待、6 字节读取和双 CRC 校验，按既有公式转换温湿度。
- **BH1750**：I2C1 地址 `0x23`；初始化发送上电命令 `0x01` 和连续高分辨率模式命令 `0x10`。首次转换需要最长约 180 ms（SDK 示例用 `usleep(180000)`）；N1 不等待阻塞，而是**每秒读一次连续模式的最新两字节结果**，第一轮采样在初始化 1 s 后开始。换算公式 `lux = raw / 1.2`。
- **异常处理**：
  - I2C1 初始化失败时，两个传感器均报 `ERR_NO_BUS`，不输出伪造数值；
  - SHT30 读写失败或 CRC 错误时输出 `sht30=ERR:<状态>`，温湿度显示 `--`，不复用旧值；
  - BH1750 读失败输出 `bh1750=ERR_READ`（光照 `--lux`），下一轮会尝试重新初始化（初始化成功当轮显示 `STARTING`，随后恢复读取）；`0xFFFF` 视为饱和异常 `ERR_SATURATED`，不当作 lux；
  - 单个传感器失败不影响另一个传感器的本轮采集。
- **串口日志**（115200，正常每秒一行）：

```text
[ENV] temp=25.0C humidity=49.7% light=569.2lux sht30=OK bh1750=OK
```

失败示例（软件故障注入测试时实际观察到）：

```text
[ENV] temp=25.6C humidity=48.3% light=--lux sht30=OK bh1750=ERR_READ
[ENV] temp=--C humidity=--% light=714.2lux sht30=ERR:READ bh1750=OK
```

- **N1 不启动 Wi-Fi/SNTP/MQTT**，因此不会向 Broker 上报，也不会受热点或 Broker 状态影响。

### 为什么不用 SDK 自带的 `mqtt_al`（N5 预留说明）

以下内容属于原 MQTT 节点设计，N1 本地采集构建不编译、不运行这些网络代码。本 SDK 预编译的 `libiot_link.a` 中，`mqtt_al_publish` 对 QoS0 遥测也会阻塞约 **1000 ms**，实测导致 1Hz 变成约 2s、5Hz 变成约 1.2s，无法满足契约。因此节点改用 `pw_mqtt.c` 直接走 lwIP socket 实现最小 MQTT 3.1.1 客户端，发布耗时实测为 0ms 级；不再依赖 `third_party/paho_mqtt` 和 `mqtt_al`，也避免了链接期 Paho 符号重复。

SDK 的 `lwip_sntp_start` 未编入当前镜像，所以 `pw_net.c` 里用 UDP/123 实现了非阻塞 SNTP 状态机，主服务器 `203.107.6.88`，备选 `119.29.28.28`。

## 通信行为（N5 预留，当前 N1 构建不启用）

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

## 配置（N5 预留）

N1 本地采集固件不需要 `purrwatch_config.h`，也不依赖热点。后续 N5 启用 MQTT 节点时，真实热点和 Broker 配置写在 `purrwatch_config.h`，**不进 git**，从模板复制并填写：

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
3. 本地采集阶段（N1/N2）无需准备 `purrwatch_config.h`（该文件仅 N5 MQTT 节点使用）。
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

当前 N2 本地采集固件副本为 `firmware/bearpi-hm-nano2/build/purrwatch_n2_is1_env.fwpkg`；N1 历史固件副本为 `build/purrwatch_n1_env.fwpkg`；原 MQTT 节点固件副本为 `build/purrwatch_env01_all.fwpkg`（SHA-256 见同目录 `.sha256` 文件）。不要直接从 `Z:` 映射路径选刚覆盖的文件，RaiDrive 可能仍缓存旧版本；烧录前核对文件大小和时间，或使用本地副本。

## 烧录

1. 打开 BurnTool，Setting 里波特率设 `921600`，端口选 `COM3`。
2. 选择本地固件：N2 本地采集选 `purrwatch_n2_is1_env.fwpkg`；N1 选 `purrwatch_n1_env.fwpkg`；N5 MQTT 节点选 `purrwatch_env01_all.fwpkg`。
3. 勾选 **Auto burn** 和 **Auto disconnect**。
4. 点 **Connect**，然后**短按一次开发板 Reset 键**进入下载握手。
5. 烧录完成后再次短按 Reset，运行新固件。

若出现 `CCWait zero ACK overtime`，说明下载模式握手超时：关闭/重开 BurnTool，重新选择 COM3 和固件，点 Connect 后立即短按 Reset；必要时重新插拔 USB。

## N1 本地采集板级验证记录

以下为 N1 本地采集固件在真实 BearPi-HM Nano 2 + E53_IA1 扩展板上的验证结果，不连接 Wi-Fi/SNTP/MQTT：

- 编译：`hb build -f` 构建成功，无新增警告。
- 正式固件：`purrwatch_n1_env.fwpkg`，大小 **1,492,908 bytes**。
- 连续运行：串口记录 **660 秒**，共输出 **660 行** `[ENV]` 采样日志，采样间隔均值 **1.0001 秒**，期间无错误/警告日志。
- SHT30：温度约 **23.8–25.0℃**，湿度约 **48.2–54.0%RH**，随环境正常变化。
- BH1750：正常环境光照约 **565–718 lux**；遮挡传感器后约 **0–5 lux**；手机手电筒照射时约 **4000–5100 lux**，移开后恢复正常读数。
- 传感器独立性：通过**受控软件故障注入**（仅在临时测试固件中注入错误，未修改正式源码，**不是真实硬件断线测试**）验证；SHT30 或 BH1750 任一方失败时，另一传感器仍正常输出，失败方输出 `--` 与明确错误状态，恢复后重新采集。
- 数据说明：温湿度尚未与标准仪表比对；BH1750 暗场未进行零值标定，以上读数不作为计量级准确值。

## N2 E53-IS1 PIR 本地采集板级验证记录

### 硬件与驱动

| 项目 | 内容 |
|---|---|
| 主控 | BearPi-HM Nano 2 |
| 扩展板 | E53-IS1 |
| D_OUT | GPIO10 |
| 有效电平 | 高电平 `MOTION`，低电平 `IDLE` |
| GPIO 配置 | 普通 GPIO、输入模式、内部上拉 |
| 采样方式 | 1Hz 轮询（不使用中断，不启用 IS1 蜂鸣器/PWM） |
| 驱动文件 | `app/purrwatch_node/is1_pir.c/.h` |

### 软件实现

- `is1_pir_init()` 依次执行 GPIO 初始化、功能复用、输入方向和内部上拉配置，每一步检查返回值，任一步失败返回 `IS1_PIR_ERR_INIT`。
- `is1_pir_read()` 读取 GPIO10 电平：高电平映射为 `MOTION`，低电平映射为 `IDLE`；参数为空返回 `IS1_PIR_ERR_ARGUMENT`，GPIO 读取失败或异常返回值返回 `IS1_PIR_ERR_READ`，不伪装为 `IDLE`/`MOTION`。
- PIR 与 I2C 采集解耦：`n1_env_main.c` 在 `sensor_board_init()` 之前无条件初始化 PIR；PIR 初始化、读取和错误处理不依赖 `bus_ready`，不影响 SHT30/BH1750 采集。
- 保留 N1 原有 `[ENV]` 日志格式、采样周期和异常处理；每轮 1 秒循环在 `[ENV]` 日志后输出独立的 `[PIR]` 日志。
- PIR 日志格式：
  - `[PIR] seq=12 state=IDLE gpio=10`
  - `[PIR] seq=13 state=MOTION gpio=10`
  - `[PIR] seq=14 state=ERROR reason=READ`
  - 初始化失败时循环记录 `[PIR] seq=... state=ERROR reason=INIT`，不输出缓存状态。
- `MOTION` 仅表示 PIR 检测到人体或热源活动，`IDLE` 表示未检测到活动，不代表“猫出现”或“猫离开”。

### 智能家居联动用途与当前边界

- E53-IS1 PIR 用于感知监测区域内的运动活动，是 PurrWatch 智能家居自动化的活动感知输入。
- PIR 采集结果未来可作为智能家居自动化规则的触发输入。
- 后续可将 PIR 活动状态与 IA1 温度等环境数据结合，判断是否满足空调等设备的自动化控制条件。
- 完整联动计划通过 MQTT 上报、后端自动化规则和设备控制接口实现。
- **当前 N2 阶段仅完成 PIR 底层采集**，不负责自动化规则判断、MQTT 通信或空调/其他设备控制。

技术边界：

- PIR 只能检测红外变化对应的运动，不能确认活动者是否为猫，也不能区分具体活动对象。
- PIR 不等于持续存在检测；日志中的 `MOTION`/`IDLE` 是当前采样时刻得到的数字状态，不等同于“有人/猫持续在场”。
- 当前 N2 尚未实现智能家居控制或空调自动开启功能，以上联动属于后续规划，不应视为已实现能力。

### 实板验证结果

验证环境：BearPi-HM Nano 2 + E53-IS1，串口 `COM3` 115200，当前仅插接 IS1（未连接 E53-IA1）。

- 固件：`purrwatch_n2_is1_env.fwpkg`，大小 **1,493,804 bytes**，SHA-256 `fcd00843f33ef76d886b22f033019f9be8dce2ba90d77250e6d400e4d12ceefd`。
- 编译：`hb build -f` 构建成功。
- 初始化：启动日志出现 `[PIR] init OK gpio=10`，GPIO10 初始化成功。
- 静止状态：复位后除 `seq=1` 单拍 `MOTION`（启动瞬态/复位时靠近）外，观测窗口内持续 `IDLE`，无持续误触发。
- 触发状态：手部/身体在传感器前方活动可稳定触发 `MOTION`。
- 恢复状态：停止活动并离开感应区域后恢复 `IDLE`，后续静止保持无再触发。
- 重复触发：连续 5 轮 `IDLE → MOTION → IDLE` 全部成功，无漏检、无卡死。
- 连续运行：串口记录 **660.1 秒**，共 **660 行** `[PIR]` 日志（`seq` 285–944 连续递增），状态全部为 `IDLE`，**0 ERROR**，无异常重启或卡死；采样周期约 **1 秒**。

### 验证限制

- D_OUT 静止和触发电压**未使用万用表测量**，电气安全裕量尚未直接确认。
- 本轮仅连接 E53-IS1，未同时连接 E53-IA1；IA1 + IS1 联合测试推迟到 N4 多传感器整合阶段。
- 当前 E53-IA1 未连接时 `[ENV]` 出现的 `sht30=ERR:CMD_WRITE` / `bh1750=ERR_WRITE` 属于预期现象，不属于 PIR 故障。
- PIR 预热时间、探测范围和环境适应性尚未形成计量级标定结果。

## 原 MQTT 节点固件板级验证记录（2026-12-23，PR #5）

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
- N1 本地采集固件已接入 E53_IA1 的 BH1750 光照（见上节）；N2 本地采集固件已接入 E53_IS1 PIR（见 N2 节）；原 MQTT 节点尚未接入光照和 PIR（N5 集成）；SF1 烟雾、SC2 六轴等其他扩展板未写固件。
- 无称重传感器，`food_g`/`water_g` 为 `null`，进食饮水联动未在实物上实现。
- 后台 main 已具备 MQTT 订阅和遥测入库（`PURRWATCH_MQTT_ENABLED=true`）；本次已验证真实节点遥测可入库并经 `/api/telemetry/latest` 查询，但前端页面展示、`status`/LWT 离线状态在后台侧的持久化行为尚未核对。
- 当前时间戳来自公共 SNTP；若热点无外网，需要与后台约定局域网对时方式。
