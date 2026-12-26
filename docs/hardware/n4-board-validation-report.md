# N4 BearPi-HM Nano2 硬件集成与实板验证报告

本文档汇总 PurrWatch BearPi-HM Nano2 固件 N4 阶段的统一采集帧、板型隔离配置、正式固件构建、三块独立主控串口映射、烧录和实板验证结果。

## 1. N4 阶段完成情况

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

## 2. 硬件拓扑与串口映射

N4 实板验证使用三块相互独立的 BearPi-HM Nano2 主控，每块主控通过 USB 连接电脑并分别连接一块 E53 扩展板。三块主控之间 GPIO、电源和串口相互独立。

| 主控 | 扩展板 | 当前串口 | 对应固件 |
|---|---|---|---|
| BearPi A | E53-IA1 | COM3 | `purrwatch_n4_ia1.fwpkg` |
| BearPi B | E53-IS1 | COM4 | `purrwatch_n4_is1.fwpkg` |
| BearPi C | E53-SF1 | COM5 | `purrwatch_n4_sf1.fwpkg` |

串口通过逐块断开 USB 线并重新枚举确认：断开 BearPi B 时 COM4 消失，断开 BearPi C 时 COM5 消失，重连后恢复；COM3 对应 BearPi A。COM 号仅代表本次测试环境，重新插拔 USB 或更换电脑后可能变化。

单板外设隔离：

- IA1 固件只初始化 SHT30、BH1750（I2C1：SDA=GPIO16、SCL=GPIO15），不初始化 PIR、SF1 ADC 或 GPIO11/PWM3；
- IS1 固件只初始化 PIR GPIO10，不初始化 IA1 I2C/BH1750、SF1 ADC 或 GPIO11/PWM3；
- SF1 固件只初始化 MQ-2 ADC Channel 5 与蜂鸣器 GPIO11/PWM3（默认 OFF），不初始化 IA1 I2C/BH1750、PIR；
- `ALL` 配置仅保留 N4-D 原有全量行为，不作为单板主控默认烧录固件。

## 3. 板型配置与正式固件构建

编译配置通过 `app/purrwatch_node/BUILD.gn` 的 GN 参数 `n4_board` 选择，默认值为 `ALL`；`n4_board_config.h` 负责板型宏校验。

```bash
hb build -f --gn-args 'n4_board="IA1"'
hb build -f --gn-args 'n4_board="IS1"'
hb build -f --gn-args 'n4_board="SF1"'
hb build -f --gn-args 'n4_board="ALL"'
```

N4-F 在正式 SDK `/home/bearpi/project/bearpi-hm_nano_2` 中依次构建四种配置，均退出码 0、`build success`。固件归档位于 `firmware/bearpi-hm-nano2/build/n4f/`（本地归档产物，不提交 Git）：

| 配置 | 固件 | 大小（bytes） | SHA-256 |
|---|---|---:|---|
| IA1 | `purrwatch_n4_ia1.fwpkg` | 1,495,916 | `eafb38f7ab3dd72aef75f0b8c45abc876a0888d8bdddb7f54f376a772d9e9113` |
| IS1 | `purrwatch_n4_is1.fwpkg` | 1,491,756 | `2cd4a843e709d194dd96f13c95dce602c1b2c139ab31e1b1d39f66e260eeb0c9` |
| SF1 | `purrwatch_n4_sf1.fwpkg` | 1,495,404 | `4d53bc6e07bb632a1e90a2ad6dbd9df4d477310aff27f9a41480e4f8298de17c` |
| ALL | `purrwatch_n4_all.fwpkg` | 1,501,612 | `5a4ffffdf1f5736017742b62e67e707f8935389b25e302a39404115e716e4029` |

N4-D 历史统一固件 `purrwatch_n4_sensor_integration.fwpkg`（1,501,548 bytes，SHA-256 `6929608ad6b4b11def08f22f54ccd2d6067dc57807c33ed11f9aa274c01a93d7`）保留未覆盖。

## 4. 三块主控实测结果

### 4.1 BearPi A / E53-IA1（COM3）

- 连续采集时长：330 秒
- 有效样本：**330/330**
- 温度：**24.8～25.5℃**
- 湿度：**53.1～59.8%RH**
- 光照：**5.0～5699.2 lux**
- 温湿度/光照全部为 `valid=1, source=HARDWARE, status=0`，错误数 0
- 遮挡 BH1750 后光照从约 550 lux 降至 5.0～7.5 lux，移开遮挡恢复；普通手电筒照射上升至最高 5699.2 lux，移开后恢复
- `[PIR]`/`[SF1]` 日志均未出现；PIR/MQ-2/蜂鸣器字段均为 `valid=0, source=NONE, status=-1000`

### 4.2 BearPi B / E53-IS1（COM4）

- 有效样本：**51/51**
- 初始静止约 **30.6 秒** 保持 `IDLE`，无误触发
- 五轮人体活动测试全部完成 `IDLE → MOTION → IDLE` 触发及恢复：
  - 第 1 轮：`seq=590` MOTION → `seq=593` IDLE
  - 第 2 轮：`seq=594` MOTION → `seq=596` IDLE
  - 第 3 轮：`seq=600` MOTION → `seq=603` IDLE
  - 第 4 轮：`seq=607` MOTION → `seq=608` IDLE
  - 第 5 轮：`seq=609` MOTION → `seq=610` IDLE
- PIR 字段始终 `valid=1, source=HARDWARE, status=0`
- 温度、湿度、光照、MQ-2、蜂鸣器字段保持 `valid=0, source=NONE, status=-1000`
- `[ENV]`/`[SF1]` 日志均未出现
- PIR 仅表示人体/热源活动，不代表猫个体在场检测

### 4.3 BearPi C / E53-SF1（COM5）

- 连续采集时长：**605 秒**
- ADC 有效样本：**605/605**；`adc=OK` 605 次，ADC 错误 **0** 次
- ADC 读数：**72～76 mV**，平均 **73.66 mV**
- MQ-2 字段始终 `valid=1, source=HARDWARE, status=0`
- 蜂鸣器：初始化 `beep=OFF`，605/605 样本 `beep_off=1, valid=1, source=HARDWARE, status=0`，未出现 `beep=ON`
- 温度、湿度、光照、PIR 字段保持 `valid=0, source=NONE, status=-1000`
- `[ENV]`/`[PIR]` 日志均未出现
- 仅普通室内环境 ADC 电压采样，未制造烟雾、未加热 MQ-2、未换算 PPM

## 5. 统一数据帧与外设隔离

三块板均满足：

- `seq` 连续递增（IA1 305→634、IS1 559→609、SF1 494→1098）；
- `uptime_ms` 单调递增；
- `time_valid=0`；当前固件无 RTC/SNTP，`ts_ms` 由帧初始化保持为 0，主任务未设置墙钟时间；
- FOOD/WATER 字段均为 `valid=1, source=SIMULATED`，未标记为 `HARDWARE` 或真实称重数据；
- 未连接传感器字段均为 `valid=0, source=NONE, status=-1000`；
- IA1/IS1 未出现 SF1/蜂鸣器有效数据；SF1 未出现 IA1/PIR 有效数据；
- 对应板型以外的外设未被初始化，未发生 I2C/GPIO/ADC/PWM 资源冲突；
- 三块板测试期间均未观察到重启、卡死或串口中断。

蜂鸣器安全状态：SF1 初始化默认 OFF，`e53_sf1_beep_set(ON/OFF)` 与 `e53_sf1_beep_get_state()` 已实现；当前主任务未调用开启接口，N4-G-3 未测试声音，也未实现自动报警联动。

## 6. 未验证事项

以下项目未完成，不能视为已验证能力：

- MQ-2 烟雾、明火、可燃气体报警测试及 R0/PPM 标定；
- 蜂鸣器实际声音、音量及自动报警联动；
- PIR 猫个体在场检测（当前仅验证人体/热源活动）；
- 真实重量传感器（HX711）测量、去皮/标定与称重精度（当前 FOOD/WATER 为 `SIMULATED` 软件模拟）；
- VALUE_ADC 电气安全、GPIO12 与 ADC Channel 5 物理通断/映射、E53-SF1 分压/钳位电路专项验证；
- 小时级长时间老化稳定性测试；
- N1/N2/N3 历史回归尚未在 N4 阶段重新执行。
