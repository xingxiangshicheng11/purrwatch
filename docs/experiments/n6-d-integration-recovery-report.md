# PurrWatch N6-D 实板联调与异常恢复报告

## 最终状态

**`N6_D_READY_WITH_LIMITATIONS`**

核心结论：三块 BearPi（`env-01`、`pir-01`、`smoke-01`）已通过现场 COM 重识别接入，统一连接手机 2.4 GHz 热点并同时在线运行超过 10 分钟；每节点实际约 1 Hz 上报，后端持续入库，前端实时显示在线状态与最新真实数据，无跨节点字段串台、无重复时间戳、无虚假烟雾/重量告警。已逐节点完成单节点网络隔离与恢复测试，其他节点不受影响；Mosquitto 重启、后端重启、后端短暂不可用（HTTP 500）及前端服务短暂不可用（真实 fetch 网络异常）均验证可自动恢复，且未出现 Mock 回退。

保留的限制/未覆盖项：未执行整机 Wi-Fi/热点总断开测试（前后端同机 localhost 不受本机 Wi-Fi 断开影响，改用停止后端与停止 Vite 验证前端错误路径）；单节点隔离采用受控 ARP 邻居隔离 + TCP 连接清除，而非物理拔线；PIR 真实 `true` 样本在 MQTT/DB 中已观察到，但浏览器实时抓取期间主要为稳定 `false`；健康 PIR/SF1 硬件不会主动产生 `null` 字段，`null` 渲染由 N6-C 单元测试覆盖；前端验证使用 Vite 开发服务，未构建/部署 frontend Docker 镜像。详细见第 12 节。

本阶段未修改任何源码；未修改协议、采样频率、烟雾阈值、蜂鸣器逻辑、数据库结构；未执行 Git 写操作。

---

## 1. 最终状态与交付物

- 最终状态：`N6_D_READY_WITH_LIMITATIONS`
- 交付报告：`docs/experiments/n6-d-integration-recovery-report.md`
- 测试证据截图（不含密码/Token/网络凭据）：
  - `docs/experiments/assets/n6-d-dashboard-online.png`
  - `docs/experiments/assets/n6-d-env-offline.png`
  - `docs/experiments/assets/n6-d-smoke-offline.png`
  - `docs/experiments/assets/n6-d-backend-error.png`
  - `docs/experiments/assets/n6-d-history-smoke-online.png`
- 未新增或修改业务源码文件；临时测试脚本、提权助手与日志位于系统临时目录，不在仓库内。

---

## 2. Git 基线和工作区状态

### 2.1 执行前基线

- 分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`（`docs: 记录 SF1 蜂鸣器实板测试结果`）
- upstream：`origin/feat/guobiru-n4-sensor-integration`，ahead/behind `0/0`
- staged：无
- unstaged：N6-B 后端修改 + N6-C 前端修改（见第 13 节），均保留
- untracked：N6-B/N6-C 新增测试/源码/截图及五份既有报告全部保留
- `git diff --check`：`RC=0`

### 2.2 执行后状态

- 仍未执行 `git add`、`commit`、`push`、`merge`、PR、reset、rebase、stash、clean。
- N6-D 仅新增本报告及 5 张截图；既有未提交成果和所有历史报告均未删除或覆盖。
- 最终 `git diff --check`：`RC=0`。

---

## 3. Docker 与 Mosquitto 环境信息

- Docker Desktop / Docker Engine：`29.4.3`
- Compose 文件：`deploy/docker-compose.yml`（未修改核心配置）
- 容器状态（测试结束）：
  - `purrwatch-backend`：运行中，镜像 `deploy-backend`，镜像 ID `sha256:f5f1b8dd...`，包含 N6-B 源码修复
  - `purrwatch-mosquitto`：运行中，镜像 `eclipse-mosquitto:2`
- 后端 `/health`：HTTP 200，`{"status":"ok","service":"PurrWatch","version":"0.1.0"}`
- Mosquitto 配置：`listener 1883`、`allow_anonymous true`、`persistence false`、无 TLS（沿用现状，未修改）
- 测试期间 MQTT Broker 客户端数：4（后端 + 三节点）
- 后端日志（08:08–16:14 本地测试时间段）：无 error/traceback/exception
- 数据库：继续使用现有 `data/purrwatch.db`；未清空、未重建、未修改结构、未删除节点/用户；测试期间遥测持续写入，节点/读数保留。

---

## 4. 三块主控及扩展板识别情况

### 4.1 现场串口识别（重新检查，未沿用历史 COM）

通过 Windows 串口注册表、PnP 设备与 pyserial 现场枚举确认：

- `COM3`：USB-SERIAL CH340
- `COM4`：USB-SERIAL CH340
- `COM5`：USB-SERIAL CH340

115200 bps 只读抓取串口日志确认板型与节点身份：

| 主控 | 扩展板 | COM | Node ID | 现场日志证据 |
|---|---|---|---|---|
| BearPi A | E53-IA1 | **COM3** | `env-01` | `[ENV] temp=19.3C humidity=39.6% light=41.7lux sht30=OK bh1750=OK`；`[N5] tx ... "node_id":"env-01"... food_g:null, water_g:null` |
| BearPi B | E53-IS1 | **COM4** | `pir-01` | `[PIR] seq=... state=IDLE gpio=10`；`[N5] tx ... "node_id":"pir-01","pir_motion":false ...` |
| BearPi C | E53-SF1 | **COM5** | `smoke-01` | `[SF1] seq=... adc_mv=59/60 adc=OK beep=OFF`；`[N5] tx ... "node_id":"smoke-01","smoke_mv":59 ...` |

- 三节点 Topic 与 Client ID 均在 MQTT 日志/串口日志中确认：
  - `pet/sensor/env-01/telemetry`、`pet/sensor/env-01/status`
  - `pet/sensor/pir-01/telemetry`、`pet/sensor/pir-01/status`
  - `pet/sensor/smoke-01/telemetry`、`pet/sensor/smoke-01/status`
- SF1 串口日志全程 `beep=OFF`，未进行任何烟雾/加热/蜂鸣器操作。

### 4.2 网络现场确认

- 电脑 WLAN：2.4 GHz 热点 SSID `14`，信号 99%，PC IPv4 `10.186.25.124`
- 通过 ARP 邻居确认三块板在线地址与 MAC，并与 MQTT Client ID 后缀对应：

| Node ID | 热点 IPv4 | MAC |
|---|---|---|
| `env-01` | `10.186.25.75` | `30-00-73-C5-0E-D5` |
| `pir-01` | `10.186.25.52` | `74-00-73-2D-F4-2C` |
| `smoke-01` | `10.186.25.199` | `C2-00-73-B7-F8-E3` |

- 三块板均成功关联热点、完成 DHCP 与 MQTT 连接；SNTP 已同步（串口/遥测中出现真实 Unix ms 时间戳）。
- 串口日志与 Broker 日志确认三节点 Client ID 稳定、Topic 正确，无身份混淆。

---

## 5. 三板同时在线测试结果

### 5.1 上线过程

- `purrwatch-env-01-300073c50ed5` 连接 Broker：本地时间约 `15:50:29`
- `purrwatch-pir-01-7400732df42c` 连接 Broker：约 `15:50:58`
- `purrwatch-smoke-01-c20073b7f8e3` 连接 Broker：约 `15:51:28`
- 三节点均发布 `status online=true`，后端 `sensor_nodes.online=1`，之后持续 1 Hz 遥测。

### 5.2 连续 10 分钟基线观测

观测窗口：`2026-12-26 15:57:50` ～ `16:07:53`（实际 `603.4 s`，每 5 秒采样，共 120 个样本；串口日志仅做只读抓取，不参与发布）。

| 节点 | 基线记录数 | 10 分钟后记录数 | 新增数 | 平均频率 | 开始/结束在线 |
|---|---:|---:|---:|---:|---|
| `env-01` | 4865 | 5469 | 604 | 1.0009 Hz | 在线 / 在线 |
| `pir-01` | 4490 | 5093 | 603 | 0.9993 Hz | 在线 / 在线 |
| `smoke-01` | 5382 | 5983 | 601 | 0.9960 Hz | 在线 / 在线 |

整个 10 分钟窗口内：

- 三节点 `online` 始终为 `true`，`last_seen_ts_ms` 持续推进，窗口首尾时间戳差约 603–604 秒。
- 未观察到重复 `(node_id, ts_ms)` 记录（`DUPLICATE_KEYS=0`）。
- 未观察到跨节点字段泄漏（`CROSS_FIELD_LEAKS=(0,0,0)`）。
- 未观察到烟雾告警（`SMOKE_ALERTS=0`）。
- 前端首页在窗口内保持三卡片在线，每 5 秒轮询可见数据更新时间推进；例如 `15:52:46` 到 `15:52:51` 温度/湿度/光照与采样时间均随真实上报更新，`16:13:36` 仍一致更新。

结论：三板同时在线与持续上报通过。

---

## 6. 三节点数据上报统计与数据隔离

### 6.1 MQTT / 数据流观察

- Broker `$SYS/broker/clients/connected=4`（后端 + 三节点）。
- 6 秒只读订阅采样中 Topic 严格分离：
  - `env-01` 仅携带 `temp_c/humidity/illuminance`，`food_g:null, water_g:null`；
  - `pir-01` 仅携带 `pir_motion`，`food_g:null, water_g:null`；
  - `smoke-01` 仅携带 `smoke_mv`，`food_g:null, water_g:null`，无 `smoke_alarm`。
- 串口日志中三节点 payload 与 MQTT 样本一致；没有跨节点数据或 Topic/payload `node_id` 不一致。
- 后端入库按节点隔离，前端三节点各自显示，不混用其他节点字段。

### 6.2 10 分钟窗口数据完整性

| 检查项 | 结果 |
|---|---|
| `env-01` 采样数 / 温度范围 / 湿度范围 / 光照范围 | 606 条；`21.92–22.95 ℃`；`32.30–36.64 %RH`；`37.5–44.2 lx` |
| `pir-01` 采样数 / `true` 次数 / `null` 次数 | 604 条；`true=4`；`null=0` |
| `smoke-01` 采样数 / ADC 范围 / `smoke_alarm` 非空 / `food_g/water_g` 非空 | 603 条；`58.0–63.0 mV`；0；0 |
| 跨节点字段泄漏 | 0 / 0 / 0 |
| 重复 `(node_id, ts_ms)` | 0 |
| 烟雾相关告警 | 0 |
| 近 1 小时新增低重量告警 | 0 |

- 说明：`pir-01` 的 4 条真实 `true` 出现在 `15:58:57`、`15:58:58`、`15:58:59`、`16:05:20`；其余稳定为 `false`。三节点在线期间未出现硬件 `null` 字段（健康传感器不上报 null）；null 显示逻辑见 N6-C 单元测试。

---

## 7. 传感器真实数据验证结果

### 7.1 IA1 / `env-01`

- 串口每周期确认 `sht30=OK bh1750=OK`，`temp_source=HARDWARE`、`humidity_source=HARDWARE`、`light_source=HARDWARE`。
- 真实数据随环境变化：10 分钟内温度 `21.92→22.95 ℃`、湿度 `32.30→36.64 %RH`、光照 `37.5→44.2 lx`。
- 前端 IA1 卡片与历史页只查询 `node_id=env-01`，显示 ℃ / %RH / lx；无跨节点字段。
- 采样时间与最近上报时间真实推进；无默认值/伪造数据。

### 7.2 IS1 / `pir-01`

- 串口 `[PIR] state=IDLE gpio=10`；真实 `pir_motion` 为 `false` 稳定运行，并在窗口内实际出现 4 条 `true`（MQTT/DB 已确认）。
- 前端在 `false` 时显示“未检测到人体/热源活动”；`true` 对应“检测到人体/热源活动”，`null` 对应“暂无有效数据”（N6-C 单元测试覆盖，且页面文案始终限定为人体/热源活动）。
- 页面明确提示“PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断”，未出现“猫在场/猫离开/猫活动识别”等肯定性误述。
- 浏览器实时观察阶段主要为稳定 `false`；真实 `true` 样本以串口/DB/MQTT 记录为准。

### 7.3 SF1 / `smoke-01`

- 串口始终 `adc=OK beep=OFF`，ADC 原始读数 `58–63 mV`（窗口内），无加热、无烟雾、无蜂鸣器触发。
- MQTT/DB `smoke_alarm` 全为 `null`；烟雾相关告警 0 条；无 ppm 换算。
- 前端实时显示 `MQ-2 原始 ADC 61 mV` 左右，并显示“未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。”；后端 `smoke_alarm` 仅按真实字段展示，当前为“暂无有效数据（不代表已完成传感器标定）”。
- `null` 状态由健康 SF1 不产生；前端空值处理由 N6-C 测试覆盖，页面不使用 0 替代 null。

### 7.4 称重

- 10 分钟窗口 `smoke-01` 的 `food_g/water_g` 非空计数 0；`env-01`/`pir-01` 同样无称重字段。
- 前端未展示 `food_g`/`water_g`，显示“食盆/水盆重量为软件模拟数据（非真实硬件称重），本页不展示模拟重量，也不触发真实低重量告警。”
- 测试期间近 1 小时新增低重量告警 0；既有历史演示告警仍保留但非本阶段产生。

---

## 8. 单节点断网和恢复测试结果

### 8.1 测试方法

- 目标：仅阻断一个节点，验证其离线/恢复且其他两节点持续上报。
- 现场 Windows 防火墙服务处于关闭状态，首次尝试用临时防火墙规则无效（节点短暂断开后立即重连，不满足持续阻断）；因此改用经用户 UAC 授权的提权助手执行：
  1. 在 WLAN 邻居表将目标节点 IP 指向本地管理假 MAC `02-00-00-00-00-00`（Permanent），阻断 PC 与该节点 ARP 解析/回程；
  2. 调用 `SetTcpEntry(DELETE_TCB)` 清除目标节点现有 TCP 1883 连接；
  3. 恢复时移除邻居条目，让 ARP 重新学习真实 MAC。
- 测试后已向提权助手发送 STOP：临时防火墙规则已清理且无残留；三个节点 ARP 邻居均恢复真实 MAC/动态；提权进程已退出。
- 本方法通过真实网络层隔离单节点，确认 Broker 日志出现对应节点连接断开、其他节点连接保持、后端约 4 秒内收到 offline/LWT 状态并置离线；未修改固件、Topic 或后端逻辑。

### 8.2 逐节点结果

| 节点 | 阻断命令/生效时间 | 后端检测离线 | 离线期间目标新增 | 离线期间其他节点 6 秒新增 | 恢复解除时间 | 后端恢复在线/新数据 | 前端观察 |
|---|---|---|---|---|---:|---|---|---|
| `env-01` | 16:09:28 / 16:09:31 | 16:09:32（约 1–4s） | 0（最后样本 16:09:28） | `pir-01` +6、`smoke-01` +6，均在线 | 16:09:48 / 16:09:49 | 16:09:53 恢复，计数随后 +15 | 16:09:45 显示离线并保留旧数据（22.8℃/33%RH/42.5lx，采样 16:09:28）；16:10:04 前已恢复在线并更新新采样 |
| `pir-01` | 16:10:07 / 16:10:11 | 16:10:11 | 0（最后样本 16:10:08） | `env-01` +6、`smoke-01` +6，均在线 | 16:10:24 / 16:10:26 | 16:10:32 恢复，计数随后 +5、6 秒后累计 +22 | 16:10:24 检查显示离线，旧值保留并标注最近上报 16:10:08；16:10:45 前恢复在线 |
| `smoke-01` | 16:10:45 / 16:10:49 | 16:10:49 | 0（最后样本 16:10:46） | `env-01` +6、`pir-01` +6，均在线 | 16:11:01 / 16:11:03 | 16:11:04 恢复，计数随后 +9、6 秒后累计 +15 | 约 16:10:55 显示离线并保留旧数据/未标定声明，最近上报 16:10:46；16:11:20 前恢复在线 |

每次单节点阻断：

- 只新增 1 条 `传感器离线` 告警（成功隔离测试：`env-01` alert 33、`pir-01` alert 34、`smoke-01` alert 35；首次失败防火墙尝试为 alert 32），未出现烟雾/重量/猫识别误解告警。
- 其他两个节点在线状态与 1 Hz 上报不受影响；解除后目标节点自动重连，无需 Reset。
- Broker 日志记录对应节点连接断开并重连，恢复后 Client ID 保持一致。
- 浏览器离线卡片保留最后一次有效数据并明确显示“不是实时数据”和采样/上报时间；恢复后下一次 5 秒轮询自动更新为在线。

> 说明：失败的首轮防火墙尝试造成 `env-01` 一次短暂断开/重连与 1 条离线告警，之后重新完整执行成功的 ARP 隔离测试；不把该失败尝试计为通过证据。

---

## 9. Mosquitto 重启测试结果

- 基线：三节点在线，`env-01`/`pir-01`/`smoke-01` 计数分别为 `5680/5307/6198`（16:11:33–35）。
- 操作：`docker restart purrwatch-mosquitto`，返回 rc=0，耗时约 0.58s。
- 观察：
  - 重启瞬间三节点在 DB 中均被置离线（0.59s 采样时 `offline_seen` 全部为 True），产生 3 条 `传感器离线` 告警（alert 36–38，16:11:35）。
  - Mosquitto 约 1s 内重新监听 1883；`purrwatch-backend` 于 16:11:36 重连；三节点约 16:11:37 全部重连 Broker，Client ID 保持不变。
  - 恢复全部条件（三节点在线且计数均超过重启前）于重启后约 **2.6s** 达成。
  - 恢复后 6 秒新增：`env-01 +9`、`pir-01 +9`、`smoke-01 +8`；全部在线，无重复/串台。
  - 前端随后轮询自动显示三节点在线并更新数据（16:11:46 检查均在线）。
- 结论：Mosquitto 重启自动恢复通过；3 条瞬时离线告警为连接中断真实记录，无烟雾/重量告警。

---

## 10. 后端重启测试结果

### 10.1 `docker restart purrwatch-backend`

- 基线：三节点在线计数 `5702/5329/6218`（16:11:55–56）。
- 操作：`docker restart purrwatch-backend`，返回 rc=0，耗时约 1.22s。
- 观察：
  - 后端 `/health` 于重启开始后约 **2.54s** 恢复 HTTP 200。
  - 三节点在 DB 中均保持在线（`offline_seen=False`），未新增离线告警。
  - 约 **3.05s** 三节点计数全部超过重启前；恢复后 6 秒各新增 7 条。
  - Broker 日志确认 `purrwatch-backend` 重连并恢复订阅（16:11:57 左右），三节点连接未断开。
  - 后端日志无 error/traceback；前端轮询后续自动更新。
- 结论：后端重启数据消费与 MQTT 重连恢复通过。

### 10.2 后端短暂不可用（前端真实 HTTP 错误路径）

- 操作：`docker stop purrwatch-backend`（16:12:14），保持约 18 秒后 `docker start purrwatch-backend`（16:12:32，16:12:34 `/health` 200）。
- 前端表现（16:12:23 检查）：
  - 首页显示错误横幅 `HTTP 500` + 重试按钮；
  - 显示“网络或服务异常时保留上次有效数据；以下数据不是最新实时数据，请以采样时间为准。”；
  - 三张节点卡片保留最后有效数据（采样 16:12:11），未出现 Mock 数值/`bowls-01`；
  - 未白屏、未崩溃。
- 恢复：
  - 未点击重试按钮，前端下一次 5 秒轮询自动清除错误（16:12:38 检查 `hasError=false`）；
  - 三节点卡片恢复在线，采样时间更新为 16:12:36/16:12:37/16:12:36；
  - 后端日志无错误，Broker 确认后端于 16:12:33 重连；DB 计数继续增长（16:12:37 三节点均在线且有新数据）。
- 截图：`docs/experiments/assets/n6-d-backend-error.png`。

---

## 11. 前端异常与恢复测试结果

### 11.1 前端服务短暂不可用（真实 fetch 网络异常）

- 操作：16:12:56 停止 Vite 开发服务约 14 秒后重新启动（未刷新页面、未点击重试）。
- 现象（16:13:04 检查）：
  - 页面保留已加载内容，错误横幅显示 `网络异常，无法连接后端服务` + 重试按钮；
  - 显示旧数据缓存提示；三张节点卡片仍保留最后有效数据，未出现 Mock fallback。
- 恢复：Vite 重新启动后，前端 5 秒轮询自动恢复（16:13:21 检查错误消失，三节点重新显示在线，采样时间更新至 16:13:19，`REAL` 标识保持）。

### 11.2 N6-D-5 前端最终联调检查

- 三节点在线状态：首页三卡片均显示在线；数据来源均标注 `真实硬件 REAL`。
- 离线节点保留最后有效数据并明确时间与“不是实时数据”，截图：
  - 环境节点离线：`docs/experiments/assets/n6-d-env-offline.png`
  - 烟感节点离线：`docs/experiments/assets/n6-d-smoke-offline.png`
- 节点恢复后自动更新：三个节点恢复后下一轮轮询均自动回到在线，无需刷新页面。
- 单节点异常隔离：一次仅一个节点离线，其他两节点持续在线更新。
- 后端重启/停止恢复：错误出现后自动重试恢复，无需手动刷新。
- Mock fallback：HTTP 500、Vite fetch 网络异常、后端不可用场景均无 Mock 数据/旧 `bowls-01` 数据冒充；仅显示真实旧数据并标注“不是最新实时数据”。
- 空数据与 0 区分：真实运行数据无 `null` 触发（健康传感器），N6-C 单元测试已覆盖 `formatNumber(0)="0"` 与 `null="--"`、`formatPirState(null)="暂无有效数据"`；浏览器在历史 1h 空窗口场景显示“所选时间范围暂无历史数据”，未补造数据。
- 历史数据按节点独立：
  - 最终检查选择 `env-01`、`pir-01`、`smoke-01` 的 24h 查询分别请求 `node_id=<node>&hours=24`；
  - 返回条数分别约 `5185 / 5162 / 6301`（随实时窗口变化）；
  - 三节点历史页面均无重量趋势/重量字段，SF1 保留未标定声明；
  - 切换节点/范围独立显示，无跨节点混合。
- 传感器语义与文案：
  - IA1 温度/湿度/光照真实刷新；
  - IS1 仅“人体/热源活动”，未出现肯定性猫识别表述；
  - SF1 仅原始 ADC mV，未显示 ppm 浓度或前端推断烟雾报警；
  - 页面底部保留模拟重量说明，未展示 `food_g`/`water_g` 数值。
- 控制台：测试过程中预期注入了后端停止（HTTP 500）和 Vite 停止（ERR_CONNECTION_REFUSED）错误；恢复后无当前错误，仅有既有 `favicon.ico` 404 和 Vite HMR WebSocket 瞬断日志。
- 运行环境：本机 Windows 11 + 桌面 Chromium，Vite dev 5173 代理至 8000；页面交互流畅，无新增重型依赖。

---

## 12. 失败项及已知限制

### 12.1 测试过程中的失败/异常尝试（不影响最终通过）

1. **首次防火墙规则阻断无效**：本机 Windows Defender Firewall 三个 Profile 均为 `Enabled=False`，临时防火墙规则不会拦截流量；`env-01` 在 `16:08:19` 被删除 TCP 后约 3 秒内重连并恢复上报，产生 1 条离线告警。随后改用提权 ARP 邻居隔离 + TCP 连接清除，重新完整执行 `env-01` 测试并通过；该失败尝试未计作通过证据。
2. **Mosquitto 重启瞬态离线告警**：重启 Broker 导致三节点在 DB 中被观测到短暂离线并产生 3 条 `传感器离线` 告警，约 2.6 秒内全部自动恢复；属于真实连接中断记录，未出现烟雾/重量告警。
3. **首次监控脚本 SQLite 只读查询偶发失败**：首版 10 分钟监控在约 3 分钟处遇到一次 `attempt to write a readonly database`；已增强为带重试的只读采集脚本并重新完成完整 603.4 秒连续观测，最终 10 分钟数据来自完整的第二次采集；未影响硬件、后端或数据库。

### 12.2 保留限制与未覆盖项

1. **整机 Wi-Fi/热点总断开未在 N6-D 重复执行**：前后端在同一 Windows 电脑，断本机 Wi-Fi 不阻断 localhost 前端请求且会同时影响三节点；本阶段用“停止后端 → HTTP 500”和“停止 Vite → fetch 网络异常”覆盖前端错误提示/旧数据保留/自动恢复，并使用单节点 ARP 隔离与 Mosquitto 重启覆盖网络/MQTT 中断路径。N5-D 历史热点断开恢复不作为本阶段实板验收证据。
2. **单节点断网为受控 ARP 隔离**：不是物理拔线/断电；但 Broker 实际检测到连接断开、后端收到 offline 状态并触发离线告警，节点恢复后真实重连；测试后邻居/规则/提权进程均已清理。若未来需要物理断电 LWT 路径，可另做专项。
3. **PIR 真实 `true` 的浏览器实时文字抓取**：真实 `true` 样本在 10 分钟窗口内出现 4 次（MQTT/DB/串口链路上有记录），但浏览器页面 5 秒轮询期间主要落在稳定 `false`；前端 `true` 文案映射由 N6-C 单元测试覆盖，本阶段未现场抓拍到实时卡片显示“检测到人体/热源活动”。
4. **健康硬件不产生 `null` 字段**：PIR/SF1 正常上报时有有效值；`null` 字段显示由 N6-C 单元测试与页面逻辑覆盖，本阶段未用伪造消息制造 null。
5. **前端部署形态**：浏览器验证使用 Vite 开发服务（5173），未启动/重建 frontend Docker 容器；N6-E 可再做生产构建/容器部署验证。
6. **历史数据条数持续增长**：真实 1 Hz 数据使 `sensor_readings` 持续增长，24h 曲线可达数千点；当前页面渲染正常，但长期 24 小时/多节点存储与图表性能可在后续优化，本阶段未删数据、未改结构。
7. **测试产生的离线告警与 demo 历史告警**：本阶段新增 7 条 `传感器离线`（含首次失败尝试 1 条、三节点成功隔离各 1 条、Mosquitto 重启 3 条）；无烟雾告警、无本阶段新增低重量告警。既有演示数据中的历史告警仍保留，未清理。
8. **提权辅助**：本次单节点测试需临时管理员权限修改本机邻居表；助手已停止、无临时防火墙规则/ARP 假条目残留；不影响日常运行。
9. **favicon 404**：既有页面静态图标 404 保留，无运行时异常。

---

## 13. 必要修改的文件清单

### 13.1 N6-D 新增

- `docs/experiments/n6-d-integration-recovery-report.md`（本报告）
- `docs/experiments/assets/n6-d-dashboard-online.png`
- `docs/experiments/assets/n6-d-env-offline.png`
- `docs/experiments/assets/n6-d-smoke-offline.png`
- `docs/experiments/assets/n6-d-backend-error.png`
- `docs/experiments/assets/n6-d-history-smoke-online.png`

### 13.2 N6-D 未修改

- 固件源码/协议/采样频率/烟雾阈值/蜂鸣器控制：未修改
- 后端业务代码/数据库结构：未修改（N6-B 工作区修改保留但本阶段未追加改动）
- 前端源码：未修改（N6-C 工作区修改保留但本阶段未追加改动）
- Docker Compose/Mosquitto 配置：未修改
- 既有 N5-G/N5-H/N6-A/N6-B/N6-C 报告及 N6-B/N6-C 文件：未覆盖、未删除

### 13.3 既有未提交变更（保留）

- `backend/app/mqtt_client.py`、`backend/app/services/ingest.py`（N6-B）
- `backend/tests/test_n6_sensor_pipeline.py`（N6-B）
- `frontend/package.json`、`frontend/src/App.vue`、`frontend/src/api/client.js`、`frontend/src/router/index.js`、`frontend/src/styles.css`、`frontend/src/views/Dashboard.vue`、`frontend/src/views/Environment.vue`（N6-C）
- `frontend/src/api/session.js`、`frontend/src/utils/polling.js`、`frontend/src/utils/sensors.js`、`frontend/src/views/Login.vue`、`frontend/tests/n6c-api.test.js`、`frontend/tests/n6c-sensors.test.js`（N6-C 新增）
- 原有未跟踪报告和 N6-C 截图

---

## 14. 测试证据和截图

### 14.1 关键原始观测

- 串口现场：`COM3=env-01`、`COM4=pir-01`、`COM5=smoke-01`，日志确认板型/HARDWARE 字段/SIMULATED 称重为 null/SF1 beep OFF。
- 10 分钟窗口：每节点 601–604 条、约 1 Hz，`CROSS_FIELD_LEAKS=(0,0,0)`、`DUPLICATE_KEYS=0`、`SMOKE_ALERTS=0`。
- 单节点隔离：Broker 日志对应节点断开/重连，其他节点 6 秒各 6 条持续上报；恢复时间 3–8 秒；三节点均自动恢复。
- Mosquitto 重启：0.58s 容器重启，三节点 2.6s 内全部恢复，后端重连。
- 后端重启：1.22s 容器重启，2.54s 健康恢复，3.05s 数据恢复，三节点未掉线。
- 后端停止/启动：前端显示 HTTP 500 + 旧数据保留 + 自动恢复；无 Mock。
- Vite 停止/重启：前端显示真实 fetch 网络异常 + 旧数据保留 + 自动恢复；无 Mock。
- 测试结束状态（16:14:36 只读快照）：`env-01`/`pir-01`/`smoke-01` 均在线，`last_seen` 16:14:34–35；计数 `5841/5468/6358`；`smoke_alarm` 无；总告警 38（烟雾告警 0）；MQTT 连接数 4；后端 `/health` 200，无错误日志。
- 清理：提权助手已停止，无 `PurrWatch_N6D_Block_*` 防火墙规则，三节点 ARP 邻居均为真实动态 MAC，Vite 开发服务已停止，浏览器测试标签已关闭。

### 14.2 截图索引

| 截图 | 内容 |
|---|---|
| `docs/experiments/assets/n6-d-dashboard-online.png` | 三节点在线首页（env/pir 在线、SF1 在线标签可见、REAL 标识、PIR 非猫识别提示） |
| `docs/experiments/assets/n6-d-env-offline.png` | 单独隔离 `env-01` 时前端离线卡片：保留旧数据与采样时间、其他节点在线 |
| `docs/experiments/assets/n6-d-smoke-offline.png` | 单独隔离 `smoke-01` 时前端离线卡片：保留旧 ADC/未标定声明、其他节点在线 |
| `docs/experiments/assets/n6-d-backend-error.png` | 后端停止期间前端 HTTP 500 错误横幅、旧数据缓存提示、无 Mock |
| `docs/experiments/assets/n6-d-history-smoke-online.png` | SF1 在线历史曲线、原始 ADC mV 与未标定声明（无 ppm/重量曲线） |

截图均不含密码、Token 或热点密码。

---

## 15. N6-E 是否具备进入条件

**具备进入 N6-E 的条件。**

### 已可靠验证

- 三块 BearPi 同时在线（>10 分钟）且 1 Hz 持续上报；COM/板型/Node ID/热点地址/客户端身份现场确认。
- 后端入库、字段隔离、节点归属与 Topic/payload 身份一致；无重复、无串台、无烟雾异常、无异常称重。
- IA1 真实温湿度光照变化；IS1 真实 PIR 活动（含真实 true/false 记录）；SF1 原始 ADC mV 且蜂鸣器始终 OFF；称重保持 null 且前端隐藏模拟称重。
- 三节点逐台单节点网络隔离与恢复通过，其他节点不受影响，前端离线保留旧数据、恢复自动上线。
- Mosquitto 重启、后端重启、后端短暂不可用、前端 fetch 网络异常均自动恢复；无 Mock fallback。
- 浏览器三节点展示、历史按节点独立、错误/离线/恢复状态通过。

### 保留问题/建议在 N6-E 处理

1. 完成全量回归（前端 16 项、后端 97 项按需复跑）与生产构建/前端容器部署检查。
2. 如需要更严格验收，可补做整机热点总断开/物理断电 LWT 专项（本阶段未作为通过证据）。
3. 整理并提交 N6-B/C/D 变更时，保留本报告与截图；Git 提交信息使用中文 Conventional Commits；不要提交临时脚本/凭据。
4. 如需减少测试/历史 `传感器离线` 告警噪音，应在后续单独授权下评估，不在本阶段删改真实数据。

**最终状态：`N6_D_READY_WITH_LIMITATIONS`。本阶段结束，未自动进入 N6-E，等待审阅与授权。**
