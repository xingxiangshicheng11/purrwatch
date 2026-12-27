## 1. 变更背景与目标

PurrWatch 在 N4–N6 阶段完成 BearPi-HM Nano 2 三块实板（E53-IA1 `env-01`、E53-IS1 `pir-01`、E53-SF1 `smoke-01`）的采集/联网/后端/前端全链路接入。此前前端缺少可靠登录认证，API 失败会静默回退 Mock 数据，三节点页面未按 `node_id` 隔离且展示模拟重量；后端对 Topic/payload 节点一致性、缺失 `node_id`、乱序状态时间戳和跨板型字段缺少防护。本次统一交付目标：固化 N4/N5/N6 成果、统一术语与数据语义、补齐 README/契约文档、完成全量回归并准备可审查的 PR。

## 2. 改了什么（文件/模块/接口/逻辑，改前 → 改后）

- **后端 MQTT/入库**（`backend/app/mqtt_client.py`、`backend/app/services/ingest.py`、`backend/tests/test_n6_sensor_pipeline.py`）：
  - 改前：Topic 节点段与 payload `node_id` 不交叉校验；缺失 `node_id` 默认写入 `bowls-01`；旧 online 状态可回退 `last_seen_ts_ms`；非法时间戳/字段类型可导致异常；跨板型字段可入库并触发虚假告警。
  - 改后：严格解析 `pet/sensor/<node>/telemetry|status` 并要求与 payload `node_id` 一致；缺失/非法 `node_id` 拒绝；`env-*`/`pir-*`/`smoke-*` 按板型字段白名单隔离（旧无前缀节点兼容）；异常时间戳/数值拒绝或归一化为 null；在线 `last_seen` 单调保护。未修改 MQTT Topic、烟雾阈值或数据库结构。
- **前端认证与真实数据**（`frontend/src/api/{client,session}.js`、`router/index.js`、`App.vue`、`views/Login.vue`）：
  - 改前：无登录/Token 注入；`getWithFallback` 对 401/403/404/500/网络错误全部静默返回 `mock/data.js`。
  - 改后：登录页 + localStorage 会话 + 路由守卫 + Bearer 注入 + 401 清理会话并回登录；移除 Mock fallback，错误/空数据/旧数据显式展示；`REAL`/`ONLINE`/`OFFLINE`/`UNKNOWN`/`STALE`/`SIMULATED` 标识统一。
- **三节点展示与轮询**（`Dashboard.vue`、`Environment.vue`、`utils/{sensors,polling}.js`、`tests/`）：
  - 改前：全局 latest/series 无 `node_id`，含 Mock 称重卡片/图表，无 PIR/光照/未标定 ADC 声明，无轮询与节点级容错。
  - 改后：仅展示 `env-01`/`pir-01`/`smoke-01` 三节点真实数据；温度 ℃、湿度 %RH、光照 lux；PIR 明确“人体/热源活动、非猫识别”；SF1 展示 MQ2 原始 ADC mV 与未标定声明；模拟重量隐藏并标注 `SIMULATED`；5 秒防重叠轮询、卸载清理、失败保留旧数据（STALE）、自动恢复与重试；历史按节点独立查询（1/6/24/72h）。
- **文档与术语**（`README.md`、`deploy/README.md`、`docs/contracts/*.md`、`docs/presentation-outline.md`、`firmware/bearpi-hm-nano2/README.md` 等）：更新三节点/认证/网络/部署/测试说明，清理过时的 Mock/仅单板/蜂鸣器未测试等表述；保留历史实验报告与原始测试数据不改写。新增 N6-E 仓库结构审查与最终交付报告、N6-C/D 截图。
- **N6-E 配置/清理**：仅 `.env.example` 增加密钥风险注释；未删除任何已跟踪/未跟踪文件，未修改运行数据。

## 3. 改完后的实际效果（行为变化/演示步骤/接口示例）

- 启动后端/ Mosquitto/前端后，登录 `demo` 账号（演示账号）即可在首页看到三张 BearPi 节点卡片：在线/离线状态来自 `/api/sensor-nodes`，每个节点独立请求 `/api/telemetry/latest?node_id=...`，历史页独立请求 `/api/telemetry/series?node_id=...&hours=...`。
- 真实硬件运行时显示 `REAL` 实时数据并 5 秒更新；节点离线/请求失败时保留最后有效数据并明确标记 `OFFLINE`/`STALE`，不冒充实时、不回退 Mock；历史页按节点独立显示曲线且无重量图。
- 实板 N6-D 已验证：三节点同时在线 10 分钟、每节点约 1Hz 上报；单独隔离任一节点仅该节点离线并自动恢复；Mosquitto/后端重启后自动恢复；后端不可用/前端服务不可用时页面显示错误并自动恢复；SF1 无虚假烟雾告警、称重不进真实卡片。
- 后端核心接口示例：`GET /api/sensor-nodes` 返回节点状态；`GET /api/telemetry/latest?node_id=env-01` 返回温度/湿度/光照且其他字段 null；`GET /api/telemetry/latest?node_id=smoke-01` 返回 `smoke_mv`、`smoke_alarm=null`，`food_g/water_g=null`。

## 4. 验证方式与结果

- 后端：隔离临时库执行 `pytest -q`：**97 passed, 0 failed, 0 skipped**（含 N6-B 协议/权限/异常时间戳/字段隔离测试）；`ruff check .` 与 `ruff format --check .` 通过（110 files formatted）。
- 前端：`npm test` **16 passed, 0 failed, 0 skipped**；`npm run lint`、`npm run format:check`、`npm run build` 通过（仅有既有 bundle >500kB 警告）。
- 固件主机逻辑测试（未重新烧录/修改固件）：N4 226 checks、N5 Payload/Ring 7890 checks、N5 Policy 22 checks、N5-D 板型隔离 IA1/IS1/SF1 85/88/88 checks、N5-H 蜂鸣器安全 135 checks，全部 0 failures；N5 正式固件归档 SHA-256 与 `.sha256` 一致。
- Docker/实机：`purrwatch-backend` 与 `purrwatch-mosquitto` 运行中，`/health` HTTP 200，后端日志无 error/traceback；N6-D 实板 10 分钟基线、单节点阻断/恢复、Mosquitto/后端重启、真实 API 联调通过。N6-E 最终只读检查时三节点已离线（最后上报 16:18:40–45，非本阶段断开），数据库数据与在线告警保留、烟感告警 0，未重新烧录或注入故障。
- 文档/配置安全：未发现真实 Token/密码/私钥入库；`.env.example` 仅样例，默认开发密钥已注明生产必须替换；`.env`、数据库、构建产物均被忽略。

## 5. 影响范围与兼容性

- 固件协议、Topic、采样频率、烟雾阈值、蜂鸣器驱动、数据库结构：**无变更**。
- 后端：合法旧无前缀节点（如 `bowls-01`）保持字段兼容；**行为收紧**——Topic/payload 节点不一致、缺失/非法 `node_id`、跨板型字段、非法时间戳不再被接受/入库，这是 N6-B 明确的安全修复。
- 前端：正式页面从 Mock fallback 改为必须登录的真实 API 模式；401/错误/空数据不再伪装为正常数据；三节点页面不展示模拟称重。
- 文档：README/部署/契约与当前代码一致；历史实验报告与未提交用户报告保留原文，不篡改历史测试结果。

## 6. 关联 Issue

无（如团队已有对应 Issue，可在创建 PR 时补充 Closes 编号）。

## 7. 未完成项 / 风险 / 回滚说明

- **分支同步风险（高）**：当前分支基于 `6b7ab13`，与 `origin/main`（`bb0806d`）分歧为 ahead 6 / behind 32，README、前端、后端、契约、部署等多个文件重叠；创建 PR 前需在用户授权下 fetch/rebase/合并并解决冲突，本阶段未执行任何 Git 写操作。
- **未完成/未验证**：PIR 不识别猫；SF1 仅未标定 ADC mV、未完成烟雾/PPM 标定；真实称重未接入（`SIMULATED`）；蜂鸣器仅单次约 500ms 验证，第二触发受 PWM group 限制 `START_FAILED`，重复触发/中途关闭未验证；LWT 仅 N6-D 单节点 TCP/ARP 隔离路径验证；前端其他旧页面未统一复杂网络重试；Vant/Mock 遗留文件未清理；历史数据持续增长无归档策略；前端仅 Vite 开发环境完成浏览器回归，未重建 frontend Docker 镜像。
- 回滚：代码可按提交回退；数据库结构无迁移；运行数据/报告未清理；如需回退后端行为，仅还原 `mqtt_client.py`/`ingest.py` 即可恢复旧校验语义（不推荐）。

## 8. 自检清单

- [x] PR 标题符合 `<type>(<scope>): <摘要>` 规范
- [ ] 已从最新 `main` 拉取/同步功能分支（待用户授权后执行，当前分支落后 origin/main）
- [x] 提交信息（已推送的 6 个提交）符合 Conventional Commits；未创建新提交
- [x] 后端改动已运行 pytest、ruff、format check
- [x] 前端改动已运行 npm test、lint、format check、build
- [x] 接口/术语变更已同步更新 README 与 docs/contracts
- [x] 未提交运行数据、真实密钥或本地环境文件
- [x] 实板 N6-D 证据与 N6-E 最终报告已准备
