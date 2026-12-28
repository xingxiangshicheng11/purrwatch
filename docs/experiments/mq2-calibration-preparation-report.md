# MQ-2 标定专项 M1/M2：采集链路审查与洁净空气基线测试准备报告

- 日期：2026-12-27
- 阶段：M1 只读代码审查 + M2 洁净空气基线测试准备
- 状态：**`MQ2_M1_READY_FOR_BASELINE_TEST`**
- 范围声明：本阶段只做只读审查、现有数据能力核对和测试计划编写。**未修改固件、后端、前端、MQTT 协议、数据库结构、SDK 或 `smoke_mv_threshold`（仍为 1500 mV）**；**未烧录、未重新构建固件、未进行实板操作、未制造烟雾或使用易燃气体、未触碰蜂鸣器控制**；**未执行任何 Git 写操作**。本报告是唯一新增文件，生成后保持未跟踪状态，不混入 N4–N6 历史提交。

## 0. 审查基线

| 项目 | 当前只读检查结果 |
|---|---|
| 当前分支 | `feat/guobiru-n4-sensor-integration` |
| 当前 HEAD | `b5dd5a8c591fc5fcd62c773c37159cd30cfef149`（`feat(frontend): 环境与盆重页拆分真实节点并接入模拟称重`） |
| 审查开始时工作区 | 干净（`git status --short` 无输出） |
| 当前分支 upstream | `origin/feat/guobiru-n4-sensor-integration` 已不存在（`[gone]`，PR 合并后远端分支已删除），无法与 upstream 计算 ahead/behind |
| `main` / `origin/main` | `f8505245f68265efa23abfdc345d082df98c231a`（`fix(backend): 修改密码后立即使旧 Token 失效 (#39)`） |
| 当前 HEAD 与 `main` | `HEAD` 已包含在 `main` 中；`git rev-list --left-right --count HEAD...main` = `0 12`，即当前分支落后 `main` 12 个提交 |
| MQ-2 相关代码在 HEAD 与 main 的差异 | `firmware/bearpi-hm-nano2/`、`backend/app/services/ingest.py`、`backend/app/services/settings_manager.py`、`backend/app/routers/telemetry.py`、`backend/app/mqtt_client.py`、`frontend/src/prototype/console.js` 的烟雾链路/阈值语义一致；main 的额外提交不改变本报告结论 |

> 注：当前检出的不是 `main` 分支本身。本报告基于当前工作区只读审查；MQ-2 相关固件源码、阈值默认值、采集与入库逻辑在 HEAD 与 `main` 中无差异。审查结束时不执行 checkout、merge、rebase、commit 或 push。

---

## 1. 当前 MQ-2 固件采集链路

### 1.1 实际参与联网构建的入口

当前正式 SF1 联网固件构建参数为：

```bash
hb build -f --gn-args 'n4_board="SF1" n5_net=true'
```

对应源码与构建关系：

| 模块 | 文件 | 作用 |
|---|---|---|
| 采集入口 | `firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c` | `EnvSensorTask` 以 1 Hz 周期执行本地采集并构造统一帧 |
| 板型配置 | `firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h` | `N4_BOARD_SF1` 定义 `N4_BOARD_NODE_ID="smoke-01"`、`N4_BOARD_USE_SF1=1` |
| SF1 驱动 | `firmware/bearpi-hm-nano2/app/purrwatch_node/e53_sf1.c/.h` | 固定 ADC Channel 5 读取、量程检查、蜂鸣器默认 OFF/状态查询 |
| 统一帧 | `firmware/bearpi-hm-nano2/app/purrwatch_node/sensor_frame.c/.h` | 保存 `mq2_adc_mv` 及独立 `valid/source/status` |
| Ring 缓冲 | `firmware/bearpi-hm-nano2/include/n5_ring.h`、`src/n5_ring.c` | 16 帧固定容量，满队列 drop-newest 并累计 `dropped` |
| Payload | `firmware/bearpi-hm-nano2/include/n5_payload.h`、`src/n5_payload.c` | 只把 `valid=1 && source=HARDWARE` 的 `mq2_adc_mv` 映射为 `smoke_mv` |
| 网络任务 | `firmware/bearpi-hm-nano2/include/n5_net.h`、`src/n5_net.c` | Wi-Fi/DHCP/SNTP/MQTT、心跳、重连、Ring 消费与发布 |
| 构建配置 | `firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn` | `n5_net=true` 仅允许 IA1/IS1/SF1；`buzzer_test` 默认 `false`，正式构建不编译测试入口 |

历史文件 `purrwatch_main.c` 仍保留在仓库中，但**不参与 N5-C/D 单板联网构建**（`BUILD.gn` 只列 `n1_env_main.c` 等源；历史报告 N6-E 亦已确认）。实际联网节点由 `n1_env_main.c` + `n5_net.c` 组成。

### 1.2 初始化与采样周期

- `n1_env_main.c:64`：`#define ENV_SAMPLE_PERIOD_MS 1000U`，任务按 RTOS tick 对齐排程，目标周期 **1000 ms（1 Hz）**。
- `n1_env_main.c:202`：SF1 任务启动时调用 `e53_sf1_beep_init()`；成功日志为 `[SF1] init OK adc_ch=5 beep=OFF`。
- 蜂鸣器：

  - 初始化后 PWM3 停止并保持 `E53_SF1_BEEP_OFF`（`e53_sf1.c:44-81`）。
  - 正式构建 `buzzer_test=false`，主任务不调用 `e53_sf1_beep_set(ON)`；N5-H 报告已确认正式固件启动日志不含 `[BUZZER_TEST]`、全程 `beep=OFF`。
- 每个采样周期内，`n1_env_main.c:366-390` 先查询蜂鸣器状态，再执行一次 MQ-2 ADC 读取：

```c
/* e53_sf1.c:31 */
ret = IoTAdcRead(E53_SF1_ADC_CHANNEL, &data, IOT_ADC_EQU_MODEL_8,
                 IOT_ADC_CUR_BAIS_DEFAULT, E53_SF1_ADC_RST_CNT);
```

- 输入固定为 `E53_SF1_ADC_CHANNEL = 5`（`e53_sf1.c:12`，SDK 注释对应 GPIO12）；**物理 GPIO12 与 ADC Channel 5 的实物通断、E53-SF1 分压/钳位电路和电气余量仍未在本阶段用仪表确认**（既有 README/硬件报告已列为未验证项）。
- `ENV_SAMPLE_PERIOD_MS` 的调度在读取完成后补偿到下一拍；如果读取耗时超出周期会记录 `[ENV] WARN schedule overrun`，不累计漂移。
- 正常串口日志（115200 bps）同时存在：
  - `[SF1] seq=<n> adc_mv=<整数> adc=OK beep=OFF`
  - `[N5] tx seq=<n> len=<n> qlen=<n> drops=<n> payload={...}`

### 1.3 成功、失败和异常值处理

| 情况 | 固件行为 | 对帧/网络/后端的影响 |
|---|---|---|
| `IoTAdcRead()` 返回非 `IOT_SUCCESS` | `e53_sf1_read_adc()` 返回 `E53_SF1_ERR_ADC_READ` | `n1_env_main.c:383` 调用 `pw_sensor_frame_set_mq2_adc(&frame, 0U, status, HARDWARE)`；该字段 `valid=0`、值清零 |
| HAL 返回 `data > 3600` | 返回 `E53_SF1_ERR_ADC_RANGE` | 同上，`valid=0`；不截断成 3600、不把 0 当有效值 |
| ADC 读取成功 | `sample->adc_mv = (uint32_t)data`；`valid=1, source=HARDWARE, status=0` | `n5_payload` 才允许输出 `smoke_mv` |
| 字段无效/未采集 | `n5_payload_from_frame()` 不设置 `has_mq2_adc_mv` | JSON **省略** `smoke_mv`；后端解析为 `NULL`，不会复用旧值或伪造 0 mV |
| Ring 满（网络断开等） | `n5_ring_push()` 返回 `N5_RING_FULL`，drop-newest，`dropped++` | 丢弃新帧，串口打印 `[N4] WARN n5 ring full; frame dropped`，不缓存旧值 |
| MQTT 发布失败/断线 | `n5_net.c` 断开重连，按策略退避 | 重连后消费 Ring 中剩余帧；超过缓存的帧不可恢复 |

- 串口错误格式为 `[SF1] seq=<n> adc_mv=-- adc=ERROR reason=ADC_READ|ADC_RANGE beep=OFF`（`n1_env_main.c:384`）。
- 固件从未生成 `smoke_alarm`、未做 ppm 换算、未复用 SDK 的 `GetMQ2PPM()` / `MQ2PPMCalibration()`。

### 1.4 网络发送与帧内其他字段

- `n5_payload_from_frame()`（`src/n5_payload.c:188-192`）要求同时满足：

  - `frame->mq2_adc_meta.valid == 1`
  - `frame->mq2_adc_meta.source == PW_SOURCE_HARDWARE`
  - `frame->mq2_adc_mv <= PW_MQ2_ADC_MAX_MV (3600)`

  才输出 `smoke_mv`，格式为 `%lu` 整数字符串（`src/n5_payload.c:263-264`）。

- SF1 payload 不包含 `temp_c`、`humidity`、`illuminance`、`pir_motion`、`smoke_alarm`、`ppm`、`beep`、`seq`、`uptime_ms`；固定输出 `"food_g":null,"water_g":null`，`sampling_mode` 固定为 `"normal"`（`n5_net.c:232` 调用时写死 `"normal"`）。
- N5 联网固件不启用 `focus` 命令解析；实际遥测频率为 **约 1 Hz**（N5-D2 30 分钟实测平均间隔 1.0000 s、每节点 1800 条）。
- `ts_ms` 规则：

  - `n5_net.c:228-229`：`PublishTelemetry()` 在发布时若 `PwTimeIsSynced()` 为真，用发布时刻 `PwEpochMs()` 覆盖帧内 `ts_ms`。
  - 未同步前省略整个 `ts_ms`，后端回退到服务器接收时间。
  - 断线期间缓存在 Ring 的帧在重连补发时也会被写入**发布时刻**的 `ts_ms`，不是原始采样时刻（既有 N5-EF 已知限制）。做基线时需按“连续在线段”分析，避免把重连补发时刻当作真实采样间隔。

### 1.5 正式固件与源码一致性

本次只读核对到的证据链：

1. 仓库内存在 SF1 正式构建记录：
   - `firmware/bearpi-hm-nano2/build/n5d/sf1_build.log`：GN 参数含 `n4_board="SF1" n5_net=true`，结果为 `build success`。
   - `firmware/bearpi-hm-nano2/build/n5ef/n5ef_sf1_build.log` + `_meta.txt`：同配置 `BOARD=SF1`、`EXIT_CODE=0`，编译了 `n1_env_main.c`、`e53_sf1.c`、`src/n5_payload.c`、`pw_mqtt.c`、`src/n5_net.c` 等；无 PurrWatch 源码 warning。
   - `firmware/bearpi-hm-nano2/build/n5d/sf1.map` 包含 `EnvSensorTask`、`e53_sf1_read_adc`、`n5_payload_build_json`、`N5NetTask`、`n5_net_submit_frame` 符号，说明这些模块确实被链接进 SF1 镜像。
2. 已完成并记录的正式归档与实际烧录：
   - 正式烧录归档：`firmware/bearpi-hm-nano2/build/n5d/purrwatch_n5d_sf1.fwpkg`，大小 **1,514,284 bytes**，SHA-256 **`ddb3e9bc9759fe3aa36b2fcc4910a02bc8a65f673879edc4c93422b54d158bc7`**，与同目录 `.sha256` 一致。
   - N5-H 报告记录：测试后于 2026-12-26 15:05 通过 BurnTool 在 `COM5` 重新烧回该 `n5d` 正式归档，启动日志为 `[N4] board=SF1`、`[SF1] init OK adc_ch=5 beep=OFF`、`[N5] task started node=smoke-01`，无 `[BUZZER_TEST]`；之后 N6-D 未再修改或烧录固件。
   - N5-EF 用当前源码重建的 `build/n5ef/purrwatch_n5ef_sf1.fwpkg` 同为 1,514,284 bytes，SHA-256 `3ebe6d198ab32e242e2a77c1a9a3bfd7db555456a90b73d7efb3af7f09828086`；历史报告把差异归因为构建时间元数据，源码与 SDK 同步哈希已核对一致。
3. 本阶段未访问 VMware SDK 或芯片做逐字节回读，不能独立证明“当前板上镜像与归档逐字节相同”；依据 BurnTool 恢复记录、归档 SHA、启动日志和后续未再烧录的记录，**可以判断现有正式 N5-D SF1 固件已经具备本阶段所需的基线采集能力，可直接使用，无需重新构建或烧录**。正式测试前必须再用串口日志确认板型、节点和 `beep=OFF`。

---

## 2. ADC 原始值与 mV 换算关系

### 2.1 数据形态逐层对照

| 层级 | 实际形态 | 代码/证据 |
|---|---|---|
| MQ-2 模块输出 | 模拟电压 | 硬件固有 |
| WS63 ADC 硬件 | 14-bit 原始码（`0x0000`–`0x3FFF`） | SDK HAL `hal_adc_v154`；`code > 0x3FFF` 校验 |
| WS63 HAL 校准与换算 | 校准后的电压，整数 **mV**，量程 0–3600 | `sdk-adc-v154-n3o-compatible-fix.patch` 中 `hal_adc_calc_voltage()`；`VOLTAGE_UPPER_LIMIT = 3600` |
| HAL 多采样平均 | 8 样本硬件平均模式 + FIFO 字回调平均 | `equ_model_sel = AVERAGE_OF_EIGHT_SAMPLES`、`sample_cnt=0x8`、`rxintsize=0x6`、`FIFO_DATA_LENS=2`；`test_adc_callback()` 对回调 buffer 全部有效字用 `uint64_t` 求和后整除 |
| SF1 驱动 | `e53_sf1_adc_sample_t.adc_mv`（`uint32_t` mV） | `e53_sf1.c:31-40`；超过 3600 返回 `ERR_ADC_RANGE`；**不再次换算** |
| 统一帧 | `mq2_adc_mv`（`uint32_t`，0–3600 mV） | `sensor_frame.c:184-212` |
| N5 payload | `"smoke_mv": <整数 mV>` | `n5_payload.c:263-264`，`%lu` |
| 后端数据库 | `sensor_readings.smoke_mv` `REAL` 列，入库前 `round(float, 1)` | `backend/app/services/ingest.py:226-231`、`models.py:130` |
| 前端展示 | `Math.round(mv) + ' mV'`（三节点/环境页） | `console.js:1872`、`sensors.js:125` |

### 2.2 换算公式依据

代码依据位于 `firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3o-compatible-fix.patch`（由 N3-O/N3-S1/N3-T 三个补丁叠加后的正式 HAL）：

```text
param2 = 2^14 = 16384
param3 = 2^15 = 32768
VOLTAGE_UPPER_LIMIT = 3600 mV

若 data_k == 0:
    result = code * 3600 / 16384
否则:
    scaled = code * 3600 / data_k
    若 data_b >= 16384:
        offset = (32768 - data_b) * 3600 / 32768
        result = scaled + offset
    否则:
        offset = data_b * 3600 / 32768
        result = scaled - offset
```

- `data_s`、`data_b`、`data_k` 来自 `adc_port_get_cali_param()` 读取的芯片 efuse 校准参数；`data_s` 在当前 SDK 中保留给 porting API，符号偏移由 `data_b` 按上述规则处理。
- 结果用 `int64_t` 计算并校验 `0 <= result <= 3600`；越界或参数非法直接返回错误，不输出非法电压。
- 硬件平均配置：补丁将 `equ_model_sel` 设为 `AVERAGE_OF_EIGHT_SAMPLES (3)`（原为 `0x2`），`sample_cnt=0x8`，`rxintsize=0x6`；FIFO 长度为 2；`test_adc_callback()` 对返回的有效电压字再次求平均后赋给 `g_ch_out`。
- 注意：`e53_sf1.c` 把 `IOT_ADC_EQU_MODEL_8`、`IOT_ADC_CUR_BAIS_DEFAULT`、`rstCnt=0xff` 传给 `IoTAdcRead()`，但当前正式 `hal_iot_adc.c` **忽略这些入参**（`(void)equModel; (void)curBais; (void)rstCnt;`）；实际平均模式由 HAL 寄存器配置固定决定，不由驱动参数决定。
- 整数运算存在截断（每一步都是整数除法），输出分辨率约为 1 mV；后端只做一位小数格式化，实际有效精度仍不应被解释为亚 mV 级。

### 2.3 结论：`smoke_mv` 到底是什么

**`smoke_mv` 是 WS63 HAL 已完成芯片级 ADC 校准和多采样平均后的整数毫伏电压值，不是 14-bit 原始 ADC 码；但它没有经过 MQ-2 气敏特性标定，不是 ppm、不是准确烟雾浓度，也不是报警结论。** 字段名里的“原始 ADC”在本项目中是指“未经 MQ-2 气体浓度标定的原始 ADC 电压读数”，不能据此推断其未做芯片 ADC 校准。

---

## 3. MQTT 与后端数据保存链路

### 3.1 固件发布

- 遥测 Topic：`pet/sensor/smoke-01/telemetry`
- 发布参数：`n5_net.c:240` 调用 `PwMqttPublish(..., qos=0, retain=0)`，即 **QoS0、非 retained**。
- 典型 SF1 payload（SNTP 已同步时）：

```json
{
  "node_id": "smoke-01",
  "ts_ms": 1798355822422,
  "smoke_mv": 61,
  "food_g": null,
  "water_g": null,
  "sampling_mode": "normal"
}
```

- SNTP 未同步时省略 `ts_ms`；后端接收时使用服务器时间兜底。
- 状态 Topic：`pet/sensor/smoke-01/status`，QoS1 + retain；连接后发 `online:true`，每 10 s 心跳，连接时设置 LWT `online:false`（QoS1、retain）；后端收到后维护 `sensor_nodes.online` 与离线告警。
- 认证：当前 MQTT 配置为内网演示环境（Mosquitto `allow_anonymous true`），无用户名密码；基线测试属于局域网只读采集环境，不改变该配置。

### 3.2 后端接收、入库与查询

| 环节 | 代码 | 行为 |
|---|---|---|
| MQTT 连接/订阅 | `backend/app/mqtt_client.py:68-75` | 订阅 `pet/#`；逐条 JSON 解析后 `_dispatch()` |
| Topic 身份校验 | `mqtt_client.py:18-37` | 只接受严格 `pet/sensor/<node>/telemetry|status`；`expected_node_id` 与 payload `node_id` 必须一致 |
| 节点存在性 | `ingest.py:182-190` | `node_id` 必须已在 `sensor_nodes` 注册且有 `owner_id`，否则丢弃；当前 `data/purrwatch.db` 中 `smoke-01` 为 `owner_id=1`、`online=1`、`sampling_mode=normal` |
| 字段白名单 | `ingest.py:60-68` | `smoke-` 前缀只接受 `smoke_mv`、`smoke_alarm`；`food_g/water_g/temp_c/humidity/illuminance/pir_motion` 被忽略并落 `NULL` |
| `smoke_mv` 解析 | `ingest.py:226-231` | 只接受有限非布尔数值，转 float 并 `round(..., 1)`；非数字/NaN/Inf -> `NULL` |
| 时间戳 | `ingest.py:33-49` | 缺失/null/0/空串使用服务器接收时间；非法类型、负数、布尔值拒绝 |
| 幂等 | `ingest.py:191-205` | 相同 `(node_id, ts_ms)` 重复消息返回已有记录；先到先得，不覆盖旧值 |
| 节点在线状态 | `ingest.py:244-250` | 有效遥测置 `online=true`，单调更新 `last_seen_ts_ms`；超时或 LWT 离线后由 `monitor.py` 标记离线并生成离线告警 |
| 持久化表 | `models.py:117-132` | `sensor_readings` 保存 `id, owner_id, node_id, ts_ms, food_g, water_g, temp_c, humidity, illuminance, pir_motion, smoke_mv, smoke_alarm, sampling_mode` |
| 最新遥测 API | `routers/telemetry.py:16-27` | `GET /api/telemetry/latest?node_id=smoke-01`，需登录 Bearer Token；返回最新一条 |
| 历史遥测 API | `routers/telemetry.py:30-44` | `GET /api/telemetry/series?node_id=smoke-01&hours=24`，按 `ts_ms` 升序返回数组；`hours` 范围 `1..720`（30 天），按当前时间向前截取；需 Bearer Token |
| 契约文档 | `docs/contracts/mqtt_topics.md`、`docs/contracts/api.md`、`docs/contracts/db_schema.md` | 已记录字段语义、1500 mV 未标定启发式、SF1 不发 `smoke_alarm`、无 ppm 换算 |

- 后端不会把 `smoke_mv` 写入其他字段；不会生成 `smoke_alarm=true`；仅在后端阈值规则或旧设备显式 `smoke_alarm=true` 时触发烟雾告警。
- 当前数据库 `data/purrwatch.db` 已有 `smoke-01` 节点记录，可直接入库；若改用全新数据库，种子只自动创建 `bowls-01`，需要先通过 `POST /api/sensor-nodes` 创建 `smoke-01`（这属于运行配置，不是本阶段代码修改）。
- 前端仅使用同一 API 展示，不是基线采集必经链路；`PURRWATCH_MQTT_ENABLED` 默认是 `false`，本地手动启动后端时必须显式设置为 `true` 才能订阅 MQTT。

---

## 4. 1500 mV 占位阈值的代码位置和实际作用

### 4.1 定义与修改入口

| 位置 | 代码/现状 | 说明 |
|---|---|---|
| `backend/app/services/settings_manager.py:18` | `"smoke_mv_threshold": 1500.0` | 用户无自定义设置时的默认值 |
| `backend/app/schemas.py:348,362` | `SettingsOut.smoke_mv_threshold: float`；`SettingsUpdate.smoke_mv_threshold: Optional[float] = Field(default=None, gt=0)` | API 可读写，仅限制 >0 |
| `backend/app/routers/settings.py` | `GET/PUT/PATCH /api/settings` | 按用户保存/读取设置；当前 `data/purrwatch.db` 中 `app_settings` 的 `user:1` 已存有 `smoke_mv_threshold=1500.0` |
| `backend/app/services/ingest.py:121-122` | `threshold = float(settings.get("smoke_mv_threshold", 1500.0))`；`high_voltage = reading.smoke_mv is not None and reading.smoke_mv >= threshold` | 运行时实际比较方向：**大于等于**阈值即命中；兜底默认值仍为 1500.0 |
| `frontend/src/prototype/console.js:394` | `smoke: 1500` | 前端阈值状态初始值（随后由 `/api/settings` 覆盖） |
| `frontend/src/prototype/console.js:2053` | `row('smoke', '烟感报警阈值（MQ-2）', ..., 'mV', 200, 5000, 50)` | 阈值与 ROI 页面可编辑范围 **200–5000 mV**、步进 50 mV |
| `frontend/src/prototype/console.js:2273` | `smoke: 'smoke_mv_threshold'` | 设置表单提交映射 |
| `frontend/src/mock/data.js:118,131` | 示例 `smoke_mv: 1800.0, threshold_mv: 1500.0`、`smoke_mv: 86.0` | 仅离线演示/Mock 样例，不代表真实数据 |
| `docs/contracts/*.md`、`README.md` | 多处注明“默认 1500 mV”“未标定启发式策略，不代表已标定浓度” | 文档已按未标定启发式描述 |

### 4.2 实际触发后果

`backend/app/services/ingest.py:114-170` 的 `_handle_smoke_alarm()`：

1. 条件为 `reading.smoke_alarm is True` **或** `reading.smoke_mv >= smoke_mv_threshold`。
2. 同一节点 60 秒内已有同标题、同来源的“烟雾异常”告警时跳过（`_alert_exists(..., ts_ms - 60_000, source=...)`）。
3. 命中时创建 `level="critical"`、`title="烟雾异常"` 的 `Alert`，message 包含实际 `smoke_mv` 与 `threshold`。
4. 若当前用户存在摄像头，则同时创建 `Event`：`event_type="anomaly_smoke"`、`category="anomaly"`、`cat_id=null`、`identity="uncertain"`、`clip_path=null`、`meta` 含 `source=smoke_sensor`、`node_id`、`smoke_mv`、`smoke_alarm`、`threshold_mv`；无摄像头时仅生成告警。
5. 当前 SF1 固件不发送 `smoke_alarm`，所以基线读数只可能走 `smoke_mv >= threshold` 分支；实测普通室内约 58–76 mV 远低于 1500 mV，不会触发。
6. 前端的阈值为展示和设置镜像：`console.js:1872`、`1950` 也按 `smoke_alarm === true || smoke_mv >= th.smoke` 显示“达到后端阈值”/提示，但真实告警与事件由后端生成，前端不单独做报警结论。

### 4.3 文档/语义核对结论

- 当前契约文档、README、环境页说明均明确 1500 mV 为未标定启发式，不代表 ppm/准确浓度，**未发现把 1500 mV 描述为已标定值**。
- 一处可读性差异：阈值设置表单（`console.js:2053`）的说明文字只写“电压 ≥ 此值判为烟雾异常…”，未在该表单行内再次标注“未标定占位”；环境页（`console.js:1879`）已标注。该差异属于文案层面，本阶段按“不修改前端/后端业务”约束未改动，也不影响基线采集。
- 本阶段不修改阈值、不修改比较方向、不修改 60 秒去重逻辑、不触发任何烟雾告警。

---

## 5. 当前数据记录能力

### 5.1 可复用链路

**可以用现有固件 + 现有 MQTT/后端/数据库/API 完成基线记录，不需要新增复杂采集系统或修改协议。**

推荐链路：

```text
BearPi-HM Nano2 + E53-SF1 (smoke-01, 约 1 Hz)
  → pet/sensor/smoke-01/telemetry (QoS0)
  → Mosquitto 127.0.0.1:1883
  → backend (PURRWATCH_MQTT_ENABLED=true)
  → SQLite sensor_readings.smoke_mv
  → /api/telemetry/series?node_id=smoke-01&hours=N 或只读 SQLite 导出
```

### 5.2 导出为 CSV 的可行性

- 后端/前端当前**没有专门的 CSV 导出接口或页面**（全仓检索无 CSV 导出实现）。
- 无需改后端即可导出，两种方式：
  1. **API 导出**：登录获取 Bearer Token，调用 `GET /api/telemetry/series?node_id=smoke-01&hours=N`（`N<=720`），把 JSON 数组转换为 CSV。适合测试窗口小于 30 天；1 Hz 数据量约 3600 行/小时、86,400 行/24 小时，单次 JSON 响应较大，建议按批次在测试结束后导出或分段导出。
  2. **只读 SQLite 导出**：以 `mode=ro` 打开 `data/purrwatch.db`，按 `node_id='smoke-01'`、时间范围和测试批次查询 `id, ts_ms, smoke_mv, sampling_mode` 等列为 CSV。只读查询不修改数据库，适合精确导出和离线统计；不得对运行库执行 `DELETE/UPDATE/重建`。
- 同时建议保存串口只读日志：串口行包含 `[SF1] seq=... adc_mv=... adc=OK beep=OFF` 和 `[N5] tx ... drops=... payload=...`，可核对 ADC 错误、蜂鸣器状态、丢帧和 `seq` 连续性；串口日志不是替代数据库的采集链路，但可作为数据质量旁证。
- 建议每批次 CSV 至少包含：`batch_id, test_phase (preheat/stable), node_id, reading_id, ts_ms, ts_iso, smoke_mv, sampling_mode, serial_seq (如可对齐), notes`；若同时采集环境节点，可另存 `env-01` 的 `temp_c, humidity` 并按时间戳对齐（可选，不是必需）。
- **不要删除或覆盖已有数据**：现有 `data/purrwatch.db` 是历史运行库；基线导出文件应另存为新文件并记录采集时间、环境、固件/归档 SHA、串口日志位置。

### 5.3 现有数据是否可用（只读快照）

对 `data/purrwatch.db` 做了只读只统计查询（快照时间约 2026-12-27 15:17）：

| 指标 | 值 |
|---|---:|
| `smoke-01` 总记录 | 7984 |
| `smoke_mv` 非空 | 7984（无 NULL） |
| `smoke_alarm` 非空 | 0（全 NULL） |
| 时间范围（本地时间） | 2026-12-25 16:18:06 ～ 2026-12-27 15:17:02 |
| 均值 / 中位数 | 64.73 / 68.0 mV |
| 最小值 / 最大值 | 8.0 / 329.0 mV |
| 总体标准差 | 9.19 mV |
| P5 / P25 / P75 / P95 / P99 | 57 / 60 / 69 / 70 / 71 mV |
| 间隔 1000 ms 的相邻样本 | 7882 个（其余为历史断点、测试注入短间隔或设备重启附近样本） |
| 低于 50 mV 或高于 80 mV 的样本 | 22 个 |

结论：现有数据库**足以证明导出路径可用**，但它是多日历史数据（含 2026-12-26/27 的短时异常样本串，如 8 mV 与 329 mV 附近，原因未在本阶段追溯），**不是受控洁净空气基线**，不能直接用于基线统计或推算烟雾阈值。M2 必须重新按批次采集并单独归档；本阶段不清理、不改写已有数据。

### 5.4 数据质量注意点（采集计划必须考虑）

1. **时间戳是发布时刻而非采样时刻**：SNTP 前 1–3 帧无 `ts_ms`，后端用服务器接收时间；断线/重连补发的缓存帧也会用补发时刻。基线分析应选择连续在线、无重连的稳定段，并用串口 `seq`/日志核对丢帧。
2. **QoS0 + 非 retained**：遥测丢失不会重传；Ring 只有 16 帧缓存，断网超过约 16 s 会丢帧（`dropped` 增加）。因此基线采集前必须先启动 Mosquitto 和后端并确认节点在线，采集期间不重启服务或热点。
3. **整数量化**：固件输出 1 mV 整数分辨率，后端存储一位小数只是格式化；分析时不要把 0.1 mV 的小数位当成真实测量精度。
4. **无采集失败样本**：ADC 读取失败时该帧不包含 `smoke_mv`，数据库对应行 `smoke_mv=NULL`；统计时需区分“无记录/无字段”和有效样本，不得把缺失值当 0。

---

## 6. 洁净空气基线测试计划（测试 A + 测试 B）

### 6.1 测试前提与准备

仅当用户明确确认实板接线和授权实板测试后才执行；当前**不默认设备已连接**。

- 测试对象：**BearPi-HM Nano2 + E53-SF1**（节点 ID `smoke-01`），使用现有正式 N5-D SF1 联网固件 `purrwatch_n5d_sf1.fwpkg`，**无需重建或重新烧录**。
- 环境：普通通风室内，无烟雾、无燃烧、无酒精/打火机燃气/香水/气雾剂/加热器等；室温稳定，避免空调/风扇直吹传感器；记录测试房间、位置、门窗/通风状态。
- 接线：只连接 BearPi C（BearPi-HM Nano2）+ E53-SF1；蜂鸣器保持默认 OFF，不发送蜂鸣器测试命令；**不在带电状态插拔 E53 扩展板**。
- 网络：与原固件配置匹配的 2.4 GHz 手机热点（历史联调热点 SSID `14`、笔记本 IP `10.186.25.124`；实际配置在未入库的 `purrwatch_config.h` 中，需确保当前热点和笔记本 IP 与已烧录固件一致；若 IP 变化需先评估，不能在本阶段擅自重编译/烧录）。
- 服务：先启动 Mosquitto（Docker 或本机，监听局域网可访问的 1883）→ 启动后端（`PURRWATCH_MQTT_ENABLED=true`、`PURRWATCH_MQTT_HOST=127.0.0.1`、`PURRWATCH_MQTT_PORT=1883`）→ 确认 `/health` 200 → 再给板子上电；前端不是必需。
- 数据库：优先使用当前已有 `data/purrwatch.db`（已存在 `smoke-01` 节点）；若使用全新数据库，先创建 `smoke-01` 节点后再测试。测试过程仅新增传感器读数，不手工写入伪 `smoke_mv`，不修改 `smoke_mv_threshold`。
- 串口：使用 BearPi C 的 USB 数据线连接电脑，CH340 USB-SERIAL 115200 bps 只读抓取日志；历史串口为 `COM5`（VID/PID `1A86:7523`），但**COM 号必须现场重新枚举确认，不能沿用历史假设**；烧录用的 921600 仅用于 BurnTool，本阶段不烧录。
- 采集元数据：记录批次编号、开始/结束墙上时间、板子冷/热状态、环境温湿度（如 `env-01` 可用则同步记录，否则记录室内温度计/空调状态）、固件归档 SHA、串口日志文件名、数据库查询时间范围。

### 6.2 测试 A：预热过程观察

目标：**不从固定预热时间假设出发**，直接观察 MQ-2 上电后原始 ADC mV 随时间的实际变化。

1. 确认 Mosquitto、后端、串口日志接收已就绪，数据库可查询。
2. 给 BearPi-HM Nano2 + E53-SF1 上电（完整断电后的冷启动优先），记录上电墙上时间（精确到秒）和串口启动日志：
   - 期望：`[N4] board=SF1`、`[SF1] init OK adc_ch=5 beep=OFF`、`[N5] task started node=smoke-01`、`[N5] mqtt connected ...`；无 `[BUZZER_TEST]`、无 `adc=ERROR`、无重启。
3. 持续采集 1 Hz `smoke_mv`，建议初始连续窗口**不少于 2 小时**；不预设“2 小时即稳定”，而是观察滚动统计和趋势：
   - 如果滚动中位数/分位数仍在持续漂移、单调变化或幅度明显大于后期噪声，则延长采集（可延长至 6 小时或更久，实际以数据为准）。
   - 记录从启动到观察稳定的整个过程；稳定判断只用于确定测试 B 的起点，**不用于烟雾标定**。
4. 期间记录环境状态变化（开关门窗、空调、人员靠近传感器等）并在 CSV/笔记本备注时间段；若发生环境扰动，标记时间段，不删除原始数据。
5. 退出条件/异常停止：出现 `beep=ON`、烧焦/异味/异常发热、连续 `ADC_READ/ADC_RANGE`、反复重启、网络长时间断开或任何不安全现象，立即安全断电、保存日志并停止，不继续测试。

### 6.3 测试 B：稳定后连续采样

目标：在普通通风环境中记录稳定后的连续洁净空气基线，不引入任何测试介质。

1. 起点依据测试 A 的实际数据确定：拟观察滚动窗口（例如 5/10/15 分钟）的中位数、P5–P95 范围和趋势；当最近一个观察窗口内波动已不再有系统性趋势，且 `adc=OK`、`beep=OFF`、`drops` 无新增时，进入测试 B。**这是操作判据，不是报警阈值或传感器标定结论。**
2. 保持设备位置、线缆、热点、电源和通风状态不变；不触碰 E53-SF1/MQ-2；不喷任何气体/香水/酒精，不点烟，不加热传感器。
3. 连续采集至少 **30–60 分钟**（如条件允许可延长到数小时，用于观察慢漂移）；全程 1 Hz，保持无断线、无重启、无 `adc=ERROR`。
4. 同步保存串口只读日志；如 `env-01` 同时在线，可另存其 `temp_c/humidity` 作为环境参考（不把 env 数据当作 MQ-2 标定数据）。
5. 结束前先导出/备份原始数据库查询结果或只读快照 CSV，确认样本数、起止时间和 `smoke_mv` 非空数，再安全断电。

---

## 7. 重复上电一致性测试计划（测试 C）

目标：至少 **3 次独立上电**，比较不同启动批次之间的基线偏移。

### 7.1 统一条件

- 每次均使用同一块 BearPi C + 同一块 E53-SF1、同一根 USB 数据线、同一 USB 口/供电方式、同一物理位置和朝向、同一热点/网络环境。
- 每次从完整断电状态开始：先正常结束采集 → 安全断电（USB/电源断开，保持 E53 不插拔）→ 固定等待间隔（建议 60–120 秒，三批保持一致并记录）→ 再上电；不在带电时插拔扩展板。
- 每批记录：批次 ID（如 `batch1`/`batch2`/`batch3`）、断电/上电墙上时间、上电前等待时长、环境温湿度/通风状态、固件 SHA、串口日志文件、数据库导出 CSV。
- 每次上电都必须通过启动日志确认正式 SF1 固件（`[N4] board=SF1`、`[SF1] init OK ... beep=OFF`、`[N5] task started node=smoke-01`、无 `[BUZZER_TEST]`）。

### 7.2 每批采集内容

1. 完整预热过程观察（同测试 A 的持续采集方式；初始不少于 2 小时，仍按实际数据决定是否延长）。
2. 稳定后的连续采样段（同测试 B，至少 30–60 分钟）。
3. 记录该批次稳定段的 `smoke_mv` 分布与时间序列，用于批内与批间比较。

### 7.3 至少三轮

- `batch1`：冷启动 → 预热观察 → 稳定采样 → 安全断电；
- `batch2`：等待固定断电间隔 → 再次上电 → 重复采集；
- `batch3`：重复；如出现连接失败、异常重启或环境显著变化，记录并视情况增加有效批次，不把失败批次混入统计。

比较指标：各批稳定段的样本数、均值、中位数、标准差、P5/P25/P75/P95/P99、峰峰值，以及**不同批次均值/中位数的差异**（批间偏移）；同时保留每批预热轨迹，避免只比较一个时间点。

---

## 8. 数据分析方法

后续在获得有效 CSV 后按以下方法分析（本阶段只定义方法，不生成或修改实验数据）：

### 8.1 基本统计量（按批次、按阶段分别计算）

对每个有效批次的稳定段 `smoke_mv`（单位 mV，1 mV 整数）：

- 样本数 `n`（有效非空 `smoke_mv` 数量；另行报告缺失/NULL 数、总行数）
- 均值（mean）
- 中位数（median）
- 标准差（明确使用样本标准差 `s`（n-1）或同时给出总体标准差，报告中注明口径）
- 最小值、最大值
- 分位数：P5、P25、P75、P95、P99（使用同一插值方法，例如线性插值，记录方法）
- 峰峰值：`max - min`
- 相邻样本间隔（由 `ts_ms` 计算）的中位数/均值/最大值，确认 1 Hz 连续性和异常间隔
- 缺失/异常统计：`smoke_mv` 为 NULL 的数量、ADC 错误串口行数、串口/网络丢帧 `drops` 增量

### 8.2 时间序列趋势与预热观察

- 绘制或统计原始 `smoke_mv` 对时间的序列，以及滚动窗口（如 1 min、5 min、10 min）的中位数、均值、P5/P95 范围。
- 观察上电后是否存在初始上升/下降、长时漂移、阶跃或周期性波动；不要预先假设固定预热时长，依据滚动统计判断实际达到相对稳定的时间。
- 如需要量化趋势，可报告分段斜率（mV/min）或比较相邻时间窗中位数变化；不要把普通基线漂移解释为烟雾响应。
- 对断线补发/重启段单独标记并剔除出稳定统计（保留原始记录和剔除原因）。

### 8.3 重复上电批间比较

- 对每个有效批次稳定段计算上述统计量并列表对比。
- 批间差异：`batch_mean` 的最大值−最小值、`batch_median` 最大值−最小值；两两差值；批内标准差与批间差异并列呈现，判断重复上电一致性。
- 预热轨迹对比：同一相对上电时间点的中位数/范围，以及各自达到观察稳定状态的时间（如有）。
- 结论只描述“基线稳定性/重复上电一致性/环境漂移特征”；**不得根据这些数值推算或宣称真实烟雾报警阈值**。

### 8.4 结果记录

建议输出：`baseline_batchN.csv`（原始逐条数据）、`baseline_summary.json` 或 `baseline_summary.md`（统计量与测试元数据）、对应串口日志；原始数据库只读查询快照保留不覆盖。统计脚本尽量使用仓库外临时目录，不写入业务代码，不修改数据库 schema。

---

## 9. 安全注意事项

1. **严禁**在本阶段或基线测试中制造烟雾（包括点燃纸张/香烟/香薰）、燃烧任何材料、引入酒精、打火机燃气、丁烷、丙烷、喷雾、加热器或其他易燃/腐蚀性气体；不进行任何烟雾响应/报警测试。
2. **不拆改 MQ-2**，不修改传感器加热电路、分压/钳位电路或扩展板供电；不在带电状态插拔 E53-SF1。
3. 蜂鸣器保持默认 OFF；不执行 N5-H 的 `BUZZER_TEST` 串口命令，不写入任何触发蜂鸣器的测试入口。
4. 仅在普通通风室内、稳定桌面放置设备；避免水滴、金属短路、静电和线缆拉扯；发现异味、异常发热、冒烟（非测试）、反复重启或 `beep=ON` 时立即安全断电并停止测试。
5. 测试期间不向数据库手工插入伪造的 `smoke_mv`，不执行 `smoke_alarm=true` 模拟，不修改 `smoke_mv_threshold=1500 mV`，不删除/覆盖现有实验数据。
6. 遵守 M1/M2 禁止操作清单：不修改固件/后端/前端/协议/数据库结构/SDK，不构建或烧录固件，不执行 Git add/commit/push/merge/rebase/PR。

---

## 10. 尚无法完成的真实烟雾响应与阈值标定事项

以下事项在本阶段条件不具备，**明确未完成且不得宣称已完成**：

- 真实烟雾/测试气溶胶下的 MQ-2 ADC 响应范围、响应时间、恢复时间、重复性；
- 洁净空气与烟雾条件之间的有效区分度、误报/漏报评估；
- MQ-2 预热时间、长期漂移、温湿度/老化影响的定量标定；
- R0/PPM 标定、浓度换算、电气安全/分压/钳位电路仪表测量；
- 基于实验数据确定新的 `smoke_mv_threshold` 默认值或引入动态基线/迟滞/持续确认等报警算法；
- 蜂鸣器联动、认证级烟雾报警能力验证。

因此 `smoke_mv_threshold` **继续保持 1500 mV 不变**，现有文档继续保持“未标定启发式/占位阈值”的表述；本次基线数据只用于评估洁净空气下的采集稳定性与重复上电一致性，不能用于推算真实烟雾报警阈值。

---

## 11. 完成标准核对与下一步

### 11.1 完成标准核对

- [x] 采集链路已完整审查：固件入口、SF1 驱动、ADC HAL/补丁、统一帧、Ring、Payload、网络任务、MQTT、后端入库/API。
- [x] 数据单位及换算方式有代码依据：`smoke_mv` 为 HAL 校准后的平均整数 mV；公式、平均配置和截断方式见第 2 节。
- [x] 数据记录方式已确认：现有 MQTT Topic/字段、SQLite 表、API 历史查询可复用；无专用 CSV 接口，但可通过 API 或只读 SQLite 导出 CSV。
- [x] 基线测试计划可执行：测试 A 预热观察、测试 B 稳定连续采样、测试 C 至少 3 次独立上电、统计口径与安全终止条件见第 6–9 节。
- [x] 未修改任何正式业务逻辑或固件/后端/前端/协议/数据库结构。
- [x] 未修改 `smoke_mv_threshold = 1500 mV`。
- [x] 未进行未经授权的实板操作、接线、烧录或烟雾测试。
- [x] 状态：`MQ2_M1_READY_FOR_BASELINE_TEST`。

### 11.2 给用户的执行前确认事项

1. **是否可以直接使用现有固件采集基线？**
   - **可以**。现有正式 N5-D SF1 固件（`build/n5d/purrwatch_n5d_sf1.fwpkg`，归档 SHA-256 `ddb3e9bc...8bc7`）已经实现 1 Hz ADC 采集、整数 mV 上报、MQTT 发布与蜂鸣器默认 OFF；本阶段无需重建固件、无需重新烧录。上电后仍须用串口日志确认当前板上运行的是该正式固件且无 `[BUZZER_TEST]`。

2. **是否需要用户接入 BearPi + E53-SF1？**
   - **需要**。M1 只读审查已完成，但 M2 实板基线必须由用户确认接线并授权后才能开始；当前不假定设备已经连接，也不自行接线或上电。

3. **需要接入哪块板、哪根 USB 线及对应串口？**
   - 仅需 **BearPi C（BearPi-HM Nano2 主控）+ E53-SF1 扩展板**（节点 `smoke-01`）这一套用于 MQ-2 基线；用**该主控自己的 USB 数据线**连接 Windows 电脑（同时供电与提供 CH340 USB 串口，不能是仅充电线）。
   - 历史串口映射为 **COM5 / USB-SERIAL CH340 / 115200 bps**（VID/PID `1A86:7523`），但重新插拔或换口后 COM 号可能变化，**下一步必须先现场枚举串口再确认**；不要默认一定是 COM5。
   - E53-IA1 不是必需；如已有 IA1 且方便同时在线，可额外记录室内温湿度作为环境参考，但不影响 SF1 基线采集，也不要因此改动现有板卡接线。接线/断电状态确认前不要热插拔扩展板。

4. **是否需要启动后端和 Mosquitto？**
   - **需要（推荐且是标准记录链路）**。先启动 Mosquitto（`deploy/docker-compose.yml` 的 `mosquitto` 服务，端口 1883）→ 启动后端并设置 `PURRWATCH_MQTT_ENABLED=true`、`PURRWATCH_MQTT_HOST=127.0.0.1`、`PURRWATCH_MQTT_PORT=1883` → 确认 `/health` 200 和 `smoke-01` 节点已注册 → 再给板子上电。前端页面可选，不是采集必需。若只抓串口日志而不启动后端，只能做串口旁证，无法自动写入现有数据库/API 采集链路；不建议作为主记录方式。
   - 同时确认手机热点/笔记本 IP 与已烧录固件中的 `PURRWATCH_MQTT_HOST` 匹配（历史为热点 `14`、笔记本 `10.186.25.124`）；否则节点无法连上 Broker，且本阶段不允许擅自重编译/烧录。

5. **下一步实板测试的具体操作（等待用户确认后再执行）**
   1) 用户确认 BearPi C/E53-SF1 接线、供电与 USB 数据线连接状态，确认未连接其他会干扰的测试介质；
   2) 现场枚举 COM 口，只读抓取 115200 bps 启动日志，核对 `[N4] board=SF1`、`[SF1] init OK adc_ch=5 beep=OFF`、`[N5] task started node=smoke-01`、无 `[BUZZER_TEST]`；
   3) 启动 Mosquitto 与后端，确认 `/health`、`smoke-01` 节点存在，记录起始时间和当前 `smoke_mv_threshold=1500` 快照（只读，不改）；
   4) 执行测试 A（上电预热连续观察，按数据决定实际时长）→ 测试 B（稳定后连续采样）→ 测试 C（至少 3 次独立断电/上电批次）；
   5) 每批导出独立 CSV/只读查询快照和串口日志，按第 8 节计算统计量与批间差异；
   6) 仅汇报基线稳定性结论与限制；不推算烟雾阈值，不修改 1500 mV，不宣称烟雾报警能力。

> 本报告完成后停止，等待用户确认接线、串口/热点环境和是否开始实板基线采集；**不自行烧录、接线、上电或开始实板测试**。
