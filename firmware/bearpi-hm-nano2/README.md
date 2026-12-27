# BearPi-HM Nano 2 传感器节点（PurrWatch）

实际硬件固件：**BearPi-HM Nano 2（WS63E）+ E53_IA1 / E53_IS1 / E53_SF1 扩展板**。本目录是固件源码；SDK 中的实际构建目录为 `device/board/bearpi/bearpi_hm_nano_2/app/purrwatch_node/`。

**当前源码包含 N1 环境采集、N2 PIR 检测、N3 SF1 驱动、N4 统一采集帧/软件模拟称重，以及 N5-C/N5-D 可选联网构建（IA1/IS1/SF1）**：默认 `n5_net=false` 时仍为离线本地采集；设置 `n5_net=true` 仅允许 IA1（`env-01`）、IS1（`pir-01`）、SF1（`smoke-01`）单板联网，`ALL` 禁止联网。N5 已完成三板并发、热点断线恢复与 Mosquitto 重启恢复实板验证；N6-D 已完成三板同时在线 10 分钟、单节点隔离恢复、Mosquitto/后端重启与前端真实数据联调。架构/协议/限制与证据索引见 `docs/experiments/n5-network-delivery.md`、`docs/experiments/n5-evidence-index.md` 和 `docs/experiments/n6-d-integration-recovery-report.md`；下文涉及“N5 预留/旧 MQTT 节点”的内容为历史记录。PR #5 的旧节点任务 `purrwatch_main.c` 仍不参与 N5-C/D 单板构建。

E53-IS1 PIR 用于感知监测区域内的人体/热源活动，是 PurrWatch 智能家居自动化的活动感知输入；其采集结果可作为自动化规则输入，并可结合 IA1 温度等环境数据判断是否满足空调等设备的控制条件。N5/N6 已将 PIR 状态经 MQTT 上送后端，但 PIR 仍**不是猫识别/猫在场/猫行为识别**。当前 N2 阶段记录仅完成 PIR 底层采集，不负责规则判断、MQTT 通信或空调控制。

E53-SF1 的 MQ-2 当前仅按 ADC Channel 5 读取 `IoTAdcRead()` 返回的平均电压值（mV，非原始 ADC 码），作为未经标定的原始 ADC 读数上报（`smoke_mv`），不换算 ppm、不触发烟雾报警，也不发送 `smoke_alarm`。SF1 蜂鸣器默认 OFF；N5-H 实板验证已完成单次约 500ms 发声与自动关闭，但现有 SDK/驱动 PWM group 释放限制导致第一次 OFF 后第二次启动返回 `START_FAILED`，连续多次触发和发声期间主动 `BUZZER_OFF` 尚未通过实板验证，不能视为完整蜂鸣器报警能力。N3 ADC 读取链路已通过 N3-H / N3-O / N3-S1 / N3-T 系列 SDK 补丁修复，并在正式固件上完成普通室内环境实板采样（`beep=OFF`）；烟雾、PPM 标定及电气参数仍未验证。

> 项目书早期硬件方案留下的 ESP32-S3 遗留骨架已按 N6-G 最终决策移除；当前实际运行硬件为三块 BearPi-HM Nano2。

## 硬件与接线

| 项目 | 内容 |
|---|---|
| 主控 | BearPi-HM Nano 2，WS63E，OpenHarmony mini / LiteOS-M |
| 扩展板 | E53_IA1（智慧农业）、E53_IS1（人体红外感应）、E53_SF1（烟雾/可燃气体与蜂鸣器） |
| 温湿度 | SHT30，7-bit I2C 地址 `0x44` |
| 总线 | I2C1，400 kHz，SDA = GPIO16，SCL = GPIO15，pin function 2 |
| 光照 | BH1750，7-bit I2C 地址 `0x23`（连续高分辨率模式，原始值 / 1.2 得 lux） |
| PIR 活动检测 | E53-IS1 D_OUT 接 GPIO10，普通 GPIO 输入、内部上拉；高电平 `MOTION`，低电平 `IDLE` |
| SF1 MQ-2 | 软件使用 ADC Channel 5（SDK 源码注释对应 GPIO12；旧资料 GPIO13/ADC6 为旧平台资料）；`IoTAdcRead()` 返回平均电压 mV（0–3600 mV，非原始 ADC 码）；物理 GPIO12 映射与电气兼容性待实板确认 |
| SF1 蜂鸣器 | GPIO11 / PWM3，SDK 参数 50% 占空比、4000 Hz；默认 OFF；N5-H 已验证单次约 500ms 发声/自动关闭，第二次启动受 PWM group 释放限制返回 `START_FAILED`，重复触发/中途关闭未验证 |
| 扩展板其他器件 | E53_IA1 板载电机、E53_IS1 板载蜂鸣器（本项目不使用）；E53_SF1 蜂鸣器驱动默认关闭，不作为完整报警能力 |
| 串口日志 | CH340，`COM3` / `COM4` / `COM5`，115200 bps（烧录时 BurnTool 使用 921600；COM 号仅代表本次 N4 测试环境） |
| 网络 | 2.4 GHz 手机热点，手机、笔记本、开发板同一局域网 |

单块主控通过 E53 接口一次插接一块扩展板；N4 使用三块相互独立的 BearPi-HM Nano2 主控分别连接 E53-IA1、E53-IS1、E53-SF1，三块主控之间 GPIO 不共享。每块扩展板的板载 I2C 上拉和 3.3V 电平沿用官方例程，不需要额外电平转换。

## 源码结构

| 文件 | 说明 |
|---|---|
| `app/purrwatch_node/n1_env_main.c` | **N1/N2/N3/N4 本地采集入口**：按板型配置初始化对应扩展板、每秒一轮采集 + 软件模拟重量，串口输出 `[ENV]`/`[PIR]`/`[SF1]`/`[N4]` |
| `app/purrwatch_node/n4_board_config.h` | N4 板型编译配置头：`N4_BOARD_IA1`/`IS1`/`SF1`/`ALL` 选择与冲突校验 |
| `app/purrwatch_node/sensor_frame.c/.h` | N4 统一采集帧：字段级 `valid/source/status`、时间、PIR/MQ-2/模拟重量及蜂鸣器状态 |
| `app/purrwatch_node/weight_sim.c/.h` | N4 纯软件模拟称重：FOOD/WATER 双通道、去皮、模拟标定、来源固定 `SIMULATED` |
| `app/purrwatch_node/bh1750.c/.h` | BH1750 最小驱动：0x23 地址、上电 + 连续高分辨率模式、两字节读取与 raw/1.2 换算；不在主循环等待 180ms |
| `app/purrwatch_node/is1_pir.c/.h` | E53-IS1 PIR 最小驱动：GPIO10 普通输入 + 内部上拉、1Hz 电平读取、`MOTION`/`IDLE`/`ERROR` 状态；不启用蜂鸣器/中断 |
| `app/purrwatch_node/e53_sf1.c/.h` | E53-SF1 最小驱动：ADC Channel 5 读取（`adc_mv` 与错误状态）、GPIO11/PWM3 蜂鸣器控制（初始化默认 OFF，支持 ON/OFF/状态查询）；不做 ppm 换算和自动报警 |
| `app/purrwatch_node/sensor_transport.c/.h` | I2C1（GPIO15/16）初始化与 SHT30 传输层；转换等待使用 RTOS `osDelay` |
| `app/purrwatch_node/sensor_service.c/.h` | SHT30 一次测量事务与最近有效值状态（N1 直接复用） |
| `app/purrwatch_node/sht3x_codec.c/.h` | SHT3x 原始帧解码、CRC 校验（N1 直接复用） |
| `app/purrwatch_node/BUILD.gn` | N1–N5 构建配置：GN 参数 `n4_board=IA1/IS1/SF1/ALL` 选择板型；`n5_net=true`（仅 IA1/IS1/SF1）启用 Ring/Payload/Policy/Identity/网络任务，默认关闭 |
| `include/n5_payload.h`、`src/n5_payload.c` | N5-B 板型无关遥测映射：仅 HARDWARE 有效字段，`food_g`/`water_g` 固定 null，未同步时省略 `ts_ms`，禁止 PPM/`smoke_alarm` |
| `include/n5_ring.h`、`src/n5_ring.c` | N5-B 固定容量 16 帧 Ring Buffer，按值保存统一帧，满队列 drop-newest 并累计 dropped |
| `include/n5_policy.h`、`src/n5_policy.c` | N5-C 退避（2s→30s 上限）与 32 位回绕安全超时判断 |
| `include/n5_identity.h`、`src/n5_identity.c` | N5-D 板型 Node ID/Topic/Client ID（MAC 或 fallback）构造 |
| `include/n5_net.h`、`src/n5_net.c` | N5-C/D 独立网络任务：Wi-Fi/DHCP/SNTP/MQTT/心跳/重连/Ring 消费 |
| `app/purrwatch_node/purrwatch_main.c` | 旧 MQTT 节点任务（历史参考，不参与 N5-C/D 单板构建） |
| `app/purrwatch_node/pw_mqtt.c/.h` | 非阻塞 MQTT 3.1.1 客户端（N5-C/D 联网构建链接；不依赖 Paho） |
| `app/purrwatch_node/pw_net.c/.h` | Wi-Fi/DHCP 重连与非阻塞 SNTP 支持（N5-C/D 联网构建链接） |
| `app/purrwatch_node/purrwatch_config.example.h` | 配置模板（占位符；真实 `purrwatch_config.h` 被 `.gitignore` 忽略，不提交） |
| `build/n4f/purrwatch_n4_ia1.fwpkg` 等 | N4 四种板型正式固件本地归档（IA1/IS1/SF1/ALL，本地生成，不提交 git） |
| `build/purrwatch_n4_sensor_integration.fwpkg` | N4-D 早期统一构建固件历史副本（本地生成，不提交 git） |
| `build/purrwatch_n3_sf1_env.fwpkg` | N3 阶段 SF1 驱动本地采集固件副本（含 N3-T ADC FIFO 修复，本地生成，不提交 git） |
| `build/purrwatch_n2_is1_env.fwpkg` | N2 PIR 本地采集历史固件副本（本地生成，不提交 git） |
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

## 通信行为（N5-C/D 联网构建；默认 N4 离线构建不启用）

> N5 最终行为与多板差异以 `src/n5_net.c`/`src/n5_payload.c`/`src/n5_identity.c` 和 `docs/experiments/n5-network-delivery.md` 为准；下方旧节点示例描述仅保留历史参考。

节点 ID：IA1=`env-01`、IS1=`pir-01`、SF1=`smoke-01`（`ALL`=`all-01` 禁止联网）；主题前缀：`pet`。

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
- N5-C/D 中 `PublishTelemetry()` 仅在 `PwTimeIsSynced()` 为真时写入 `ts_ms`；首次同步前 N5 payload **省略 `ts_ms`**（不再回退到启动时钟 `gettimeofday` 伪造 Unix 时间），后端回退到服务器接收时间。同步后以“SNTP 基准 + 单调 uptime”生成真实 Unix 毫秒。
- **已知限制**：Ring 中缓存帧在重连后补发时，`PublishTelemetry()` 会按发布时刻调用 `PwEpochMs()` 覆盖 `ts_ms`，因此补发帧时间戳接近恢复发布时间而非原始采样时刻；帧内 `uptime_ms` 已保留采样单调时刻但当前未用于换算。评估结论见 `docs/experiments/n5-ef-final-report.md`。
- `PwEpochMs()` 带单调保护；SNTP 首次同步成功后停止轮询（无运行期再同步）。
- LWT 的 `online:false` 报文中的 `ts_ms`（若同步后建立连接）是建立连接时的值，不是断开时刻；N5-D 固件尚未独立实测 LWT 异常断开路径，热点断线与 Mosquitto 重启恢复已通过。

## 配置（N5 IA1/IS1/SF1 联网构建）

N4 本地采集固件不需要 `purrwatch_config.h`，也不依赖热点。N5-C/D IA1/IS1/SF1 联网构建需要真实热点和 Broker 配置，写在 `purrwatch_config.h`（已被 `.gitignore` 忽略，**不进 git**），从模板复制并填写：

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
3. 本地采集阶段（N1/N2/N3/N4 默认离线构建）无需准备 `purrwatch_config.h`；N5-C/D 联网构建需要该文件（仅本地存在，不提交）。
4. 构建：

```bash
export PATH=$HOME/tools:$HOME/tools/cc_riscv32_musl/bin:$HOME/.local/bin:$PATH
cd ~/project/bearpi-hm_nano_2
# N4/默认离线构建
hb build -f
# N5-C/D 单板联网构建（仅 IA1/IS1/SF1 允许；ALL 禁止 n5_net=true）
hb build -f --gn-args 'n4_board="IA1" n5_net=true'
hb build -f --gn-args 'n4_board="IS1" n5_net=true'
hb build -f --gn-args 'n4_board="SF1" n5_net=true'
```

产物：

```text
out/bearpi_hm_nano_2/bearpi_hm_nano_2/ws63-liteos-app/ws63-liteos-app_all.fwpkg
```

N4 四种板型正式固件归档为 `firmware/bearpi-hm-nano2/build/n4f/purrwatch_n4_{ia1,is1,sf1,all}.fwpkg`（SHA-256 见下节 N4 归档表及同目录 `.sha256` 文件）；N4-D 历史统一构建固件副本为 `firmware/bearpi-hm-nano2/build/purrwatch_n4_sensor_integration.fwpkg`（大小 **1,501,548 bytes**，SHA-256 `6929608ad6b4b11def08f22f54ccd2d6067dc57807c33ed11f9aa274c01a93d7`）；N3 阶段固件副本为 `firmware/bearpi-hm-nano2/build/purrwatch_n3_sf1_env.fwpkg`（含 N3-T ADC FIFO 修复，大小 **1,498,028 bytes**，SHA-256 `d33139d0ec63949203536b68ad9f5e81f13a77c6d8497b6aec548878bc4ad4a8`）；N2 历史固件副本为 `build/purrwatch_n2_is1_env.fwpkg`；N1 历史固件副本为 `build/purrwatch_n1_env.fwpkg`；原 MQTT 节点固件副本为 `build/purrwatch_env01_all.fwpkg`（SHA-256 见同目录 `.sha256` 文件）。旧 N3 固件保留为 `build/purrwatch_n3_sf1_env_n3s2.fwpkg` 和 `build/purrwatch_n3_sf1_env_n3o.fwpkg`。不要直接从 `Z:` 映射路径选刚覆盖的文件，RaiDrive 可能仍缓存旧版本；烧录前核对文件大小和时间，或使用本地副本。

## 烧录

1. 打开 BurnTool，Setting 里波特率设 `921600`，端口选 `COM3`。
2. 选择本地固件：N3 选 `purrwatch_n3_sf1_env.fwpkg`；N2 选 `purrwatch_n2_is1_env.fwpkg`；N1 选 `purrwatch_n1_env.fwpkg`；N5 MQTT 节点选 `purrwatch_env01_all.fwpkg`。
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

## N3 E53-SF1 MQ-2 与蜂鸣器驱动验证记录

### 硬件映射依据

- **MQ-2 ADC Channel 5**：官方 SDK `C1_e53_sf1_mq2/src/E53_SF1.c:37` 和 `D6_iot_cloud_oc_smoke/src/E53_SF1.c:37` 均定义 `#define ADC_CHANNEL 5 // 对应GPIO12`，并调用 `IoTAdcRead(ADC_CHANNEL, ...)`；WS63 `adc_porting.h` 的合法通道为 `0–5`，不存在 ADC Channel 6。
- **GPIO12 映射待实物确认**：SDK 源码注释记录 Channel 5 对应 GPIO12；旧版 `C1_e53_sf1_mq2/README.md` 的 GPIO13 / ADC Channel 6 来自旧款 Hi3861 资料，与当前 WS63 通道定义冲突。当前 SDK 与公开资料中未找到可独立确认 Nano2 E53 接口 VALUE_ADC ↔ GPIO12 的官方引脚表或板级原理图，需 N4/后续实板通断或响应测试确认。
- **官方接线与电气兼容性未确认**：现有官方 SDK 示例仅给出 `IoTAdcRead` 通道与蜂鸣器引脚代码，未提供 E53-SF1 板载分压/钳位电路或 Nano2 ADC 输入允许电压说明；因此不能仅凭通道映射认定 VALUE_ADC 可直接安全接入 ADC。
- **蜂鸣器 GPIO11 / PWM3**：C1 与 D6 两份 SDK 示例均使用 `E53_SF1_BEEP_GPIO 11`、`PWM_PORT_PWM3 3`、占空比 50、频率 4000 Hz，并通过 `IoTGpioSetFunc(11, IOT_GPIO_FUNC_GPIO_11_PWM3_OUT)` 复用；`iot_gpio_ex.h` 中 GPIO11 的 PWM3_OUT 枚举与此一致。

### 软件实现

- **MQ-2 ADC**：`e53_sf1_read_adc()` 固定使用 ADC Channel 5，调用 `IoTAdcRead(5, &data, IOT_ADC_EQU_MODEL_8, IOT_ADC_CUR_BAIS_DEFAULT, 0xff)`；参数指针为空返回 `E53_SF1_ERR_ARGUMENT`，读取失败返回 `E53_SF1_ERR_ADC_READ`，超过 3600 mV 量程返回 `E53_SF1_ERR_ADC_RANGE`，失败不写入或伪造 0 mV。
  - 已核对 WS63 板级 HAL 源码：`hal_iot_adc.c` 的 `test_adc_callback()` 对底层 HAL 返回的采样值求平均，`hal_adc_v154.c` 已用 14-bit 原始码按 `VOLTAGE_UPPER_LIMIT 3600` 换算为 mV，因此 `IoTAdcRead()` 输出的已经是平均电压 mV，**不是原始 ADC 码**。
  - 驱动结构体因此只保留准确字段 `adc_mv`，不提供伪造的 `raw` 字段，也不再次换算；日志同步改为 `adc_mv=...`。
  - ADC API 仅在任务上下文调用；未实现 ppm 换算，未复用 SDK 的 `GetMQ2PPM()` 或 `MQ2PPMCalibration()`。
- **蜂鸣器**：`e53_sf1_beep_init()` 依次初始化 GPIO11、PWM3 和输出方向，每一步检查返回值，初始化后调用停止接口确保默认 OFF；`e53_sf1_beep_set()` 提供 ON/OFF 控制，重复设置当前状态直接返回成功以避免重复启动，使用 `IoTPwmStart(3, 50, 4000)` / `IoTPwmStop(3)`。未实现自动烟雾报警规则，主程序不主动开启蜂鸣器。
- **整合方式**：`n1_env_main.c` 在任务启动时独立初始化 SF1 蜂鸣器，每秒读取一次 ADC 并输出独立 `[SF1]` 日志；保留原有 `[ENV]`、`[PIR]` 日志和调度周期，ADC 错误不影响 N1/N2 采集；未新增第二个 `APP_FEATURE_INIT`。
- 日志示例：

```text
[SF1] seq=12 adc_mv=1234 adc=OK beep=OFF
[SF1] seq=13 adc_mv=-- adc=ERROR reason=ADC_READ beep=OFF
[SF1] seq=14 adc_mv=-- adc=ERROR reason=ADC_RANGE beep=OFF
```

### SDK ADC 修复记录

- **N3-F 诊断**：定位到 SDK ADC 校准换算在 `data_s == 0` 分支使用无符号相减导致下溢，以及 `hal_iot_adc.c` 对初始化、扫描、校准和等待超时错误传播不完整。
- **N3-H（历史补丁）**：`patches/sdk-adc-v154-calibration-fix.patch` 修复校准换算、范围检查、错误传播、回调平均与等待超时；该补丁已被后续 N3-O 兼容补丁包含，仅在追溯 N3-H 时使用，不能叠加在 N3-O 补丁之上。
- **N3-O 兼容修复**：`patches/sdk-adc-v154-n3o-compatible-fix.patch` 对齐当前 WS63 SDK 的实际 ADC FIFO/回调语义：FIFO 有效长度改为 2、回调使用返回的全部有效样本求平均、`equ_model_sel` 使用八样本平均模式、`rxintsize` 水线改为 `0x6`，并按 SDK 实际 `data_b` 有符号偏移格式完成校准电压换算与错误返回。
- **N3-S1 电源周期修复**：`patches/sdk-adc-v154-n3s-power-cycle-fix.patch` 在 `IoTAdcRead()` 中检查 ADC 是否已由本调用上电拥有，结束或失败时仅在本调用拥有电源时关闭 ADC，并校验清理状态和错误传播，避免 ADC 电源状态残留。
- **N3-T FIFO 计数修复**：临时 `[ADCDBG]` 诊断确认中断持续触发且 FIFO 中存在 Channel 5 有效样本，但空 FIFO 的重复 IRQ 会执行 `g_fifo_data_cnt = index`（`index == 0`）把最近一次有效计数清零，造成间歇性 `fifo_count == 0` 和 `ADC_READ`。`patches/sdk-adc-v154-n3t-fifo-count-fix.patch` 仅在 `index > 0` 时更新计数，并在中断保护下快照 FIFO 计数与 FIFO 字后再解析、在扫描配置时加中断保护清零计数。
- 正式 SDK 最终补丁顺序（从原始 SDK commit `d8da441c85f2a5c38c5438bc63baa3116f1399bb` 基线开始）：先应用 `sdk-adc-v154-n3o-compatible-fix.patch`，再应用 `sdk-adc-v154-n3s-power-cycle-fix.patch`，最后应用 `sdk-adc-v154-n3t-fifo-count-fix.patch`；详细说明和文件哈希见 `patches/README.md`。

### 构建与验证结果

- 编译：`hb build -f` 构建成功，退出码 0，无新增编译警告或错误（2026-12-24T00:44:49-08:00 ~ 2026-12-24T00:45:59-08:00）。
- 正式固件：`purrwatch_n3_sf1_env.fwpkg`，大小 **1,498,028 bytes**，SHA-256 `d33139d0ec63949203536b68ad9f5e81f13a77c6d8497b6aec548878bc4ad4a8`。
- 实板烧录：2026-12-24 使用 BurnTool 烧录正式固件成功（`16:47:03 ~ 16:47:35`，COM3，921600）。
- 启动初始化：串口输出 `[SF1] init OK adc_ch=5 beep=OFF`。
- 普通室内空气 ADC 连续采样：启动后 `seq=1~10` 共 **10 次读取全部成功**，`adc=OK`、`ADC_READ=0`、`ADC_RANGE=0`，读数范围 **86–87 mV**（10 次依次为 87、87、87、87、87、87、87、87、86、87 mV，平均 86.9 mV）；期间蜂鸣器全部 `beep=OFF`，未观察到重启、卡死或串口中断。
- 历史测试固件：用于定位的 `purrwatch_n3_sf1_adcdbg.fwpkg`（SHA-256 `9bbee2c485aaa55e00db052d6b4ab82d9ee6fd8f39e2e46a940e7fee7cfaae15`）仅用于临时 `[ADCDBG]` 诊断；用于验证 FIFO 计数修复的 `purrwatch_n3_sf1_fifocount.fwpkg`（SHA-256 `08ffa27604cfabadb67b63300b03814a3dff40ec372194dcb76d2d4a384939d5`）10/10 成功；最终正式固件均不包含 `[ADCDBG]` 调试日志。
- N1/N2 回归：**仍推迟至 N4 统一安排**；N3 阶段未重新烧录、未重新测试 SHT30/BH1750/PIR，不将 N1/N2 标记为通过或失败，仅确认 N3 源码编译通过且未改动 N1/N2 采集实现。
- 烟雾报警测试：**未进行**；未制造烟雾、未使用明火或可燃气体。
- 蜂鸣器实物响声测试：**NOT_TESTED**；仅完成驱动代码、接口返回值和默认关闭状态验证，未执行可能造成持续鸣叫的测试。

### 尚未验证的硬件限制

- VALUE_ADC 静止和烟雾条件下实际电压未用仪表测量，电气安全裕量未直接确认。
- Nano2 ADC 输入允许电压、E53-SF1 板载分压/钳位电路尚未确认；不能保证当前 VALUE_ADC 可安全直接接入 ADC。
- GPIO12 与 ADC Channel 5 的实物映射尚未通过通断或响应测试确认；N1/N2/N3 多扩展板整合回归统一推迟至 N4。
- MQ-2 预热时间、漂移、探测范围和响应特性未标定；未完成 PPM 标定，不将 ADC 电压当作烟雾浓度，也不宣称认证烟雾报警能力。
- 蜂鸣器仅完成 GPIO11/PWM3 软件接口，实际响声尚未验证（N3 阶段历史结论；N5-H 后续已实板验证单次约 500ms 发声与自动关闭，但二次启动受 PWM group 限制返回 `START_FAILED`，重复触发/中途关闭仍未验证）。

## N4 统一采集帧、板型配置与实板验证记录

### N4 阶段完成情况

| 阶段 | 内容 | 结果 |
|---|---|---|
| N4-A | 硬件与 SDK 只读审查 | READY |
| N4-B | 统一数据帧、模拟称重模块 | ACCEPTED |
| N4-C | 主任务集成与蜂鸣器状态管理 | ACCEPTED |
| N4-D | SDK 同步与正式构建 | ACCEPTED |
| N4-E | 板型隔离配置 | ACCEPTED |
| N4-F | 四种板型正式构建 | BUILD_PASSED |
| N4-G-1 | 三块主控串口映射 | ACCEPTED |
| N4-G-2 | 三块主控正式固件烧录 | ACCEPTED |
| N4-G-3 | 三块主控实板验证 | PASSED |

### 1. 硬件拓扑（三块独立主控）

N4 验证使用三块相互独立的 BearPi-HM Nano2 主控，各自通过 USB 连接电脑并分别连接一块 E53 扩展板，三块主控之间 GPIO/电源不共享。

| 主控 | 扩展板 | 当前串口 | 对应固件 |
|---|---|---|---|
| BearPi A | E53-IA1 | COM3 | `purrwatch_n4_ia1.fwpkg` |
| BearPi B | E53-IS1 | COM4 | `purrwatch_n4_is1.fwpkg` |
| BearPi C | E53-SF1 | COM5 | `purrwatch_n4_sf1.fwpkg` |

说明：

- COM3/COM4/COM5 仅代表本次测试环境的串口映射；重新插拔 USB、更换电脑或调换 USB 口后 COM 号可能变化，烧录前需重新核对串口对应关系。
- E53-IA1 使用 I2C1（SDA=GPIO16、SCL=GPIO15），不初始化 GPIO11/PWM3；E53-IS1 仅使用 PIR GPIO10，不初始化 GPIO11/PWM3；E53-SF1 使用 ADC Channel 5 与 GPIO11/PWM3 蜂鸣器，默认 OFF。
- `ALL` 配置仅用于兼容原有全量初始化/采集行为，不应作为单板型主控的默认烧录固件；单板烧录必须使用对应 `IA1`/`IS1`/`SF1` 固件。

### 2. 板型固件构建

`app/purrwatch_node/BUILD.gn` 通过 GN 参数 `n4_board`（默认 `ALL`）选择板型，并传递 `N4_BOARD_SELECTED` 和 `N4_BOARD_<板型>` 编译宏；`n4_board_config.h` 校验非法配置、互斥板型宏及默认兼容配置。

```bash
# IA1：仅初始化 SHT30、BH1750
hb build -f --gn-args 'n4_board="IA1"'

# IS1：仅初始化 PIR GPIO10
hb build -f --gn-args 'n4_board="IS1"'

# SF1：仅初始化 MQ-2 ADC Channel 5 和蜂鸣器（默认 OFF）
hb build -f --gn-args 'n4_board="SF1"'

# ALL：兼容 N4-D 原有全量初始化/采集行为
hb build -f --gn-args 'n4_board="ALL"'
```

板型隔离规则：

- IA1 固件不初始化 PIR GPIO10、SF1 ADC、GPIO11/PWM3；未连接字段保持 `valid=0, source=NONE, status=-1000`；
- IS1 固件不初始化 IA1 I2C/BH1750、SF1 ADC、GPIO11/PWM3；
- SF1 固件不初始化 IA1 I2C/BH1750、IS1 PIR；蜂鸣器初始化后默认 OFF，主任务不调用开启接口；
- ALL 保留 N4-D 原有全量配置，仅用于兼容对比。

### 3. 正式固件归档

N4-F 在正式 SDK `/home/bearpi/project/bearpi-hm_nano_2` 中使用 `hb build -f` 依次构建四种配置，均退出码 0、`build success`，归档目录为 `firmware/bearpi-hm-nano2/build/n4f/`：

| 固件 | 大小（bytes） | SHA-256 |
|---|---:|---|
| `purrwatch_n4_ia1.fwpkg` | 1,495,916 | `eafb38f7ab3dd72aef75f0b8c45abc876a0888d8bdddb7f54f376a772d9e9113` |
| `purrwatch_n4_is1.fwpkg` | 1,491,756 | `2cd4a843e709d194dd96f13c95dce602c1b2c139ab31e1b1d39f66e260eeb0c9` |
| `purrwatch_n4_sf1.fwpkg` | 1,495,404 | `4d53bc6e07bb632a1e90a2ad6dbd9df4d477310aff27f9a41480e4f8298de17c` |
| `purrwatch_n4_all.fwpkg` | 1,501,612 | `5a4ffffdf1f5736017742b62e67e707f8935389b25e302a39404115e716e4029` |

说明：

- 上述固件及构建日志属于本地归档产物，位于 `.gitignore` 忽略的 `firmware/bearpi-hm-nano2/build/`，**不提交 Git**；
- N4-D 历史构建固件 `build/purrwatch_n4_sensor_integration.fwpkg`（SHA-256 `6929608ad6b4b11def08f22f54ccd2d6067dc57807c33ed11f9aa274c01a93d7`）保留未覆盖；
- 四种配置的最终镜像符号检查确认：IA1 仅链接 IA1 相关符号，IS1 仅链接 PIR 相关符号，SF1 仅链接 SF1 相关符号，ALL 保留全量符号；`e53_sf1_beep_set` 主任务均不调用。

### 4. 统一数据帧与模拟称重

- 统一采集帧 `pw_sensor_frame_t` 包含 `seq`、`uptime_ms`、`ts_ms`、`time_valid`；各传感器字段独立维护 `valid`、`source`、`status`。
- 当前本地固件不连接 SNTP/RTC，`ts_ms=0`、`time_valid=0`；`uptime_ms` 为启动后单调毫秒数。
- 温度、湿度、光照、PIR、MQ-2 ADC、蜂鸣器状态按实际采集结果标记来源为 `HARDWARE`；失败字段 `valid=0`，不复用旧值，未连接字段保持 `valid=0, source=NONE, status=-1000`。
- FOOD/WATER 重量由 `weight_sim` 纯软件模拟，来源固定为 `SIMULATED`；默认空载，不代表真实称重传感器测量，不接入 HX711。
- PIR 仅表示人体/热源活动，**不能表述为猫个体在场检测**。
- MQ-2 仅报告 ADC 电压 `mq2_adc_mv`（mV），不换算 PPM，不作气体浓度或安全阈值判断。

### 5. 蜂鸣器安全说明

- SF1 蜂鸣器初始化后默认 OFF；`e53_sf1_beep_set(ON/OFF)` 提供显式开关接口，`e53_sf1_beep_get_state()` 返回驱动实际维护状态。
- 当前 N4 主任务只调用初始化和状态查询，未调用蜂鸣器 ON 接口；N4-G-3 实板测试全程 `beep=OFF`，未测试声音。
- 本阶段未实现自动报警联动；不得宣称蜂鸣器报警功能已完成。

### 6. 实板验证结果（N4-G-3）

三块主控分别使用对应单板固件完成验证：

- **BearPi A / E53-IA1 / COM3**：连续采集 330 秒，330/330 有效样本；温度 24.8～25.5℃，湿度 53.1～59.8%RH，光照 5.0～5699.2 lux；遮挡光敏窗口时降至约 5～7.5 lux，移开后恢复，普通手电筒照射时上升至最高 5699.2 lux；温湿度/光照字段均为 `valid=1, source=HARDWARE`。
- **BearPi B / E53-IS1 / COM4**：连续静止约 30.6 秒无误触发；5 轮人体活动均完成 `IDLE → MOTION → IDLE` 触发和恢复，51/51 有效样本，PIR 字段 `valid=1, source=HARDWARE`。
- **BearPi C / E53-SF1 / COM5**：连续采集 605 秒，605/605 ADC 读取成功（`adc=OK`），无 ADC 错误；读数 72～76 mV，平均 73.66 mV；蜂鸣器 605/605 样本保持 OFF，未出现 `beep=ON`。
- 三块板统一帧均满足：`seq` 连续递增、`uptime_ms` 单调递增、`time_valid=0`、FOOD/WATER 为 `SIMULATED`、未连接外设字段为 `valid=0, source=NONE`；IA1/IS1 未出现 SF1/蜂鸣器有效数据，SF1 未出现 IA1/PIR 有效数据；未观察到重启、卡死或串口中断。

### 7. 尚未完成的验证

- MQ-2 烟雾、明火、可燃气体报警测试及 R0/PPM 标定未执行；
- 蜂鸣器实际声音、音量及自动报警联动未验证；
- PIR 猫个体在场识别未实现，仅验证人体/热源活动；
- 真实重量传感器（HX711）测量、去皮/标定未实现，当前重量为 `SIMULATED` 软件模拟；
- VALUE_ADC 电气安全、GPIO12 与 ADC Channel 5 物理映射、E53-SF1 分压/钳位电路专项验证未完成；
- 小时级老化测试未执行；
- N1/N2/N3 历史回归尚未在 N4 阶段重新执行。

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
- N1 本地采集固件已接入 E53_IA1 的 BH1750 光照（见上节）；N2 本地采集固件已接入 E53_IS1 PIR（见 N2 节）；N3 本地采集固件已实现 E53_SF1 MQ-2 ADC 读取与蜂鸣器驱动，ADC 普通室内空气连续读取已通过实板验证（见 N3 节），蜂鸣器响声、烟雾/PPM 及电气参数仍未验证（N5-H 后续补充单次发声验证及二次启动限制；N5/N6 已接入 IA1/PIR/SF1 联网与三节点联调）；SC2 六轴等其他扩展板未写固件。
- 无称重传感器，`food_g`/`water_g` 为 `null`，进食饮水联动未在实物上实现。
- 后台 main 已具备 MQTT 订阅和遥测入库（`PURRWATCH_MQTT_ENABLED=true`）；本次已验证真实节点遥测可入库并经 `/api/telemetry/latest` 查询，但前端页面展示、`status`/LWT 离线状态在后台侧的持久化行为尚未核对。
- 当前时间戳来自公共 SNTP；若热点无外网，需要与后台约定局域网对时方式。
