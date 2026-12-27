# N5-G Git 分组提交与推送交付报告

**最终状态：`N5_G_PUSHED`**

- 目标分支：`feat/guobiru-n4-sensor-integration`
- 远端：`origin` = `https://github.com/xingxiangshicheng11/purrwatch.git`
- 执行时间：2026-12-25（本地时区 +08:00）
- 最初三组提交为普通 fast-forward 推送；随后按用户明确要求将提交说明改为中文，本地仅改写最近三个提交说明（文件树/父链不变），并通过 `--force-with-lease` 成功推送。未创建/合并 PR，未操作 `main`。

## 1. 执行前 Git 状态

### 1.1 分支、HEAD、upstream 与远端关系

```text
当前分支: feat/guobiru-n4-sensor-integration
HEAD:     8bd401c7b2b34532656697ca9b170205407f0238
upstream: origin/feat/guobiru-n4-sensor-integration
远端:     https://github.com/xingxiangshicheng11/purrwatch.git
本地远程跟踪引用: 8bd401c7b2b34532656697ca9b170205407f0238
执行前与 origin/feat/guobiru-n4-sensor-integration 差异: 0 ahead / 0 behind
```

- 初始网络探测 `git ls-remote origin` 曾出现连接超时/重置（`Failed to connect to github.com port 443`），当时本地 upstream tracking ref 与 HEAD 一致且无远端分叉证据；三组提交完成后的推送为 fast-forward 成功，`git ls-remote` 复核远端 SHA 与本地一致。
- 执行前无进行中的 merge/rebase/cherry-pick；未发现其他成员未处理的工作。

### 1.2 `git status --short`

```text
 M docs/contracts/mqtt_topics.md
 M firmware/bearpi-hm-nano2/README.md
 M firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
 M firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
 M firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h
 M firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h
 M firmware/bearpi-hm-nano2/app/purrwatch_node/pw_net.c
?? backend/tests/test_n5_backend_protocol.py
?? docs/experiments/n5-backend-protocol-audit.md
?? docs/experiments/n5-ef-final-report.md
?? docs/experiments/n5-evidence-index.md
?? docs/experiments/n5-network-delivery.md
?? firmware/bearpi-hm-nano2/include/n5_identity.h
?? firmware/bearpi-hm-nano2/include/n5_net.h
?? firmware/bearpi-hm-nano2/include/n5_payload.h
?? firmware/bearpi-hm-nano2/include/n5_policy.h
?? firmware/bearpi-hm-nano2/include/n5_ring.h
?? firmware/bearpi-hm-nano2/src/n5_identity.c
?? firmware/bearpi-hm-nano2/src/n5_net.c
?? firmware/bearpi-hm-nano2/src/n5_payload.c
?? firmware/bearpi-hm-nano2/src/n5_policy.c
?? firmware/bearpi-hm-nano2/src/n5_ring.c
?? firmware/bearpi-hm-nano2/tests/test_n5_board_identity.c
?? firmware/bearpi-hm-nano2/tests/test_n5_modules.c
?? firmware/bearpi-hm-nano2/tests/test_n5_policy.c
```

- staged：空。
- unstaged：上述 7 个 `M` 文件。
- untracked：上述 18 个 `??` 文件（含 N5-EF 报告与后端测试）。
- `git diff --check`：退出码 0。
- N4 基线提交 `8bd401c7b2b34532656697ca9b170205407f0238` 存在，且为 HEAD 的祖先（`git merge-base --is-ancestor` 返回 0）。
- 所有待提交文件均属于 N5-B 至 N5-EF 已验收范围；未发现未知文件、凭据、`purrwatch_config.h`、数据库或构建产物。

## 2. 三组提交文件清单

### G1：固件网络功能（17 个文件，提交 `c20b9d5`）

```text
M firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
M firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
M firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h
M firmware/bearpi-hm-nano2/app/purrwatch_node/pw_net.c
A firmware/bearpi-hm-nano2/include/n5_identity.h
A firmware/bearpi-hm-nano2/include/n5_net.h
A firmware/bearpi-hm-nano2/include/n5_payload.h
A firmware/bearpi-hm-nano2/include/n5_policy.h
A firmware/bearpi-hm-nano2/include/n5_ring.h
A firmware/bearpi-hm-nano2/src/n5_identity.c
A firmware/bearpi-hm-nano2/src/n5_net.c
A firmware/bearpi-hm-nano2/src/n5_payload.c
A firmware/bearpi-hm-nano2/src/n5_policy.c
A firmware/bearpi-hm-nano2/src/n5_ring.c
A firmware/bearpi-hm-nano2/tests/test_n5_board_identity.c
A firmware/bearpi-hm-nano2/tests/test_n5_modules.c
A firmware/bearpi-hm-nano2/tests/test_n5_policy.c
```

- 暂存统计：17 files changed, 2618 insertions(+), 40 deletions(-)。
- 未包含 `build/`、`.fwpkg`、日志、`purrwatch_config.h`、真实 Wi-Fi 凭据/Token 或 SDK 工作区文件；`git check-ignore` 确认 build 与本地配置保持忽略。
- `git diff --cached --check`：0。
- 使用逐文件明确路径 `git add`，未使用 `git add .` 或 `git add -A`。

### G2：协议与交付文档（7 个文件，提交 `1b8812b`）

```text
M docs/contracts/mqtt_topics.md
A docs/experiments/n5-backend-protocol-audit.md
A docs/experiments/n5-ef-final-report.md
A docs/experiments/n5-evidence-index.md
A docs/experiments/n5-network-delivery.md
M firmware/bearpi-hm-nano2/README.md
M firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h
```

- 暂存统计：7 files changed, 628 insertions(+), 16 deletions(-)。
- 文档保留时间戳缓存限制、LWT 未独立实测、MQ-2 未标定/无 PPM、SIMULATED 权重隔离、后端设计限制等说明；示例配置仅含 `YOUR_*` 占位符；新增行凭据模式扫描 0 命中；无临时日志/数据库/真实配置复制。
- `git diff --cached --check`：0。

### G3：后端协议测试（1 个文件，提交 `02e0424`）

```text
A backend/tests/test_n5_backend_protocol.py
```

- 暂存统计：1 file changed, 339 insertions(+)。提交前执行 `ruff format` 统一格式（仅格式调整，测试仍为同一组 7 个测试函数）。
- 仅新增测试，不包含后端生产代码/阈值改动。
- `git diff --cached --check`：0。

## 3. 三组提交 SHA 与提交说明

执行顺序（旧→新）与最终历史：

```text
c20b9d56d6b13dbd48d45da0b563195ded1df9e1  feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
1b8812bee6b79425e69438766e5a2360eeeab432  docs: 补充 N5 多板型网络交付文档
02e04246dbd044718b98e70a8caaa2ac359294d4  test(backend): 覆盖 N5 MQTT 协议边界
```

| 组 | 提交 SHA | 提交说明 |
|---|---|---|
| G1 | `c20b9d56d6b13dbd48d45da0b563195ded1df9e1` | `feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持` |
| G2 | `1b8812bee6b79425e69438766e5a2360eeeab432` | `docs: 补充 N5 多板型网络交付文档` |
| G3 | `02e04246dbd044718b98e70a8caaa2ac359294d4` | `test(backend): 覆盖 N5 MQTT 协议边界` |

- 初次 G1 `git commit` 因 `.git/hooks/pre-commit` 编码路径找不到 `pre-commit` 而未创建提交（HEAD 仍为 `8bd401c`，暂存内容未丢失）；将 `.venv/Scripts` 加入 PATH 后重新执行，pre-commit 与 commit-msg 钩子全部通过并正常生成 `c20b9d5`。未使用 `--no-verify` 绕过钩子。
- 三组提交均经过逐组 staged 检查、敏感文件检查和对应测试后提交。

## 4. 各组测试结果

### G1 固件主机测试（重新编译运行，`-std=c99 -O2 -Wall -Wextra -Werror`）

| 测试 | 结果 |
|---|---|
| `test_n4_modules.c` | 226 checks, 0 failures, `N4_B_TESTS_PASSED` |
| `test_n5_modules.c`（Payload + Ring） | 7890 checks, 0 failures, `N5_B_TESTS_PASSED` |
| `test_n5_policy.c` | 22 checks, 0 failures, `N5_C_POLICY_TESTS_PASSED` |
| `test_n5_board_identity.c` IA1 | 85 checks, 0 failures, `N5_D_BOARD_TESTS_PASSED` |
| `test_n5_board_identity.c` IS1 | 88 checks, 0 failures, `N5_D_BOARD_TESTS_PASSED` |
| `test_n5_board_identity.c` SF1 | 88 checks, 0 failures, `N5_D_BOARD_TESTS_PASSED` |

### G2 文档一致性检查

- 文档 SHA/文件大小/相对链接/限制说明/占位符检查：20 checks, 0 failed。
- 新增行凭据模式扫描：0 命中；无 `purrwatch_config.h` 或构建产物。
- pre-commit 钩子（trailing-whitespace、end-of-file、large files、branch guard 等）通过。

### G3 后端测试（隔离临时 SQLite 库）

执行环境：

```text
PURRWATCH_DB_PATH=<临时目录>/n5g_g3_backend/test.db
PURRWATCH_STORAGE_DIR=<临时目录>/n5g_g3_backend/storage
PURRWATCH_MQTT_ENABLED=false
```

结果：**89 passed, 1 warning, 0 failed, 0 skipped**（82 原有 + 7 新增 N5 协议测试；唯一 warning 为第三方 `StarletteDeprecationWarning`）。

- 隔离性证据：临时库 `n5g_g3_backend/test.db`（204,800 bytes，16 张表，25 条 `sensor_readings`）由测试进程生成；测试进程未以真实业务库为 `PURRWATCH_DB_PATH`。
- 真实运行库 `data/purrwatch.db` 在测试期间仍有数据变化，是本地运行中的 `purrwatch-backend` 容器持续接收在线节点遥测所致（测试前后 `max(ts_ms)` 持续增长，表行数 12,000+），**不是测试进程连接或写入**；测试命令显式定向临时库。
- `ruff check`、`ruff format --check`（格式已统一）与 pre-commit 钩子全部通过。

## 5. 最终 push 结果

第一次（改写提交说明前）执行：

```bash
git push origin feat/guobiru-n4-sensor-integration
```

结果：**成功（退出码 0）**，fast-forward：

```text
To https://github.com/xingxiangshicheng11/purrwatch.git
   8bd401c..5f935f8  feat/guobiru-n4-sensor-integration -> feat/guobiru-n4-sensor-integration
```

随后按用户要求将三个提交说明改为中文（本地提交哈希变为 `c20b9d5…` / `1b8812b…` / `02e0424…`）。首次强制推送因 GitHub 443 连接失败未成功；网络恢复后重新执行：

```bash
git push --force-with-lease=refs/heads/feat/guobiru-n4-sensor-integration:5f935f838f72bfffdfccbde997b2a3518a26cac4 origin feat/guobiru-n4-sensor-integration
```

结果：**成功（退出码 0）**，强制更新：

```text
To https://github.com/xingxiangshicheng11/purrwatch.git
 + 5f935f8...02e0424 feat/guobiru-n4-sensor-integration -> feat/guobiru-n4-sensor-integration (forced update)
```

- 使用带旧远端 SHA 租约的 `--force-with-lease`，仅重写指定功能分支最近三个提交说明；未修改 `main`，未创建/合并 PR，未 rebase/pull/merge。
- 推送后本地与远端 tracking: `0 ahead / 0 behind`。

## 6. 远端分支 SHA

```text
git ls-remote origin refs/heads/feat/guobiru-n4-sensor-integration
02e04246dbd044718b98e70a8caaa2ac359294d4  refs/heads/feat/guobiru-n4-sensor-integration
```

本地 `origin/feat/guobiru-n4-sensor-integration` 与远端分支 SHA 均为 `02e04246dbd044718b98e70a8caaa2ac359294d4`（中文提交说明）。

## 7. 最终工作区状态

- 推送完成后 `git status --short --branch`：

```text
## feat/guobiru-n4-sensor-integration...origin/feat/guobiru-n4-sensor-integration
?? docs/experiments/n5-g-git-delivery-report.md
```

- 跟踪文件均与本地 HEAD 及远端一致；工作区仅新增任务要求的本报告（未做第 4 次提交）。未暂存其他文件。
- 本地与远端 tracking 为 `0 ahead / 0 behind`。

## 8. N4 基线保留情况

- 基线提交仍存在：`8bd401c7b2b34532656697ca9b170205407f0238 feat(firmware): 完成 N4 多板型传感器集成`。
- 为当前本地 HEAD `02e0424…` 的祖先（`git merge-base --is-ancestor` 返回 0）；当前本地与远端历史均为基线之上 3 个中文提交说明的提交（文件树未变），未修改 N4 基线提交，未操作 `main`。
- N4 核心采集实现文件未被修改；G1 仅包含 N5 可选联网接入、板型 Node ID 与 Wi-Fi/DHCP 重连修复，默认 `n5_net=false` 保持 N4 离线行为。

## 9. 未提交或未处理事项

1. `docs/experiments/n5-g-git-delivery-report.md`（本报告）为任务要求的新建本地文件，尚未提交；如需入库需用户另行授权追加提交并推送。
2. 未创建或合并 PR；按任务边界等待用户决定是否进入 PR 阶段。
3. N5-EF 已记录限制未在本阶段处理：LWT 未独立实测、断线缓存帧时间戳为发布时刻、后端设计限制、已烧录固件归档与 EF 重建 SHA 差异等（详见 `n5-ef-final-report.md`）。
4. 未重新烧录/操作实板，未修改 SDK 工作区，未修改后端生产逻辑/告警阈值，未操作 `main`。
5. 无其他未提交验证文件或测试数据进入仓库。
