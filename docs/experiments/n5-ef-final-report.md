# PurrWatch N5-EF 最终验收与交付报告

**最终状态：`N5_EF_READY_WITH_LIMITATIONS`**

> 本阶段仅完成审查、文档、回归、构建核验与提交准备，**未执行任何 Git 写操作（无 add/commit/push/PR/merge/rebase/reset/clean/stash/restore）**。实板验收结论沿用 N5-C/N5-D 已完成的真实硬件证据；本阶段未重新烧录，也未进行新的硬件操作。

## 1. N5-B/C/D 完成情况

| 阶段 | 内容 | 结果与关键证据 |
|---|---|---|
| N5-B | 板型无关 Payload 映射 + 固定容量 Ring Buffer | 主机测试 7890 checks / 0 failures；Payload 仅发送 HARDWARE 有效字段，SIMULATED 权重固定 null，未同步省略 `ts_ms`；Ring drop-newest |
| N5-C | IA1（`env-01`）单板联网实板验收 | 330s 330 条 1Hz、QMAX=0/drops=0、后端新增 499 条；热点恢复 17.02s、Mosquitto 重启恢复 9.72s；原烧录固件 `fa5b3fe3…a7d3` |
| N5-D1 | IS1（`pir-01`）、SF1（`smoke-01`）单板联网实板验收 | IS1 PIR MOTION→`pir_motion=true` 4 次（后端累计 248 条含 9 条 true）；SF1 90 条 ADC 68–71mV、beep 全 OFF、`smoke_alarm` 全 NULL、烟雾告警 0；两板热点/ Broker 恢复均通过 |
| N5-D2 | 三板并发 30 分钟 + 热点断线恢复 + Mosquitto 重启恢复 | 三节点各 **1800** 条 N4/tx、间隔 **1.0000s**、seq 连续、QMAX=0、稳态丢包新增 0、DB 各新增 1800 条、字段隔离 0 异常；热点恢复 46.00–46.37s、Mosquitto 重启恢复 4.27–4.33s ONLINE |
| N5-EF | 后端只读审查、时间戳/LWT 评估、文档整理、全量回归、构建核验、Git 变更审查 | 本报告；`N5_EF_READY_WITH_LIMITATIONS` |

详细架构/协议/字段/恢复机制见 [`n5-network-delivery.md`](n5-network-delivery.md)。

## 2. 后端协议审查结论

完整报告见 [`n5-backend-protocol-audit.md`](n5-backend-protocol-audit.md)。审查为只读进行，**未修改后端生产代码、阈值或告警策略**。

- **实际缺陷：未发现**阻塞 N5 交付的后端协议/告警缺陷。
- **逐项通过**：Topic 路由与 Node ID 查库、三节点归属/在线状态、IA1 温湿度/光照映射、IS1 PIR 映射、SF1 原始 ADC mV 映射、无效字段/null 处理、`ts_ms` 缺失服务器时间回退、SIMULATED 权重隔离、三节点字段隔离。
- **关键确认**：
  - `food_g`/`water_g`：N5 固件固定发送 `null`，后端不产生低重量告警；协议无 source 字段，来源隔离依赖固件（设计限制）。
  - `smoke_mv`：SF1 仅发送原始 ADC mV（66–72mV），不发送 `smoke_alarm`；后端既有 `smoke_mv >= 1500mV` 告警为未标定启发式策略，本次未触发烟雾告警，不将 mV 解释为浓度。
  - `pir_motion`：仅代表人体/热源活动，不代表猫识别。
  - 离线告警：节点恢复 `online:true` 或遥测后可正常重新置在线并刷新状态；D2 断线测试产生的离线告警均属预期。
- **设计限制（记录不修改）**：Topic 节点段未与 payload `node_id` 交叉校验；`ingest_telemetry()` 缺失 `node_id` 默认 `bowls-01`；权重无 source 字段；非法 `ts_ms` 类型会被丢弃；`status online=true` 的 `last_seen_ts_ms` 无单调保护；`smoke_mv` 阈值告警为既有策略。

## 3. 时间戳问题处理结论

### 结论：**保留现状并在文档中明确说明（未修改固件代码）**

- **现状核实**：`pw_sensor_frame_t` 已在采样时保存 `uptime_ms`，Ring 按值拷贝保留该字段；但 `n5_net.c::PublishTelemetry()` 在发布时若 `PwTimeIsSynced()` 为真，会调用 `pw_sensor_frame_set_time(&frame, PwEpochMs(), 1U)`，用**发布时刻**覆盖 `ts_ms`。因此断线缓存帧补发时，`ts_ms` 接近恢复发布时间而非原始采样时刻；D2 日志 `n5d2_hotspot_is1.log` 中 seq=1915–1930 的 16 条补发帧在恢复瞬间集中发出、`ts_ms` 仅在约 0.4s 内递增，可直观证明该限制。
- **未同步行为**：SNTP 未同步时 payload **省略 `ts_ms`**（不将启动时钟伪装为 Unix 时间），后端回退服务器接收时间；已用 D1 SF1 启动 seq=1–3（无 `ts_ms`）至 seq=4（同步后出现）的日志验证。
- **为何不立即修复**：
  1. 采样帧已保留 `uptime_ms`，技术上可扩展 `PwEpochMsAtUptime()` 在 SNTP 同步后用基准换算；但首次同步前采样的帧缺少可靠的采样时刻墙钟基准，用同步后基准回推存在时间语义歧义（且当前 SNTP 基准未补偿请求往返延迟，亚秒级精度未验证），需要新增有效性与精度规则。
  2. N5-C/N5-D 已烧录固件与实板验收证据已冻结；修改固件会使现有烧录 SHA 与实板证据失配，需要重新烧录和复测，而本阶段明确不重复烧录、以已有实板报告作为验收证据。
  3. 保留现状不会导致伪造 Unix 时间或跨板错误，但需明确记录“缓存帧时间戳为补救发布时间”的使用边界。
- **文档落实**：已在 `n5-network-delivery.md`、本报告、`firmware/bearpi-hm-nano2/README.md` 与 `docs/contracts/mqtt_topics.md` 中记录该限制及后续改进方向（采样时标记时间有效性或由网络任务基于 SNTP 基准换算 uptime，需单独设计与复测）。

## 4. LWT 验证状态

**状态：未独立实测（NOT_INDEPENDENTLY_TESTED）。**

- **实现审查**：
  - `pw_mqtt.c::PwMqttConnect()` CONNECT 设置 will flag、will QoS1、will retain，will topic 为 `pet/sensor/<node>/status`，will payload 由 `BuildStatusJson(..., online=0)` 生成（SNTP 已同步时含连接时刻 `ts_ms`，未同步时省略）。
  - `PwMqttDisconnect()` 在优雅断开时发送 DISCONNECT（抑制 LWT）。
  - 后端 `ingest_sensor_status()` 收到 `online:false` 且节点此前在线时生成一次“传感器离线”告警；恢复 `online:true`/遥测后节点恢复在线。逻辑本身已由单元测试与状态测试覆盖。
- **现有实测边界**：正常连接/心跳、热点断线重连、Mosquitto 重启重连已通过，但热点路径节点在检测丢失后调用了 `PwMqttDisconnect()`，Mosquitto 日志记录为客户端关闭，**不能作为 LWT 独立证据**；历史 PR #5 旧 MQTT 节点的复位 LWT 记录不属于 N5-D 固件验证。
- **建议的授权后独立验证步骤**（当前未执行，等待用户单独授权）：
  1. 保持后端、Mosquitto 与三节点在线，用 MQTT 订阅或后端日志记录当前 `online:true` 状态；
  2. 由用户对目标板执行**异常断电/硬复位**（推荐单板操作，不发送 DISCONNECT；不做其他硬件改动），保持其他板不动；
  3. 观察 Broker/后端收到该节点 `pet/sensor/<node>/status` 的 `online:false` 遗嘱（字段仅含本节点），后端生成一次“传感器离线”告警；
  4. 恢复供电后节点自动重连并发布 `online:true`，后端节点恢复在线，后续遥测正常；
  5. 至少重复 2 次并保存 Mosquitto/后端/串口日志；不在测试中制造烟雾或开启蜂鸣器。

## 5. 文档变更清单

| 文件 | 类型 | 内容 |
|---|---|---|
| `docs/experiments/n5-backend-protocol-audit.md` | 新增 | EF-1 后端协议与告警只读审查报告（11 项逐项结论、问题分类、新增后端测试说明） |
| `docs/experiments/n5-network-delivery.md` | 新增 | N5-B/C/D 架构、Topic/Payload、三板字段映射、Node/Client ID、Wi-Fi 恢复、Ring、SNTP/时间戳、后端逻辑、并发结果与限制 |
| `docs/experiments/n5-evidence-index.md` | 新增 | 实板/测试/构建证据索引与 SHA-256 对照，声明临时证据不入库 |
| `docs/experiments/n5-ef-final-report.md` | 新增 | 本最终交付报告 |
| `docs/contracts/mqtt_topics.md` | 修改 | 补充 N5 `env-01`/`pir-01`/`smoke-01` 字段约定、null 权重、原始 `smoke_mv`、`ts_ms` 省略规则、缓存时间戳限制与 LWT 说明 |
| `firmware/bearpi-hm-nano2/README.md` | 修改 | 更新 N5-C/D 完成状态、源码结构、联网构建命令、时间戳限制与历史内容标注 |
| `firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h` | 修改（仅注释） | 修正 SNTP 未同步时时间戳行为的过时注释为“N5 省略 ts_ms、后端回退服务器时间” |

> 临时目录日志、数据库、真实 `purrwatch_config.h`、固件 `.fwpkg`、构建日志和 `.map` 均未复制入仓库，且被 `.gitignore` 忽略。

## 6. 全量测试结果

### 6.1 固件主机测试（gcc，`-std=c99 -O2 -Wall -Wextra -Werror`）

| 测试组 | 命令/源文件 | 实际 checks | 失败 | 结果 |
|---|---|---:|---:|---|
| N4 原有测试 | `test_n4_modules.c` + `sensor_frame.c` + `weight_sim.c` | 226 | 0 | `N4_B_TESTS_PASSED` |
| N5-B Payload + Ring | `test_n5_modules.c` + `n5_payload.c` + `n5_ring.c` + `sensor_frame.c` | 7890 | 0 | `N5_B_TESTS_PASSED` |
| N5-C Policy | `test_n5_policy.c` + `n5_policy.c` | 22 | 0 | `N5_C_POLICY_TESTS_PASSED` |
| N5-D 板型隔离 IA1 | `test_n5_board_identity.c` `-DN4_BOARD_IA1` + identity/payload/frame | 85 | 0 | `N5_D_BOARD_TESTS_PASSED` |
| N5-D 板型隔离 IS1 | 同上 `-DN4_BOARD_IS1` | 88 | 0 | `N5_D_BOARD_TESTS_PASSED` |
| N5-D 板型隔离 SF1 | 同上 `-DN4_BOARD_SF1` | 88 | 0 | `N5_D_BOARD_TESTS_PASSED` |

### 6.2 后端测试（隔离临时 SQLite，`PURRWATCH_MQTT_ENABLED=false`）

- **原有测试**：82 passed（未删除、未跳过任何原有测试）。
- **新增 N5 协议回归测试** `backend/tests/test_n5_backend_protocol.py`：7 passed（覆盖 MQTT dispatch 三节点归属/隔离、未知节点与非法字段、`ts_ms` 缺失回退、null 权重不告警、显式低重量边界、`smoke_mv` 1499.9/1500mV 边界、离线告警与恢复）。
- **全量结果**：**89 passed, 1 warning, 0 failed, 0 skipped**（`Python 3.13` + pytest；唯一 warning 为第三方 `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated`）。
- 环境说明：真实运行库 `data/purrwatch.db` 未被测试污染（测试使用临时目录 `C:\Users\郭\AppData\Local\Temp\opencode\n5ef_backend_full\`）。`ruff check backend/tests/test_n5_backend_protocol.py` 通过。

### 6.3 环境依赖与未执行项

- 本阶段未执行新的实板测试/烧录（按任务要求）；现有 N5-C/N5-D 实板证据见证据索引。
- LWT 独立异常断开测试未执行（等待单独授权，步骤见第 4 节）。
- 不适用/不执行：真实烟雾/加热、PPM/电压安全测量、蜂鸣器声音、真实称重、猫个体识别。

## 7. 三种固件构建结果与 SHA-256

构建环境：VMware 虚拟机 SDK `/home/bearpi/project/bearpi-hm_nano_2`，SDK commit `d8da441c85f2a5c38c5438bc63baa3116f1399bb`；构建前核对仓库与 SDK `app/purrwatch_node`（含 `include/`、`src/`）**35/35 文件哈希一致**；SDK 真实 `purrwatch_config.h`（SHA-256 `12af000d…3654`）未被修改且仅在 SDK 本地。

构建命令（三个板型依次执行）：

```bash
export PATH=$HOME/tools:$HOME/tools/cc_riscv32_musl/bin:$HOME/.local/bin:$PATH
cd /home/bearpi/project/bearpi-hm_nano_2
hb build -f --gn-args 'n4_board="IA1" n5_net=true'
hb build -f --gn-args 'n4_board="IS1" n5_net=true'
hb build -f --gn-args 'n4_board="SF1" n5_net=true'
```

| 板型 | 构建结果 | 大小（bytes） | SHA-256（EF-4 当前源码构建） | 构建日志/归档（本地忽略目录） |
|---|---|---:|---|---|
| IA1 | `EXIT_CODE=0`，`build success` | 1,514,860 | `8e6f8f787badc128f03d56af6d4d711cdf75cf707ff64c1a56a9d435e0b057d0` | `build/n5ef/purrwatch_n5ef_ia1.fwpkg`、`n5ef_ia1_build.log`、`_meta.txt` |
| IS1 | `EXIT_CODE=0`，`build success` | 1,510,700 | `768a41929b44223f8ba4d3712c58fa78edf17f07a69649fe7fde8961ee91b168` | `build/n5ef/purrwatch_n5ef_is1.fwpkg`、`n5ef_is1_build.log`、`_meta.txt` |
| SF1 | `EXIT_CODE=0`，`build success` | 1,514,284 | `3ebe6d198ab32e242e2a77c1a9a3bfd7db555456a90b73d7efb3af7f09828086` | `build/n5ef/purrwatch_n5ef_sf1.fwpkg`、`n5ef_sf1_build.log`、`_meta.txt` |

- 三个配置均确认 GN 参数包含 `n4_board="<板型>" n5_net=true`，无 PurrWatch/N5 源码编译 warning（构建日志中仅有 2 条 SDK 构建框架依赖校验 warning）；构建日志无 `paho`/`mqtt_al` 相关输出。
- SDK 四个 ADC 补丁文件哈希构建前后不变（`hal_iot_adc.c` `76a0d28e…186d`、`hal_adc_v154.c` `20c414b6…5c3a`、`hal_adc_v154_regs_op.c` `626ce3d7…23ec`、`hal_adc_v154_regs_op.h` `169701fc…1a8d`），SDK 本地 `purrwatch_config.h` 哈希不变；SDK `git status` 与构建前一致。
- **与已烧录归档对照**：IS1/SF1 重建大小与已烧录归档一致，但 SHA-256 不同；IA1 当前源码已包含 N5-D 统一 identity 改动，重建大小/SHA 与 N5-C 归档不同。仓库源码与 SDK 同步校验一致，本阶段未重新烧录，因此实板验收证据仍对应已烧录归档 SHA（见证据索引与最终 Git/限制说明）。

## 8. 实板验收证据索引

完整索引见 [`n5-evidence-index.md`](n5-evidence-index.md)。核心结论对应临时目录文件：

| 结论 | 证据文件（均在 `C:\Users\郭\AppData\Local\Temp\opencode\`） | 结果 |
|---|---|---|
| N5-C IA1 5 分钟稳态 | `n5c_ia1_5min.log`、`n5c_ia1_5min_summary.txt` | 330 条/1.0000s/0 丢包/后端新增 499 |
| N5-C IA1 热点与 Broker 恢复 | `n5c_d_hotspot_recovery2_summary.txt`、`n5c_e_mosquitto_restart_summary.txt` | 17.02s / 9.72s 恢复 |
| N5-D1 IS1 实板 | `n5d_is1_boot.log`、`n5d_is1_run_summary.txt`、`n5d_is1_d_recovery_summary.txt`、`n5d_is1_e_mosq_restart_summary.txt` | PIR true 4 次；后端 248 条含 true 9；恢复通过 |
| N5-D1 SF1 实板 | `n5d_sf1_boot.log`、`n5d_sf1_run_summary.txt`、`n5d_sf1_d_recovery_summary.txt`、`n5d_sf1_e_mosq_restart_summary.txt` | 68–71mV/beep OFF；后端 202 条；烟雾告警 0 |
| N5-D2 30 分钟并发 | `n5d2_concurrent_*_ia1/is1/sf1.log`、`n5d2_concurrent_summary.txt` | 三节点各 1800 条、1.0000s、seq 连续、QMAX=0、稳态丢包 0、DB 各新增 1800、字段隔离 0 异常 |
| N5-D2 热点断线恢复 | `n5d2_hotspot_*` 日志与 `n5d2_hotspot_summary.txt` | 三节点断线退避、46.00–46.37s 恢复、ring full 20/20/21、drop 0→1/0→1/20→22 |
| N5-D2 Mosquitto 重启恢复 | `n5d2_mosq_*` 日志与 `n5d2_mosq_summary.txt` | 4.27–4.33s ONLINE、9.69–9.95s 内各 ≥8 条 tx |
| 烧录成功 | `A:\BurnTool_H3863\optLog\optLog_20261225100909.txt` | IS1 COM4、SF1 COM5 均记录`烧写成功` |
| EF-4 测试/构建 | `n5ef_host/`、`n5ef_backend_full/`、`firmware/bearpi-hm-nano2/build/n5ef/` | 见第 6/7 节 |

> 证据文件与数据库均为本机临时/运行文件，未进入 Git；索引中不含真实密码或 Token。

## 9. 已知限制

1. **LWT 未独立实测**（N5-D 固件）；热点/Broker 恢复已验证，不等于异常断开遗嘱验证。
2. **缓存帧时间戳**：断线重连后补发的 Ring 帧 `ts_ms` 使用发布时刻，不精确代表原始采样时间；帧内 `uptime_ms` 保留但当前未换算。
3. **SNTP 首次同步前**省略 `ts_ms`，后端用服务器接收时间回退；同步成功后无运行期再同步，长期漂移未标定。
4. **后端设计限制**：Topic 节点段未与 payload `node_id` 交叉校验；`node_id` 缺失默认 `bowls-01`；权重协议无 source 字段；`smoke_mv >= 1500mV` 为未标定启发式告警策略；非法 `ts_ms` 会丢消息；`status online=true` 无 `last_seen` 单调保护。
5. **固件/构建限制**：当前源码重建 IS1/SF1 与已烧录归档大小一致但 SHA 不同（构建元数据差异）；IA1 当前源码含 N5-D identity 改动，重建 SHA 与 N5-C 归档不同；本阶段不重新烧录，实板证据对应旧归档 SHA。
6. **Client ID 稳定性**：D1 曾观察到多次 Reset 后 MAC 后缀变化；D2 单轮内稳定，后续如需长时间多会话管理应评估 MAC 获取与会话策略。
7. **能力/安全边界**：未制造烟雾/明火、未做 PPM 或电压安全测量、未开启蜂鸣器/未测声音、无真实称重、PIR 不代表猫识别；未做小时级老化测试。
8. **环境依赖**：COM 号/热点网段/本机 IP 随环境变化，真实配置在本地 `purrwatch_config.h` 不提交；临时日志和数据库不提交。

## 10. Git 最终状态

- 分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`8bd401c7b2b34532656697ca9b170205407f0238`
- 暂存区：空（未执行 `git add`）；未执行任何 Git 写操作；无提交、无推送、无 PR、无分支/历史操作。
- `git diff --check`：返回 0。
- 已跟踪文件修改（7 个）：
  - `docs/contracts/mqtt_topics.md`
  - `firmware/bearpi-hm-nano2/README.md`
  - `firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn`
  - `firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c`
  - `firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h`
  - `firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h`
  - `firmware/bearpi-hm-nano2/app/purrwatch_node/pw_net.c`
- 未跟踪文件（18 个，含本报告）：
  - `backend/tests/test_n5_backend_protocol.py`
  - `docs/experiments/n5-backend-protocol-audit.md`
  - `docs/experiments/n5-evidence-index.md`
  - `docs/experiments/n5-network-delivery.md`
  - `docs/experiments/n5-ef-final-report.md`
  - `firmware/bearpi-hm-nano2/include/n5_identity.h`
  - `firmware/bearpi-hm-nano2/include/n5_net.h`
  - `firmware/bearpi-hm-nano2/include/n5_payload.h`
  - `firmware/bearpi-hm-nano2/include/n5_policy.h`
  - `firmware/bearpi-hm-nano2/include/n5_ring.h`
  - `firmware/bearpi-hm-nano2/src/n5_identity.c`
  - `firmware/bearpi-hm-nano2/src/n5_net.c`
  - `firmware/bearpi-hm-nano2/src/n5_payload.c`
  - `firmware/bearpi-hm-nano2/src/n5_policy.c`
  - `firmware/bearpi-hm-nano2/src/n5_ring.c`
  - `firmware/bearpi-hm-nano2/tests/test_n5_board_identity.c`
  - `firmware/bearpi-hm-nano2/tests/test_n5_modules.c`
  - `firmware/bearpi-hm-nano2/tests/test_n5_policy.c`
- 审查结论：
  - N4 已提交核心实现（`sensor_frame`、`weight_sim`、各传感器驱动等）未被修改；4 个已跟踪固件文件的改动均集中在 N5 可选接入、板型 Node ID 与 Wi-Fi/DHCP 重连修复，默认 `n5_net=false` 保持 N4 离线行为。
  - 未发现无关文件、真实 Wi-Fi 凭据、Token、`purrwatch_config.h`、`data/` 数据库或 `storage/` 文件混入跟踪范围；`purrwatch_config.example.h` 仅含占位符。
  - 固件 `build/` 目录被 `.gitignore` 忽略，构建产物/日志/`.map` 不会进入提交；SDK 独立工作区（`/home/bearpi/project/bearpi-hm_nano_2`）与 PurrWatch 仓库分离，SDK ADC 补丁文件与 SDK 本地配置未被此次变更带入仓库。

## 11. 推荐提交文件清单

建议按职责拆分为 3 个提交（等待用户单独授权后再执行）：

### 提交 1：固件（17 个文件）

```text
firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h
firmware/bearpi-hm-nano2/app/purrwatch_node/pw_net.c
firmware/bearpi-hm-nano2/include/n5_identity.h
firmware/bearpi-hm-nano2/include/n5_net.h
firmware/bearpi-hm-nano2/include/n5_payload.h
firmware/bearpi-hm-nano2/include/n5_policy.h
firmware/bearpi-hm-nano2/include/n5_ring.h
firmware/bearpi-hm-nano2/src/n5_identity.c
firmware/bearpi-hm-nano2/src/n5_net.c
firmware/bearpi-hm-nano2/src/n5_payload.c
firmware/bearpi-hm-nano2/src/n5_policy.c
firmware/bearpi-hm-nano2/src/n5_ring.c
firmware/bearpi-hm-nano2/tests/test_n5_board_identity.c
firmware/bearpi-hm-nano2/tests/test_n5_modules.c
firmware/bearpi-hm-nano2/tests/test_n5_policy.c
```

### 提交 2：文档与注释（7 个文件）

```text
docs/contracts/mqtt_topics.md
docs/experiments/n5-backend-protocol-audit.md
docs/experiments/n5-evidence-index.md
docs/experiments/n5-network-delivery.md
docs/experiments/n5-ef-final-report.md
firmware/bearpi-hm-nano2/README.md
firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h
```

### 提交 3：后端测试（1 个文件）

```text
backend/tests/test_n5_backend_protocol.py
```

## 12. 推荐提交说明及 PR 描述

### 推荐提交说明

```text
feat(firmware): complete multi-board Wi-Fi MQTT integration
```

（提交 2 使用 `docs(n5): document multi-board network delivery and EF acceptance`；提交 3 使用 `test(backend): cover N5 sensor protocol and alert boundaries`。）

### 推荐 PR 标题与描述

**Title:** `feat(firmware): complete multi-board Wi-Fi MQTT integration`

**Body:**

```markdown
## Summary
- Complete N5-B/C/D multi-board Wi-Fi/SNTP/MQTT integration for BearPi-HM Nano 2:
  IA1 (`env-01`), IS1 (`pir-01`), SF1 (`smoke-01`), with `ALL` kept offline.
- Add board-agnostic payload/ring/policy/identity modules and optional `n5_net=true`
  single-board network build without linking third_party Paho.
- Add N5 protocol/alert-boundary backend regression tests and N5-EF delivery docs.

## Key behavior
- Telemetry: `pet/sensor/<node>/telemetry`, QoS0, `normal` 1 Hz.
- Status/LWT: `pet/sensor/<node>/status`, QoS1+retain, 10 s heartbeat.
- IA1 reports temp/humidity/illuminance; IS1 reports `pir_motion` (human/heat activity only);
  SF1 reports raw `smoke_mv` ADC mV only (no PPM, no `smoke_alarm`, buzzer OFF).
- `food_g`/`water_g` are always explicit null on N5 boards (SIMULATED weights never published).
- `ts_ms` omitted until SNTP sync; backend falls back to server receive time.
- Ring buffer capacity 16, drop-newest, bounded reconnect backoff 2s→30s.

## Validation
- Host: N4 226 checks, N5-B 7890, N5-C policy 22, N5-D IA1/IS1/SF1 85/88/88 — all 0 failures.
- Backend: 89 passed (82 existing + 7 new), 0 failed/skipped, isolated SQLite.
- Firmware builds: IA1/IS1/SF1 `hb build -f --gn-args 'n4_board="<board>" n5_net=true'`
  all exit 0 / build success; no PurrWatch source warnings; SDK ADC/config unchanged.
- Real-board: N5-C IA1 330 s; N5-D1 IS1/SF1 single-board; N5-D2 30 min concurrent
  (1800 records per board at 1.0000 s, 0 steady-state drops, DB +1800 each),
  hotspot disconnect/recovery and Mosquitto restart recovery all passed.

## Known limitations (documented)
- LWT abnormal-disconnect path is not independently hardware-tested yet;
  hotspot/Broker recovery passed. Dedicated authorized test steps are in the EF report.
- Buffered frames republished after reconnect carry publish-time `ts_ms`
  (not original sample time); current SNTP/pre-sync semantics retained and documented.
- Backend limitations recorded in audit: topic node segment not cross-checked with payload
  `node_id`; weight payload has no source flag; `smoke_mv` 1500 mV rule is a legacy heuristic.

## Notes
- No backend production code/threshold/alert-policy changes.
- No real config/password/database/build artifacts/logs committed.
- EF phase performed no git write operations; wait for review before merge.
```

---

**最终判定：`N5_EF_READY_WITH_LIMITATIONS`**（功能、回归、构建与变更审查均通过；限制项为 LWT 未独立实测、缓存帧时间戳限制与已记录的后端/构建边界）。本阶段到此停止，等待用户审阅并决定是否授权 Git 提交与推送。
