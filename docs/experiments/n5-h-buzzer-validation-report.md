# N5-H E53-SF1 蜂鸣器实板验证报告

**最终状态：`N5_H_READY_WITH_LIMITATIONS`**

- 目标：在 N5 与 N6 之间独立验证 BearPi-HM Nano 2 + E53-SF1 蜂鸣器的实际发声、关闭和异常保护能力。
- 结论摘要：第一次蜂鸣成功（约 500 ms，用户听到并确认自动停止），默认 OFF 与 AUTO_OFF 关闭有效，异常时保持 OFF 并停止测试；正式 N5 SF1 固件已恢复且网络/后端回归通过。**但现有 SDK/驱动在第一次 OFF 后无法再次启动 PWM3，第二次触发返回 `START_FAILED`，因此重复触发与“发声期间主动发送 `BUZZER_OFF`”未能在实板上完成验证**；按异常停止流程终止后续触发并保留正式固件。烟雾检测准确性不在本阶段验证范围。

---

## 1. H1 蜂鸣器驱动审查结果

审查依据：仓库 `firmware/bearpi-hm-nano2/app/purrwatch_node/e53_sf1.c/.h`、`n1_env_main.c`、`BUILD.gn` 及虚拟机 SDK 中官方 E53-SF1 示例、`hal_iot_pwm.c`、`iot_pwm.h`、`pwm.c`。

- **目标设备确认**：操作前重新扫描 Windows 串口，仅检测到 `USB-SERIAL CH340 (COM5)`，VID/PID `1A86:7523`；COM3/COM4 不存在。只读串口日志确认 `[SF1] ... adc=OK beep=OFF`，板型为 SF1；H4 启动测试固件后捕获 `[N4] board=SF1`。
- **驱动实现**：
  - 蜂鸣器 GPIO 11，复用 `IOT_GPIO_FUNC_GPIO_11_PWM3_OUT`，PWM 端口 3，占空比 50%，频率 4000 Hz。
  - `e53_sf1_beep_init()` 初始化 GPIO11/PWM3 后调用 `IoTPwmStop(3)`，软件状态置 `E53_SF1_BEEP_OFF`，默认 OFF。
  - `e53_sf1_beep_set(E53_SF1_BEEP_ON)` 调用 `IoTPwmStart(3, 50, 4000)`；`e53_sf1_beep_set(E53_SF1_BEEP_OFF)` 调用 `IoTPwmStop(3)`；底层失败时返回错误且不把软件状态伪装为 OFF。
  - `e53_sf1_beep_get_state()` 返回驱动维护状态；`e53_sf1_beep_init()` 重复调用在状态 ON 时执行停止。
- **N4/N5 主任务路径**：全仓库检索确认 `e53_sf1_beep_set` 只存在于驱动本身，`n1_env_main.c` 只调用 `e53_sf1_beep_init()` 和 `e53_sf1_beep_get_state()`，无开启调用；N5 网络任务不访问蜂鸣器；不存在由 MQ-2 ADC 值自动触发蜂鸣器的路径。
- **N5 正式固件配置与 SHA-256**：正式构建配置为 `n4_board="SF1" n5_net=true`；原正式归档 `firmware/bearpi-hm-nano2/build/n5d/purrwatch_n5d_sf1.fwpkg` 大小 **1,514,284 bytes**，SHA-256 `ddb3e9bc9759fe3aa36b2fcc4910a02bc8a65f673879edc4c93422b54d158bc7`。EF-4 同源码重建文件 `build/n5ef/purrwatch_n5ef_sf1.fwpkg` 大小相同，SHA-256 `3ebe6d198ab32e242e2a77c1a9a3bfd7db555456a90b73d7efb3af7f09828086`。H5 恢复使用原正式归档 `purrwatch_n5d_sf1.fwpkg`。
- **H1 结论**：可以在不改动 ADC 驱动与 N5 网络逻辑的前提下实现受限测试模式；现有驱动没有最长鸣响/触发次数限制，必须由测试模式保护。原有驱动在 OFF 后再次 ON 的能力未能在 H1 静态审查中确认，H4 实测证实存在限制（见第 7–8 节）。

## 2. GPIO/PWM 控制方式及证据

- 仓库驱动与 SDK 官方示例（`C1_e53_sf1_mq2/src/E53_SF1.c`、`D6_iot_cloud_oc_smoke/src/E53_SF1.c`）一致：
  - 初始化：`IoTGpioInit(11)`、`IoTGpioSetFunc(11, IOT_GPIO_FUNC_GPIO_11_PWM3_OUT)`、`IoTGpioSetDir(11, OUT)`、`IoTPwmInit(3)`
  - 开启：`IoTPwmStart(3, 50, 4000)`
  - 关闭：`IoTPwmStop(3)`
- SDK 适配层 `hal_iot_pwm.c`：`IoTPwmStart` 校验 duty 1–99，计算 `high_time = period * duty / 100`、`low_time = period - high_time`，调用 `uapi_pwm_open`、`uapi_pwm_set_group`、`uapi_pwm_start_group`；`IoTPwmStop` 调用 `uapi_pwm_stop_group`。
- **有效电平限制**：仓库源码、官方示例和 HAL 实现均未记录 E53-SF1 蜂鸣器驱动电路的高/低电平有效说明；本阶段**不假设也不宣称有效电平**，仅采用官方示例与现有驱动确认的控制语义（PWM 输出=ON，PWM 停止=OFF）。
- 实板第一次触发期间串口 `[SF1] seq=24 adc_mv=63 adc=OK beep=ON` 与 `[BUZZER_TEST] TRIGGERED ... beep=ON` 共同证明驱动状态进入 ON；随后 `AUTO_OFF ... beep=OFF` 与后续 `[SF1] ... beep=OFF` 确认关闭；用户确认听到约 0.5 秒蜂鸣且随后无声。

## 3. 测试入口和保护机制

新增文件：

```text
firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h
firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c
firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h
firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c
firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c
```

修改文件（仅测试开关与入口挂接）：

```text
firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn   (+23 lines)
firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c (+12 lines)
```

未修改 `e53_sf1.c/.h`、MQ-2 ADC 驱动、`n5_net.c`、`pw_net.c`、`pw_mqtt.c`、正式配置与已验收传感器驱动。

- GN 开关 `buzzer_test=true` 仅在 `n4_board="SF1"` 下允许编译；正式构建默认 `false`，不包含测试任务/命令入口，蜂鸣器保持 OFF。
- 测试模式通过 UART0（115200）RX 中断回调接收串口命令，任务解析完整行；不阻塞 N5 网络任务，不读取/触发烟雾 ADC。
- 串口命令：
  - `BUZZER_TEST`：默认 500 ms
  - `BUZZER_TEST <ms>`：仅接受 50–900 ms；小于 50、大于 900、非数字或多余参数拒绝且保持 OFF
  - `BUZZER_OFF`：主动关闭
- 保护机制：
  - 上电默认 OFF，无自动触发路径
  - 硬最大单次鸣响 **900 ms**（低于 1 秒上限，留调度/日志余量）
  - 独立 10 ms 保护任务执行超时关闭，输入任务阻塞时仍可关断
  - 单次上电最多 3 次成功触发，第 4 次返回 `REJECTED_LIMIT` 且不发声
  - 两次触发间隔至少 2000 ms（从上一次成功 OFF 开始计算）
  - 非法命令、命令过长、RX 溢出/错误、输入行 2000 ms 超时均强制 OFF
  - 关闭失败时持续重试并输出 `STOP_FAILED`，需按安全规程立即断电
- 实板启动确认测试模式已启用并进入 ARMED：

```text
[N4] board=SF1
[SF1] init OK adc_ch=5 beep=OFF
[BUZZER_TEST] mode enabled command=BUZZER_TEST [ms] off=BUZZER_OFF max_on_ms=900 max_triggers=3 interval_ms=2000
[BUZZER_TEST] ARMED max_on_ms=900 max_triggers=3 min_interval_ms=2000
```

## 4. 主机测试结果

采用 `gcc -std=c99 -O2 -Wall -Wextra -Werror`：

| 测试 | 结果 |
|---|---|
| 新增 N5-H 蜂鸣器安全策略测试 `test_n5h_buzzer.c` | **135 checks，0 failures** |
| N4 原有测试 | 226 checks，0 failures |
| N5-B Payload/Ring 测试 | 7890 checks，0 failures |
| N5-C Policy 测试 | 22 checks，0 failures |
| N5-D 板型隔离测试 | IA1 85 / IS1 88 / SF1 88 checks，全部 0 failures |

新增测试覆盖：接口命令解析、默认 OFF、无自动触发、自动关闭、最大时长/上限拒绝、重复触发间隔、3 次上限、运行中重复触发拒绝、运行中非法命令强制 OFF、关闭失败重试与恢复、启动失败保持 OFF、强制关闭、32 位时间回绕、事件名称。

## 5. 测试固件构建信息与 SHA

- 构建命令：

```bash
hb build -f --gn-args 'n4_board="SF1" n5_net=true buzzer_test=true'
```

- 结果：`EXIT_CODE=0`，`build success`；无 PurrWatch/N5-H 源码编译警告；构建前后 SDK 四个 ADC 补丁文件哈希不变，SDK 本地 `purrwatch_config.h` 哈希不变（`12af000d…3654`），SDK `git status` 不变。
- 测试固件：`firmware/bearpi-hm-nano2/build/n5h/purrwatch_n5h_sf1_buzzer_test.fwpkg`
  - 大小：**1,519,852 bytes**
  - SHA-256：**`544552741d0f512c40906c0918dab66aa18d100467b8f40e78d99738f96f38d3`**
  - 固件字符串含 `BUZZER_TEST`、`BUZZER_OFF`、`AUTO_OFF`、`REJECTED_LIMIT` 标记。
- 相比正式 N5 SF1 的代码差异：
  - `BUILD.gn`：+23 行（`buzzer_test` 开关、SF1 断言、测试源文件、SDK UART 头文件路径）
  - `n1_env_main.c`：+12 行（测试编译开关下包含并启动测试入口）
  - 新增 5 个 N5-H 文件；未修改 ADC 驱动、蜂鸣器驱动、N5 网络/MQTT 源码。
- 仅构建 SF1 测试固件，未重新构建或修改 IA1、IS1 固件。

## 6. 实板烧录和串口信息

- 操作前现场重新枚举：仅 COM5 存在，USB-SERIAL CH340，`VID_1A86&PID_7523`。
- H4 测试固件烧录（用户通过 BurnTool 执行）：
  - 烧写时间：`2026-12-26-15:02:13 ~ 15:02:58`
  - 文件：`A:/桌面/purrwatch/firmware/bearpi-hm-nano2/build/n5h/purrwatch_n5h_sf1_buzzer_test.fwpkg`
  - COM：COM5；结果：`成功`（BurnTool optLog）
  - 启动日志：`[N4] board=SF1`、`[SF1] init OK adc_ch=5 beep=OFF`、`[N5] task started node=smoke-01`、`[BUZZER_TEST] mode enabled ...`、`[BUZZER_TEST] ARMED ...`
- H5 恢复正式固件烧录（用户通过 BurnTool 执行）：
  - 烧写时间：`2026-12-26-15:05:22 ~ 15:05:51`
  - 文件：`A:/桌面/purrwatch/firmware/bearpi-hm-nano2/build/n5d/purrwatch_n5d_sf1.fwpkg`
  - COM：COM5；结果：`成功`（BurnTool optLog）
- 串口采集与证据文件：
  - 测试固件完整启动日志：`C:\Users\郭\AppData\Local\Temp\opencode\n5h_boot_full.log`
  - H4 触发/响应日志：`C:\Users\郭\AppData\Local\Temp\opencode\n5h_h4_test.log`
  - H4 自动化测试脚本：`C:\Users\郭\AppData\Local\Temp\opencode\n5h_h4_test.py`
  - 正式固件恢复启动日志：`C:\Users\郭\AppData\Local\Temp\opencode\n5h_restore_boot.log`
  - 正式固件网络/后端回归日志：`C:\Users\郭\AppData\Local\Temp\opencode\n5h_restore_network.log`

## 7. 实际发声次数与时长

| 项目 | 实测结果 |
|---|---|
| 成功发声触发次数 | **1 次**（第一次；后续未成功发声） |
| 第一次命令/动作 | `BUZZER_TEST`（默认 500 ms） |
| 第一次串口 TRIGGERED 日志 | `[BUZZER_TEST] TRIGGERED count=1 duration_ms=500 beep=ON`（主机时间 1249.6 ms） |
| 第一次 ON 传感器采样证据 | `[SF1] seq=24 adc_mv=63 adc=OK beep=ON`（主机时间 1645.7 ms） |
| 第一次 AUTO_OFF 日志 | `[BUZZER_TEST] AUTO_OFF elapsed_ms=500 beep=OFF`（主机时间 1737.2 ms） |
| 第一次主机日志时间差 | **487.5 ms**（TRIGGERED 到 AUTO_OFF，≤1000 ms） |
| 用户听觉确认 | **听到 1 声约 0.5 秒蜂鸣，随后完全无声** |
| 第二次触发 | `BUZZER_TEST 900`（主机时间 5297.5 ms，距上次 OFF 超过 2 秒）返回 `[BUZZER_TEST] START_FAILED beep=OFF`（5325.4 ms） |
| 第二次发声 | **未发声**（无 `beep=ON`、无 `TRIGGERED`、用户未听到） |
| 第三次/后续触发 | **未执行**（按异常停止流程终止）；总成功发声次数未超过 3 次 |
| 测试结束后状态 | 多次 `BUZZER_OFF` 返回 `[BUZZER_TEST] OFF beep=OFF`；正式固件恢复后持续 `beep=OFF` |

## 8. 自动关闭和异常保护结果

### 通过项

- 上电默认 OFF：测试固件启动及 ARMED 前后 `[SF1] ... beep=OFF`，无自动发声。
- 第一次触发自动关闭：500 ms 后 `AUTO_OFF elapsed_ms=500 beep=OFF`，`[SF1] seq=25 ... beep=OFF`，用户确认声音停止。
- 测试结束后保持 OFF：紧急停止期间连续 `BUZZER_OFF` 全部返回 `[BUZZER_TEST] OFF beep=OFF`；串口持续 `[SF1] adc=OK beep=OFF`；无 HardFault、PANIC、看门狗或异常重启；ADC 读数约 59–64 mV 全部 `adc=OK`。
- 异常处理：第二次触发 `START_FAILED` 后**立即停止后续蜂鸣测试**，未产生持续鸣响，未超过 3 次触发限制；用户确认当前无声。

### 未通过/未完成项（关键限制）

- **第二次及后续触发失败（START_FAILED）**：第一次 `AUTO_OFF` 之后，再次调用现有 `e53_sf1_beep_set(ON)` 失败，`IoTPwmStart` 返回非成功，`n5h_buzzer_logic` 输出 `START_FAILED beep=OFF`，蜂鸣器保持 OFF。
- **根因定位（SDK 只读审查）**：
  - `hal_iot_pwm.c::IoTPwmStart()` 每次调用 `uapi_pwm_open(port, &cfg)` 后调用 `uapi_pwm_set_group(port, &port, 1)`。
  - SDK `pwm.c::uapi_pwm_set_group()` 在检测到该 channel 已属于任意 PWM group 时直接返回 `ERRCODE_PWM_INVALID_PARAMETER`（`if ((g_pwm_group[i] & channel_id) > 0) return ERRCODE_PWM_INVALID_PARAMETER;`）。
  - `IoTPwmStop()` 只调用 `uapi_pwm_stop_group()`，停止动作但不调用 `uapi_pwm_clear_group()`/`uapi_pwm_close()` 清除 group 占用；因此第一次 OFF 后 channel 3 仍属于 group 3，第二次 `uapi_pwm_set_group` 失败，导致 `START_FAILED`。
  - 本阶段要求不修改已验收驱动，且出现异常后必须停止测试，因此未修改 `e53_sf1.c` 蜂鸣器/ADC 驱动，也未绕过保护重试。
- **发声期间主动关闭命令未在实板验证**：`BUZZER_OFF` 在空闲/启动失败状态下多次返回 `OFF beep=OFF`，逻辑与主机测试证明有效；但第二次触发未进入 ON，因此无法在真实发声期间发送 `BUZZER_OFF` 验证提前关闭。第一次自动关闭使用同一 `e53_sf1_beep_set(OFF)` 路径且成功。
- **第 3 次触发、最多 3 次上限/2 秒间隔/非法命令/输入超时的实板演练未执行**：因第 2 次异常后停止，仅在主机测试中全部通过（135 checks）。
- 若后续要完整验证重复触发与主动关闭，需要单独授权修改蜂鸣器 PWM 启停实现（例如在停止时正确清理 PWM group 或采用 SDK 支持的 close/reopen 语义，保持 ADC 驱动不变），重新构建测试固件并重新进行完整 H4 测试；在此之前不得宣称蜂鸣器支持重复触发。

## 9. 正式固件恢复 SHA

- 恢复文件：`firmware/bearpi-hm-nano2/build/n5d/purrwatch_n5d_sf1.fwpkg`
- 文件大小：**1,514,284 bytes**
- SHA-256：**`ddb3e9bc9759fe3aa36b2fcc4910a02bc8a65f673879edc4c93422b54d158bc7`**
- 与恢复前原正式归档 SHA-256 完全一致；BurnTool optLog 记录 `COM5`、文件路径及 `烧写结果：成功`（2026-12-26-15:05:22~15:05:51）。
- 恢复启动验证：`[N4] board=SF1`、`[SF1] init OK adc_ch=5 beep=OFF`、`[N5] task started node=smoke-01`、`[SF1] seq=1 adc_mv=61 adc=OK beep=OFF`；**未出现任何 `[BUZZER_TEST]` 日志**，确认测试入口未进入正式固件。

## 10. N5 网络功能回归结果

- 网络环境恢复：用户开启手机热点 SSID 14 并将电脑连回（WLAN IP `10.186.25.124`）；启动 Docker Desktop 后 `purrwatch-backend`、`purrwatch-mosquitto` 正常运行。
- 正式固件联网状态：
  - 60 秒串口捕获中 `[N5] status online=true` 约每 10 秒出现；
  - `[N5] tx` 共 **70 条**，seq `76→145` 连续，`ts_ms` 增量全部为 **1000 ms**（1Hz）；
  - payload 全部为 `{"node_id":"smoke-01","ts_ms":...,"smoke_mv":60..64,"food_g":null,"water_g":null,"sampling_mode":"normal"}`，无 `smoke_alarm`/`ppm`/`beep`/跨板字段；
  - Mosquitto 日志确认 `purrwatch-smoke-01-c80073fc5956` 已连接；`purrwatch-backend` 无近期错误日志。
- 后端核对（本地运行库 `data/purrwatch.db` 与 API）：
  - 节点 `smoke-01`：`online=true`、`owner_id=1`（demo）、`last_seen_ts_ms` 距查询时刻约 1.2 秒；
  - 最近 30 条 `sensor_readings`：`smoke_mv` 范围 **61–63 mV**，无 NULL；`smoke_alarm` 全部 NULL；其余温度/湿度/光照/PIR 字段全部 NULL；`food_g`/`water_g` 全部 NULL；`sampling_mode=normal`、`owner_id=1`；
  - API `/api/telemetry/latest?node_id=smoke-01` 返回 `smoke_mv=63.0`、`smoke_alarm=null`、其他传感器字段 null；
  - 烟雾相关告警：**0 条**；后端没有把未经标定的 ADC 值解释为 `smoke_alarm` 或浓度；
  - 其他节点 `env-01`/`pir-01` 当前离线（未接入 IA1/IS1），无新增测试串扰。
- 正式固件回归期间 `[SF1]` 70 条：`adc=OK` 70/70、`beep=OFF` 70/70、`beep=ON` 0、ADC ERROR 0、无 HardFault/PANIC/重启。`drops` 维持此前离线累计值 51，恢复在线后稳态新增 0。

## 11. Git 状态

- 分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`02e04246dbd044718b98e70a8caaa2ac359294d4`（与远端同步）
- 本阶段未执行任何 Git 写操作（无 add/commit/push/PR/merge/rebase/reset/clean/stash/restore）。
- 工作区修改/新增：
  - 已跟踪修改：`firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn`、`firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c`
  - 本阶段新增未跟踪文件：`firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h`、`firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c`、`firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h`、`firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c`、`firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c`、本报告
  - 原有未跟踪文件保留：`docs/experiments/n5-g-git-delivery-report.md`
- `git diff --check` 返回 0；N5-G 已提交成果未修改；测试固件及日志位于忽略的 `build/` 与临时目录，未提交。
- SDK 工作区仅同步 `purrwatch_node` 源码用于构建测试固件；四个 ADC 补丁文件、`purrwatch_config.h` 哈希与 SDK `git status` 均未变化。

## 12. 未验证事项与限制

1. **重复触发/主动关闭实板未完成**：现有 SDK PWM group 分配逻辑导致第一次 OFF 后第二次 `IoTPwmStart` 失败（`START_FAILED`）；需后续修复蜂鸣器驱动启停实现后重新验证，不在本阶段擅自修改已验收驱动。
2. **有效电平未确认**：未从原理图/硬件资料确认 E53-SF1 蜂鸣器驱动电路高低电平有效，不将软件控制语义等同于电气极性结论。
3. **声音强度、频率、音量和声压**未测量；发声为用户听觉确认（约 0.5 秒）及串口时间戳证据，不是声学仪器测量。
4. **第 3 次触发及上限/间隔/非法输入/超时**未在实板演练（主机测试覆盖）；H4 第 2 次异常后按安全规程停止。
5. **烟雾检测准确性**未验证；未制造烟雾、未加热 MQ-2、未进行 PPM/电压安全测量；仅验证蜂鸣器链路与默认 OFF/ADC 不自动触发。
6. **测试固件与正式固件均含 N5 网络任务**；H4 期间因热点未恢复出现 `[N4] WARN n5 ring full; frame dropped`，不影响蜂鸣器测试；H5 已恢复热点并确认网络/后端正常。
7. 正式固件恢复验证使用原归档 SHA，未能读取芯片内部镜像做逐字节回读；通过 BurnTool 烧写成功记录、本地归档 SHA-256 一致及启动日志无测试入口相互印证。
