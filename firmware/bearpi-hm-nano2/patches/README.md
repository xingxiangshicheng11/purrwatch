# SDK ADC Patch

本目录保存 purrwatch 固件构建所需的局部 SDK 补丁，不包含完整 SDK。

## 基线信息

| 项目 | 内容 |
|---|---|
| SDK 仓库 | `https://gitee.com/bearpi/bearpi-hm_nano_2.git` |
| SDK 分支 | `master` |
| 原始 commit | `d8da441c85f2a5c38c5438bc63baa3116f1399bb` |
| 涉及文件 | `device/board/bearpi/bearpi_hm_nano_2/iot_hardware_hals/src/hal_iot_adc.c`、`device/soc/hisilicon/ws63v100/sdk/drivers/drivers/hal/adc/v154/hal_adc_v154.c`、`device/soc/hisilicon/ws63v100/sdk/drivers/drivers/hal/adc/v154/hal_adc_v154_regs_op.c`、`device/soc/hisilicon/ws63v100/sdk/drivers/drivers/hal/adc/v154/hal_adc_v154_regs_op.h` |

## 补丁列表与顺序

正式 SDK 应从原始基线 commit 依次应用以下三个补丁：

| 顺序 | 补丁文件 | SHA-256 | 作用 |
|---:|---|---|---|
| 1 | `sdk-adc-v154-n3o-compatible-fix.patch` | `fc12e59adb543c6e3d385414c0b004796ea6e4b48bc992b681882dd770528e0c` | N3-O 兼容修复（基线 → N3-O 状态）：包含 N3-H 的校准/错误传播修复，并对齐当前 SDK 的 ADC FIFO 与回调语义 |
| 2 | `sdk-adc-v154-n3s-power-cycle-fix.patch` | `f8fabd118ae1c3800f010e9c6649907a4b7f4d0759c61b1718677f71450c112f` | N3-S1 电源周期修复（N3-O → N3-O+S1）：ADC 电源所有权判断、失败/结束清理和清理状态错误传播 |
| 3 | `sdk-adc-v154-n3t-fifo-count-fix.patch` | `57dee4494a39ae5678a41c2b668bcfd9be25e89f4cb9df3765fee960ffc7e4b7` | N3-T FIFO 计数修复（N3-O+S1 → 最终正式状态）：空 FIFO 中断不再覆盖有效计数；解析前在中断保护下快照 FIFO 计数与数据 |

> **N3-S1 补丁 SHA-256 说明**：上表 N3-S1 的 SHA-256 为原始补丁文件（3,133 bytes，混合 CRLF/LF）的哈希 `f8fabd118ae1c3800f010e9c6649907a4b7f4d0759c61b1718677f71450c112f`。由于仓库 `.gitattributes` 使用 `* text=auto eol=lf`，Git 提交时会将行尾统一规范化为 LF，提交后的文件为 3,116 bytes，SHA-256 为 `5f1af6052b2f81d49a86af7f559a8226c47ea5ae1edb3b061a8852ec59ea748a`。两者差异仅来自行尾规范化，补丁逻辑内容没有变化，N3-S1 补丁内容未作修改。

历史补丁：

| 补丁文件 | SHA-256 | 说明 |
|---|---|---|
| `sdk-adc-v154-calibration-fix.patch` | `d1c9f601f38542dbac28b468e3fcf47ed9fb9277431bb67e0604ab143be5bff7` | 仅用于追溯 N3-H 的早期校准/错误传播修复。它从原始基线出发，已被 `sdk-adc-v154-n3o-compatible-fix.patch` 包含，**不能**与 N3-O 补丁叠加应用 |

## 修复内容

### N3-O：校准、回调与 FIFO 兼容修复

- 修复 `hal_adc_v154.c` 校准换算在 `data_s == 0` 分支使用 `uint32_t` 相减导致的无符号下溢：
  - 使用 `int64_t` 有符号中间变量计算校准电压；
  - 按 SDK 实际 `data_b` 有符号偏移格式处理校准参数；
  - 校验校准参数与结果范围（0–3600 mV），非法结果不输出；
  - 校准参数读取失败时直接返回错误，不再使用不可靠默认值继续计算。
- 对齐当前 SDK 的 FIFO/回调语义：
  - `FIFO_DATA_LENS` 从 `128` 调整为 `2`，仅解析中断实际写入的有效字；
  - 回调对 `length == 0`、`length > 2` 或空 buffer 返回失败；对全部有效样本使用 `uint64_t` 求和再平均，避免把首元素当作无效值跳过；
  - `equ_model_sel` 使用八样本平均模式，`rxintsize` 水线设置为 `0x6`；
  - 使用 `g_fifo_data_cnt` 记录最近一次有效 FIFO 字数量，并在扫描配置时清零。
- 修复 `hal_iot_adc.c` 错误传播：
  - 检查 `data` 非空与合法通道范围（`channel >= ADC_CHANNEL_MAX_NUM`）；
  - 检查 ADC 初始化、自动扫描开启和关闭 API 返回值；
  - 校验回调状态、校准和扫描错误，失败时正确返回 `IOT_FAILURE`；
  - `IoTAdcRead()` 增加 20 次 `osDelay(1)` 等待超时，并在失败路径复位状态。

### N3-S1：ADC 电源周期修复

- 在 `IoTAdcRead()` 中记录本调用是否拥有 ADC 上电所有权（调用前 `!uapi_adc_is_using()`）；
- 调用 `uapi_adc_power_en(..., true)` 后校验 `uapi_adc_is_using()`，上电失败时不关闭本不属于自己的 ADC；
- 无论读取成功还是中途失败，退出前仅在本调用拥有电源时关闭 ADC，并验证关闭后 `uapi_adc_is_using()` 为假；
- 读取失败或清理失败均返回 `IOT_FAILURE`，避免 ADC 状态残留影响下一次采样。

### N3-T：FIFO 计数与并发快照修复

- 临时 `[ADCDBG]` 诊断确认中断持续触发、FIFO 中存在 Channel 5 有效样本；但空 FIFO 的重复中断会执行 `g_fifo_data_cnt = index`（此时 `index == 0`），把最近一次有效样本计数清零，造成间歇性 `fifo_count == 0` 和 `ADC_READ`；
- `hal_adc_irq_handler()` 仅在 `index > 0` 时更新 `g_fifo_data_cnt`；
- `hal_adc_fifo_data_print()` 在 `adc_irq_lock()/adc_irq_unlock()` 保护下快照 `g_fifo_data_cnt` 和 FIFO 字，再解析快照数据，避免 ISR 与任务侧并发覆盖；
- `hal_adc_v154_auto_scan_ch_config()` 中 `g_fifo_data_cnt` 的清零放入中断保护；
- 不改变校准公式、`FIFO_DATA_LENS=2`、`rxintsize=0x6`、八样本平均模式及 20 次等待超时逻辑，也不引入调试日志。

## 应用补丁

> 说明：SDK 原始文件 `hal_iot_adc.c` 使用 CRLF 行尾，而 purrwatch 仓库补丁文件按 `.gitattributes` 规范使用 LF，因此应用时需要加 `--ignore-whitespace` 以忽略 CRLF/LF 差异；不要使用 `--reject` 或强制覆盖。仓库 `.pre-commit-config.yaml` 已将 `firmware/bearpi-hm-nano2/patches/` 排除在 `trailing-whitespace` 钩子之外，以保留统一 diff 上下文行的前导空格。

在干净的原始基线 SDK 根目录按顺序执行（先 dry-run 检查，应用失败时不要强制覆盖）：

```bash
cd /home/bearpi/project/bearpi-hm_nano_2

git apply --ignore-whitespace --check /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3o-compatible-fix.patch
git apply --ignore-whitespace /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3o-compatible-fix.patch

git apply --ignore-whitespace --check /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3s-power-cycle-fix.patch
git apply --ignore-whitespace /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3s-power-cycle-fix.patch

git apply --ignore-whitespace --check /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3t-fifo-count-fix.patch
git apply --ignore-whitespace /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3t-fifo-count-fix.patch
```

若 SDK 已经应用 `sdk-adc-v154-calibration-fix.patch`，不要直接继续应用 `sdk-adc-v154-n3o-compatible-fix.patch`；N3-O 补丁是基线到 N3-O 状态的完整补丁，应先恢复到原始基线再按上述顺序应用。

## 撤销补丁

按相反顺序执行（先 dry-run 检查）：

```bash
cd /home/bearpi/project/bearpi-hm_nano_2

git apply --ignore-whitespace --check -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3t-fifo-count-fix.patch
git apply --ignore-whitespace -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3t-fifo-count-fix.patch

git apply --ignore-whitespace --check -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3s-power-cycle-fix.patch
git apply --ignore-whitespace -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3s-power-cycle-fix.patch

git apply --ignore-whitespace --check -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3o-compatible-fix.patch
git apply --ignore-whitespace -R /path/to/purrwatch/firmware/bearpi-hm-nano2/patches/sdk-adc-v154-n3o-compatible-fix.patch
```

不要使用 `git checkout`、`git reset`、`git apply --reject` 或强制覆盖来处理补丁冲突；若 `git apply --check` 失败，应报告 SDK 版本/已有修改差异后再处理。

## 验证

- 三个正式补丁依次应用后，正式 SDK 四个 ADC 文件 SHA-256 为：

```text
20c414b675d3cc5f75dd3314e81fe158cf12a2569e5ea3e8e555befbd4115c3a  hal_adc_v154.c
76a0d28ec241a42c37048aca175bddb0bdec7c6384c5d35c7a7c7e3649b7186d  hal_iot_adc.c
626ce3d7029703a9fcb69ee4b13566c9241bec85817144bc18d4cc5c32cb23ec  hal_adc_v154_regs_op.c
169701fc0dfa63b7f5aaabfefc9f21bcbfd0a019410be1f0f57dc45004eb1a8d  hal_adc_v154_regs_op.h
```

- 最终正式 SDK 通过 `hb build -f` 构建（退出码 0），生成的正式固件 `purrwatch_n3_sf1_env.fwpkg` 大小 `1,498,028 bytes`，SHA-256 `d33139d0ec63949203536b68ad9f5e81f13a77c6d8497b6aec548878bc4ad4a8`。
- N3-T 补丁已在 N3-O+S1 基线副本上通过 `git apply --whitespace=error --check`、应用后逐字节比对和反向恢复检查；最终 SDK 文件与补齐后的隔离修复文件逐字节一致。
- 正式固件实板启动后 `seq=1~10` 共 10 次 ADC 读取全部成功（`adc=OK`，`ADC_READ=0`，`ADC_RANGE=0`），读数 86–87 mV，`beep=OFF`；本次验证仅覆盖普通室内空气采样，不包含烟雾、PPM 标定或蜂鸣器响声测试。
