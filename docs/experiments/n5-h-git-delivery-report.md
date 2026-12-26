# N5-H Git 核对、提交与推送交付报告

**最终状态：`N5_H_GIT_PUSHED`**

- 目标分支：`feat/guobiru-n4-sensor-integration`
- 远端：`origin` = `https://github.com/xingxiangshicheng11/purrwatch.git`
- 执行日期：2026-12-26（本地时区 +08:00）
- 未创建/合并 PR，未修改 `main`，未 force push，未 rebase/merge 已推送历史。

## 1. 执行前 Git 状态

### 1.1 分支、HEAD 与 upstream

```text
当前分支: feat/guobiru-n4-sensor-integration
HEAD:     02e04246dbd044718b98e70a8caaa2ac359294d4
HEAD 说明: test(backend): 覆盖 N5 MQTT 协议边界
upstream: origin/feat/guobiru-n4-sensor-integration
upstream SHA: 02e04246dbd044718b98e70a8caaa2ac359294d4
ahead/behind: 0 ahead / 0 behind
```

- 现场核实 HEAD 与 N5-H 报告记录一致（`02e04246...`）。
- `git fetch origin` 成功；仅远端 `main` 跟踪引用更新（`7fedd20..bb0806d`），未改动工作区、本地分支或历史；功能分支远端仍为 `02e04246...`，无远端新提交、无分叉。
- N4 基线 `8bd401c7b2b34532656697ca9b170205407f0238` 为 HEAD 祖先。
- 执行前 `git status --short`：

```text
 M firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
 M firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
?? docs/experiments/n5-g-git-delivery-report.md
?? docs/experiments/n5-h-buzzer-validation-report.md
?? firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c
?? firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h
?? firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h
?? firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c
?? firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c
```

- staged：空；unstaged：上述 2 个 `M` 文件；untracked：上述 7 个 `??` 文件。
- `git diff --check`：退出码 0。

### 1.2 最近 10 条提交历史（执行前）

```text
02e0424 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b docs: 补充 N5 多板型网络交付文档
c20b9d5 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c feat(firmware): 完成 N4 多板型传感器集成
6b7ab13 feat(backend): 接入烟感异常告警与回放自动标记 (#30)
69da78e Merge pull request #24 from xingxiangshicheng11/feat/guobiru-is1-sensors
070fb33 feat(backend): 接入烟感异常告警与回放自动标记
9ab3234 feat(backend): 第一版范围调整为只识别猫 (#28)
27a7ced feat(backend): 第一版范围调整为只识别猫
10fbe9b feat(backend): 增加多猫共享事件与消息幂等处理 (#27)
```

N5-B/C/D/EF 成果均已存在于 `origin/feat/guobiru-n4-sensor-integration`，N5-H 执行前无部分提交，本地无未推送提交。

## 2. N5-H 文件清单

通过逐文件 diff/内容核对确认属于 N5-H 的文件共 **8 个**：

| 文件 | 归属与改动 |
|---|---|
| `firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn` | N5-H 新增 `buzzer_test` GN 开关、仅 SF1 断言、测试源文件与 SDK UART 头文件路径（+23 行） |
| `firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c` | N5-H 新增 `BUZZER_TEST_ENABLE` 引用和启动挂接（+12 行） |
| `firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c` | 新增 N5-H 串口命令/保护任务适配器（365 行） |
| `firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h` | 新增测试适配器头文件（13 行） |
| `firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h` | 新增蜂鸣器安全策略接口头文件（104 行） |
| `firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c` | 新增蜂鸣器安全策略实现（282 行） |
| `firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c` | 新增主机安全策略测试（382 行） |
| `docs/experiments/n5-h-buzzer-validation-report.md` | N5-H 实板验收报告（211 行） |

核对确认：未修改 `e53_sf1.c/.h`、MQ-2 ADC 驱动、N5 网络/MQTT 逻辑、后端生产代码或 SDK；`BUILD.gn`/`n1_env_main.c` 的改动全部为 N5-H `buzzer_test` 测试路径（带编译开关保护，正式默认构建不启用）。

## 3. 已推送 N5 文件排除情况

- 未提交 `firmware/bearpi-hm-nano2/build/`、测试固件 `purrwatch_n5h_sf1_buzzer_test.fwpkg`、正式固件归档、构建日志、串口日志、数据库或任何临时产物（均位于忽略目录或临时目录）。
- 未提交 `purrwatch_config.h`、真实 Wi-Fi 凭据或 Token；N5-H 新增/修改文件新增行凭据扫描无命中。
- 未提交 `docs/experiments/n5-g-git-delivery-report.md`：该文件是上一阶段 N5-G 的本地交付报告，不属于 N5-H 范围，保留未跟踪状态。
- N5-B/C/D/EF 已推送文件（`c20b9d5`、`1b8812b`、`02e0424` 对应的内容）不再重复提交；提交差异仅为上述 8 个 N5-H 文件。
- 未发现其他成员未完成工作、未知文件、冲突或分支分叉。

## 4. 提交 SHA 与中文提交说明

按任务书拆分为两个提交：

| 组 | 提交 SHA | 中文提交说明 | 文件数 |
|---|---|---|---:|
| G3-1 | `612d3c6f2d323b7413ca48232c721aae1b370361` | `test(firmware): 添加 SF1 蜂鸣器安全测试` | 7 |
| G3-2 | `1f47584b648178ff573ff70cee8785806f9d8e99` | `docs: 记录 SF1 蜂鸣器实板测试结果` | 1 |

### G3-1 文件清单

```text
M firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
M firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h
A firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h
A firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c
A firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c
```

- `git add` 使用逐文件明确路径，未使用 `git add .` / `git add -A`。
- `git diff --cached --check`：0；暂存区仅上述 7 个文件，无构建产物/凭据。
- pre-commit 与 commit-msg 钩子（中文 Conventional Commit 主题）全部通过。

### G3-2 文件清单

```text
A docs/experiments/n5-h-buzzer-validation-report.md
```

- `git diff --cached --check`：0；暂存区仅报告 1 个文件。
- 报告必须保留的结论核对全部存在：单次约 500ms 通过、自动关闭通过、默认 OFF 通过、第二次启动失败、SDK PWM group 资源释放问题未修复、主动提前关闭未完成实板验证、正式 N5 SF1 恢复成功、MQTT/后端回归通过、不代表烟雾检测准确性或完整烟雾报警功能通过；最终状态 `N5_H_READY_WITH_LIMITATIONS`。
- pre-commit 与 commit-msg 钩子全部通过。

### 提交过程说明

首次 G3-1 本地提交时发现提交被意外生成为带第二个旧父提交（`5f935f8`，上一阶段改写前的 N5 提交）的本地合并提交 `ebdbf51`；该提交未推送。已确认后通过显式 `git update-ref` 将本地分支回退到 `02e0424`，保留暂存内容并重新提交为单一父提交 `612d3c6f...`；未推送错误合并提交，未改写任何已推送的 N5 历史。

## 5. 提交后测试结果

- G3-1 对应主机测试（提交前重新编译运行，均通过）：
  - N5-H 蜂鸣器安全策略测试：**135 checks，0 failures**
  - N4 原有测试：226 checks，0 failures
  - N5-B Payload/Ring 测试：7890 checks，0 failures
  - N5-C Policy 测试：22 checks，0 failures
  - N5-D 板型隔离测试：IA1 85 / IS1 88 / SF1 88 checks，0 failures
- G3-2 文档检查：必需结论项 10/10 存在；无 `n5-g` 报告误入暂存区；无构建产物/真实凭据进入提交范围。
- 提交后工作区：仅保留上一阶段未跟踪的 `docs/experiments/n5-g-git-delivery-report.md`；`git diff --check` 返回 0。

## 6. Push 结果

执行命令：

```bash
git push origin feat/guobiru-n4-sensor-integration
```

结果：**成功（退出码 0）**，普通 fast-forward，无 force：

```text
To https://github.com/xingxiangshicheng11/purrwatch.git
   02e0424..1f47584  feat/guobiru-n4-sensor-integration -> feat/guobiru-n4-sensor-integration
```

## 7. 远端分支最终 SHA

```text
git ls-remote origin refs/heads/feat/guobiru-n4-sensor-integration
1f47584b648178ff573ff70cee8785806f9d8e99  refs/heads/feat/guobiru-n4-sensor-integration
```

本地 `HEAD`、`origin/feat/guobiru-n4-sensor-integration` 与远端分支 SHA 均为 **`1f47584b648178ff573ff70cee8785806f9d8e99`**；ahead/behind 为 `0 / 0`。

## 8. 最终工作区状态

- 提交后、生成此交付报告前：工作区仅保留未跟踪 `docs/experiments/n5-g-git-delivery-report.md`；无 staged/unstaged 修改；`git diff --check` 为 0。
- 生成此交付报告后，工作区为：

```text
## feat/guobiru-n4-sensor-integration...origin/feat/guobiru-n4-sensor-integration
?? docs/experiments/n5-g-git-delivery-report.md
?? docs/experiments/n5-h-git-delivery-report.md
```

- 两个未跟踪文件均为历史阶段/本阶段交付报告；按“只提交已确认属于 N5-H 的 8 个文件”的边界，未将 `n5-g` 报告或本 Git 交付报告纳入提交。
- N4 基线 `8bd401c` 及 N5-B/C/D/EF 提交 `c20b9d5`、`1b8812b`、`02e0424` 均保留在历史中。

## 9. 未处理事项

1. `docs/experiments/n5-g-git-delivery-report.md` 与 `docs/experiments/n5-h-git-delivery-report.md` 仍未提交；如需入库需另行授权追加提交并推送。
2. 未修复 SDK PWM group 资源释放限制，未修改蜂鸣器驱动/ADC 驱动/N5 网络/后端生产代码；后续若需支持重复蜂鸣和发声期间主动关闭，应单独立项修改并重新实板验证。
3. 未创建或合并 PR；等待用户决定下一步（进入 N6 或处理 PR）。
4. 未重新烧录或操作实板；当前设备保持已恢复的正式 N5 SF1 固件运行状态。
