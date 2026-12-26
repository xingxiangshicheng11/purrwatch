# PurrWatch N6-E 最终回归、仓库审查与统一交付报告

## 1. 最终状态

**`N6_E_READY_WITH_LIMITATIONS`**

结论：N4–N6 的代码、测试、文档、实板证据与 PR 范围已完成统一审查和最终回归。后端全量 97 项、前端 16 项、固件主机 C 测试 8,534 项检查全部通过；Ruff、ESLint、Prettier、Vite 生产构建通过；Docker 后端与 Mosquitto 健康、核心 API 只读检查通过、历史数据保留；README、部署说明、契约与项目术语已统一，未删除任何历史报告或其他成员成果。PR 标题、正文草稿及文件范围已准备，未创建 PR。

保留限制（非阻塞交付审查，需在后续同步/部署阶段处理）：

1. **分支同步风险**：当前分支基于 `6b7ab13`，相对 `origin/main`（`bb0806d`）为 ahead 6 / behind 32，多个文件重叠；创建 PR 前需在用户授权下同步/rebase 并解决冲突。
2. N6-E 最终检查时三块 BearPi 均已离线（最后上报 16:18:40–45），非 N6-E 断开；N6-E 未重新烧录/复位/注入故障，在线状态与恢复证据来自 N6-D 实板测试。
3. 本阶段未在 VMware SDK 内重新执行 `hb build` 或烧录；固件源码未改动，已执行主机 C 逻辑测试并核对现有正式固件归档 SHA-256。
4. 蜂鸣器仅单次约 500ms/自动关闭通过实板验证，PWM group 限制导致二次启动失败，重复触发/中途关闭未验证；SF1 仅未标定 ADC mV，未完成烟雾/PPM 标定；真实称重未接入，`food_g`/`water_g` 为 null，模拟称重为 `SIMULATED`。
5. 前端其他旧页面未全部提供三节点页面同级网络重试 UI；`frontend/src/mock/data.js` 为无引用遗留 Mock（正式页面不回退）；Vant 全局注册未使用；Token 存 localStorage 存在 XSS 风险；默认开发密钥仅用于本地演示，共享/生产必须设置 `PURRWATCH_SECRET_KEY`；Mosquitto 示例配置为本地匿名无 TLS。
6. 前端 Docker 镜像未重建验证；本阶段浏览器回归使用 Vite 开发服务；现有历史报告未改写（保留原始测试结果/口径），当前文档口径已统一。

---

## 2. Git 基线

### 2.1 执行前（也是本阶段结束时的 Git HEAD 基线）

- 当前分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`（`docs: 记录 SF1 蜂鸣器实板测试结果`）
- upstream：`origin/feat/guobiru-n4-sensor-integration`（同 SHA）
- ahead/behind：`0/0`
- staged：无
- `git diff --check`：`RC=0`

本分支相对 `origin/main`：

- `origin/main`：`bb0806d`（`feat(frontend): 完成前端真实接口联调、自适应与异常场景验收 (#37)`）
- merge-base：`6b7ab137d79bfdb5e378e02e35a2ef23e21ed3eb`
- ahead：`6`（已推送的 N4/N5 提交）
- behind：`32`（其他成员/main 的后续提交未合入本分支）
- 当前分支已推送的 6 个提交（不重做、不改写历史）：

```text
1f47584 docs: 记录 SF1 蜂鸣器实板测试结果
612d3c6 test(firmware): 添加 SF1 蜂鸣器安全测试
02e0424 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b docs: 补充 N5 多板型网络交付文档
c20b9d5 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c feat(firmware): 完成 N4 多板型传感器集成
```

- 这 6 个提交均符合 Conventional Commits；无重复/无意义提交。更早历史由 main 合入（含 #28/#29/#30 等）。
- 与 `origin/main` 重叠文件包括 `README.md`、`deploy/README.md`、`docs/contracts/{api,mqtt_topics}.md`、`firmware/bearpi-hm-nano2/*`、`backend/*`、`frontend/*` 等，PR 前必须同步并解决冲突（本阶段未执行 merge/rebase）。

### 2.2 工作区状态

- N5-B/C/D/EF 与 N5-H 已推送提交保持原有内容（`c20b9d5`、`1b8812b`、`02e0424`、`612d3c6`、`1f47584`），不重做。
- N6-B 未提交修改：`backend/app/mqtt_client.py`、`backend/app/services/ingest.py`、新增 `backend/tests/test_n6_sensor_pipeline.py`。
- N6-C 未提交修改/新增：`frontend/package.json`、`frontend/src/App.vue`、`api/client.js`、`router/index.js`、`styles.css`、`views/Dashboard.vue`、`views/Environment.vue`；新增 `api/session.js`、`utils/polling.js`、`utils/sensors.js`、`views/Login.vue`、`tests/n6c-api.test.js`、`tests/n6c-sensors.test.js`。
- N6-C/D 截图资产保留在 `docs/experiments/assets/`；N5-G/N5-H/N6-A/B/C/D 报告均为未跟踪文件并完整保留。
- N6-E 新增/修改见第 5、6、7 节；本阶段未执行任何 `git add`、`commit`、`push`、`merge`、PR、`reset`、`rebase`、`stash`、`clean`。

---

## 3. 仓库结构审查结果

完整审查与清理表见独立报告：`docs/experiments/n6-e-repository-structure-audit.md`。摘要：

```text
backend/      FastAPI 后端、MQTT 消费、SQLite 模型、规则/告警、20 个测试文件
frontend/     Vue3 管理端、认证/三节点/历史/事件/设备视图、会话/轮询/传感器工具、N6-C 测试
firmware/bearpi-hm-nano2/  当前实际固件（IA1/IS1/SF1、N5 联网、主机 C 测试、SDK 补丁）
firmware/esp32-s3-sensor/  项目书早期 ESP32-S3 骨架（历史方案，保留）
deploy/       Mosquitto/MediaMTX/Nginx/Compose/demo.ps1 + 部署说明
docs/contracts/  REST/MQTT/DB/存储契约
docs/experiments/ N5/N6 报告与截图资产
docs/hardware/ N4 硬件验证报告
docs/datasets/ 数据采集规范与 CSV
docs/prototype/web-console/ 静态设计原型（不参与构建）
scripts/      提交/PR/数据集检查、FFmpeg 录像脚本与测试
simulator/    传感器/虚拟设备/AI 事件模拟器与测试文档
ai-service/   AI 检测/区域工具 demo（重型依赖未安装）
storage/      运行时目录（空目录，忽略）
根目录          README/CONTRIBUTING/.env.example/ruff/CI 配置及团队项目文档(.docx/.pdf)
```

- 目录均有明确用途；`storage/*` 空目录由存储契约和后端初始化使用，不是无用占位。
- 未发现 `.gitkeep`；没有可无风险删除的空目录、重复报告或废弃脚本。
- 本地忽略项（`.venv`、`.pytest_cache`、`.ruff_cache`、`frontend/node_modules`、`frontend/dist`、`data/`、`firmware/bearpi-hm-nano2/build/`、`__pycache__`）未跟踪，不得纳入交付；保持原样。
- `deploy/local/`、`docker-compose.override.yml`、`firmware/.../purrwatch_config.h` 实际不存在，未创建、未修改、未删除。

---

## 4. 清理文件清单

| 路径 | 当前用途 | 清理理由/风险 | 引用检查 | 处理结果 |
|---|---|---|---|---|
| `frontend/src/mock/data.js` | 早期 Mock 演示数据 | 当前正式前端无引用；但属原有团队遗留资料，删除可能影响未来演示参考 | `frontend/src`/`tests` 无导入；仅历史报告提及 | **保留**（正式页面不回退；不进入真实数据路径） |
| `firmware/esp32-s3-sensor/` | 早期 ESP32-S3 骨架 | 已被 BearPi 方案替代，但为项目历史方案 | firmware/root README 提及 | **保留** |
| `docs/prototype/web-console/` | 静态设计原型 | 正式 `frontend/` 已实现；原型仍为设计参考 | 原型 README/改造说明引用 | **保留** |
| 根目录 `.docx`/`.pdf` | 立项、分工、计划、模板等团队文档 | 无代码引用但属团队材料，无法判定无效 | 根 README 提及现有文档；无重复判定 | **保留** |
| `docs/experiments/n5-*`、`n6-a/b/c/d` | 历史报告与证据 | 禁止删除历史实验报告/未审阅报告 | 报告互引/证据索引 | **保留** |
| `storage/{clips,recordings,snapshots,reference_images}` | 运行时存储目录 | 空目录但由代码/契约使用 | `backend` 初始化、`storage_layout.md` | **保留** |
| `firmware/bearpi-hm-nano2/build/n4f/新建文件夹*` | 忽略目录内本地空目录 | 不属于跟踪内容 | `.gitignore` | **保留（未跟踪）** |
| `.gitkeep` | 无 | 未发现 | `find` | **不适用** |
| `.env`/真实密钥/运行数据库/日志 | 不存在于跟踪范围 | 已忽略 | `.gitignore`、`git ls-files` | **不纳入交付** |

**清理前后变化：删除文件 0、删除目录 0；目录结构无变化。** 仅新增 N6-E 审查/交付报告、PR 草稿、截图 `n6-e-dashboard-status.png` 及文档内容更新。

---

## 5. 统一术语与口径结果

| 主题 | 统一口径 | 修改/检查结果 |
|---|---|---|
| 设备身份 | E53-IA1 ↔ `env-01`；E53-IS1 ↔ `pir-01`；E53-SF1 ↔ `smoke-01` | 固件宏/测试/前端/契约一致；`bowls-01` 明确仅为旧节点/模拟器兼容，不混入三节点真实卡片 |
| IA1 数据 | 温度 ℃、相对湿度 %RH、光照 lux | 契约/README/前端统一；前端原 `lx` 统一为 `lux`，图表/摘要/测试同步更新（N6-E 截图可见 `lux`） |
| IS1 数据 | PIR 人体/热源活动检测 | 前端/契约/README 明确不代表猫识别/猫在场/猫行为识别；保留历史报告中的“未验证猫个体检测”表述作为历史限制 |
| SF1 数据 | MQ-2 未经标定的原始 ADC 读数（mV），不代表 ppm 或准确烟雾浓度；固件不发 `smoke_alarm` | README/契约/前端声明/部署文档统一；后端 1500 mV 旧规则明确标注为未标定启发式与旧协议兼容；实测范围注明 N3/N4 72–76、N5 66–72、N6-D 58–63 mV |
| 称重 | 软件模拟数据（`SIMULATED`，非真实硬件称重）；三节点 `food_g/water_g` 固定 null | 前端隐藏并显示 `SIMULATED` 说明；契约/README 同步；测试断言无重量卡片/图表；近期低重量告警 0 |
| 蜂鸣器 | 默认 OFF；单次约 500ms/自动关闭已实板验证；第二次启动因 PWM group 限制 `START_FAILED`；重复/中途关闭未验证 | 固件 README 顶部与硬件表更新；N3/N4 历史记录加注 N5-H 后续进展，未篡改历史结果；N5-H 报告保留原文 |
| 在线状态与新鲜度 | `ONLINE`/`OFFLINE`/`UNKNOWN` 为节点状态；`STALE` 为保留旧数据/无法确认最新 | 前端新增 `nodeStatusCode`/`describeNodeStatus`；卡片显示 `在线 · ONLINE`/`离线 · OFFLINE`/`状态未知 · UNKNOWN`；离线/失败旧数据标注 `STALE` 与采样时间；测试覆盖 |
| 数据来源 | `REAL` 真实设备/API；`MOCK` 仅显式开发演示；`SIMULATED` 软件模拟称重 | 前端正式页面显示 `REAL`；无静默 Mock fallback；模拟重量标注 `SIMULATED`；未引用 mock 文件保留但无导入 |
| 测试状态 | 使用“已完成并通过 / 已完成但存在限制 / 未完成 / 未验证 / 不适用” | 本报告状态明确区分单元/主机/实板/未验证项；不把单元测试或协议模拟写成实板验收 |

> 说明：历史实验报告（N5-*、N6-A/B/C/D）保持原始内容与结果，不回溯改写；当前 README、部署说明、契约、固件当前状态说明及本报告为统一口径。N6-C/D 历史截图中的 `lx`/旧状态文案作为历史证据保留，N6-E 新增截图显示统一后的 `lux`/`OFFLINE`/`STALE`。

---

## 6. README 和文档整理情况

- `README.md`：重写为当前可读的项目入口，包含项目简介、系统架构、硬件组成与三节点、主要功能、技术栈、本地部署（后端/Mosquitto/前端/真实 BearPi 网络配置）、前端访问、测试方式、当前限制；移除“当前是 Mock 骨架/后端未启动回退 Mock/仅 env-01 已实现/其他扩展板未实现”等过时表述。
- `deploy/README.md`：重写部署说明，移除 `D:\cat\purrwatch`/个人电脑路径与旧版本号/“前端默认请求 8000”等不准确表述；明确 Docker/本机裸跑启动顺序、登录认证、真实三节点热点配置、MQTT 端口/防火墙、验证与常见问题。
- `docs/contracts/mqtt_topics.md`：更新时间同步对象、Topic 方向；增加 Topic/payload 节点一致性、缺失 `node_id` 拒绝、三节点字段白名单、时间戳/重复/乱序规则、在线状态/`STALE` 语义、SF1 未标定声明与旧 `smoke_alarm` 兼容边界；修正 SF1 实测范围。
- `docs/contracts/api.md`：补齐 `/api/telemetry/latest|series` 的 `node_id`/`hours`/404/422 行为、三节点字段映射、N6-B 身份/字段隔离与鉴权说明、前端轮询/不回退 Mock 约定、旧烟感规则兼容与未标定说明。
- `docs/contracts/db_schema.md`：更新 `sensor_readings` 字段语义（模拟称重/null、lux、PIR、未标定 `smoke_mv`、旧 `smoke_alarm`）及 `sensor_nodes` 三节点/状态说明。
- `docs/contracts/storage_layout.md`：同步传感器节点（BearPi/兼容 ESP32）与热点描述。
- `firmware/bearpi-hm-nano2/README.md`：更新当前固件状态概述（N4/N5/N6-D、三节点、SF1 语义、N5-H 蜂鸣器能力/限制）；硬件表同步蜂鸣器当前状态；历史 N3/N4 段落加注后续验证，不改写历史数据。
- `docs/presentation-outline.md`、`docs/test_report_template.md`、`simulator/README.md`、`simulator/tests/test_plan.md`：修正“硬件未到货/全模拟器/仅旧 bowls 字段”等过时表述与三节点数据来源说明。
- `.env.example`：仅增加密钥安全注释，无真实凭据。
- `docs/experiments/n6-e-repository-structure-audit.md`（新增）：仓库结构与清理审查报告。
- `docs/experiments/n6-e-pr-body-draft.md`（新增）：已通过 `scripts/check_pr_body.py` 校验的 PR 正文草稿（RC=0）。
- 历史报告全部保留：`docs/experiments/n5-g-git-delivery-report.md`、`n5-h-git-delivery-report.md`、`n6-a-integration-audit-report.md`、`n6-b-backend-validation-report.md`、`n6-c-frontend-integration-report.md`、`n6-d-integration-recovery-report.md`（以及已跟踪 N5 报告）未删除/未覆盖/未篡改测试结果。

---

## 7. 代码审查结果

### 7.1 后端

- 路由与权限：`telemetry.py`、`sensor_nodes.py` 均使用 `get_current_user` 并按 `owner_id` 过滤；未授权 401、跨用户数据不可见；`Node` CRUD、Telemetry latest/series 返回结构与契约一致。
- MQTT 消费：`mqtt_client._dispatch` 按四段 Topic 解析 `expected_node_id`，异常捕获回滚；`ingest_telemetry`/`ingest_sensor_status` 校验 Topic/payload 一致、缺失/非法节点拒绝；字段隔离白名单（`env-*`/`pir-*`/`smoke-*`）；旧无前缀节点兼容；无重复消费逻辑。
- 异常处理：`_parse_ts_ms` 对缺失/null/0/空串回退服务器时间，对非法类型/负值/布尔拒绝；`_parse_finite_float` 清洗 NaN/Inf/字符串；重复 `(node_id, ts_ms)` 幂等；在线状态单调保护。详见 N6-B 报告与 97 项测试。
- 烟感兼容：后端保留旧显式 `smoke_alarm`/1500mV 规则（未改阈值），SF1 不发送 `smoke_alarm`，正常读数不触发；已知限制与契约已写明。
- 未发现调试残留/无效路由/明显权限绕过；`backend/app/config.py` 默认开发密钥与 `.env.example` 样例为已知安全风险（见第 8 节）。

### 7.2 前端

- API 统一经 `src/api/client.js` 注入 Token、统一错误处理，不再导入 Mock；`session.js` 统一会话；`Login.vue` + 路由守卫 + 401 事件回登录一致。
- 三节点卡片/历史统一经 `utils/sensors.js` 映射；仅 `env-01`/`pir-01`/`smoke-01`，过滤旧 `bowls-01`；字段/单位/语义/警示/状态统一；`utils/polling.js` 防重叠/停止/失败自动重试。
- 三节点与登录/历史页面已解除 Mock fallback；其他旧页面（Live/Playback/Events/Cats/Devices）已改为真实 API 但初始加载尚无统一错误/重试 UI（保留限制）；无废弃路由页面。
- 遗留/低风险项：`src/mock/data.js` 无引用但保留；`main.js` 全局 `Vant` 注册及 CSS 当前无业务组件使用（增加约 205KB CSS/2.0MB bundle 警告）；`package.json` 依赖未做清理以避免影响其他成员/锁文件；`vite.config.js` 开发代理正确。
- 已完成前端术语改动：光照单位 lux、状态码 `ONLINE/OFFLINE/UNKNOWN/STALE`、模拟重量 `SIMULATED`；前端测试 16 项通过。

### 7.3 固件

- 三种板型 `BUILD.gn`/`n4_board_config.h` 隔离：IA1（SHT30/BH1750）、IS1（PIR GPIO10）、SF1（ADC Channel 5/蜂鸣器 PWM3）；`n5_net=true` 仅允许 IA1/IS1/SF1，`ALL` 禁止联网；`buzzer_test=true` 仅 SF1 测试模式，正式构建默认关闭。
- Node ID/Topic：`env-01`/`pir-01`/`smoke-01` 与契约一致；`n5_payload` 只输出本板 HARDWARE 字段，`food_g/water_g` 固定 null，无 ppm/`smoke_alarm`；`n5_ring` 固定容量；`n5_net` 负责 Wi-Fi/SNTP/MQTT/LWT/重试；蜂鸣器默认 OFF，N5-H 保护逻辑只在测试编译开关开启时编译。
- 主机 C 测试全部通过（见第 10 节）；固件无源码修改、未重新烧录；仓库忽略 `build/` 和本地配置，不留跟踪调试产物。

---

## 8. 配置安全检查结果

| 检查项 | 结果 | 说明/必要处理 |
|---|---|---|
| 真实 `.env` | 未发现 | `.env`/`.env.local` 已在 `.gitignore` |
| 密码/Token/私钥 | 未发现真实凭据入库 | 测试/文档中 `demo123456` 为本地演示账号；无真实访问 Token 写入仓库（历史报告不含 Token） |
| 默认开发密钥 | `backend/app/config.py` 默认 `purrwatch-dev-secret-change-me`；`.env.example` 同值 | 已注记风险：共享/生产必须设置随机 `PURRWATCH_SECRET_KEY`；本阶段未改默认代码（避免破坏本地运行/测试） |
| MQTT 凭据 | `.env.example` 用户名/密码为空；代码支持可选环境变量 | `deploy/mosquitto/mosquitto.conf` 为本地 `allow_anonymous true`、无 TLS；仅适合本地实验/演示，生产需认证+TLS |
| 固件热点配置 | 本地 `purrwatch_config.h` 不存在；`.gitignore` 明确忽略 | 模板仅占位符；`purrwatch_config.example.h` 不含真实密码 |
| 运行数据/数据库/日志 | `data/`、`storage/*` 子目录、`*.log`、`build/`、`node_modules/`、`dist/` 忽略 | 未发现跟踪的数据库/日志/构建产物；真实数据库 `data/purrwatch.db` 未提交 |
| 大文件 | 跟踪文件中无 >1MB 文件；根目录 `.docx`/`.pdf` 为团队项目文档 | 保留；未提交录制视频 |
| 敏感网络信息 | 本地配置/历史报告包含局域网 IP/热点名等测试环境信息，无密码 | 当前 README/deploy 使用占位符；历史报告保留当时测试环境记录 |

未发现需要停止交付的凭据泄露；已记录生产安全加固项（默认密钥、MQTT 匿名、前端 localStorage Token、演示账号）。

---

## 9. 前后端最终回归结果

在文档/前端术语调整后执行（后端测试使用隔离临时 DB，不污染 demo 数据）：

| 检查 | 命令/范围 | 结果 |
|---|---|---|
| 后端全量测试 | `pytest -q`（隔离临时 DB、`PURRWATCH_MQTT_ENABLED=false`） | **97 passed, 0 failed, 0 skipped**（6.13s；1 条 Starlette/httpx 弃用警告） |
| 后端 Ruff lint | `ruff check .` | **All checks passed** |
| 后端 Ruff format | `ruff format --check .` | **110 files already formatted** |
| 前端测试 | `npm test`（`tests/*.test.js`） | **16 passed, 0 failed, 0 skipped**（16 项，约 0.36s） |
| 前端 ESLint | `npm run lint` | 通过，0 error |
| 前端 Prettier | `npm run format:check` | 通过，全部匹配 |
| 前端生产构建 | `npm run build` | 成功；`index-DjXWyo5p.js` 约 2,019.10 kB、CSS 205.15 kB；仅 bundle >500kB 提示（非失败） |
| 后端 API 只读验证 | 真实 Docker 后端：login/me/sensor-nodes/latest/series（1h） | 登录 200；`me` 200；节点列表 200（4 节点均 offline）；三节点 latest 200；三节点 1h series 分别 1665/1642/1608 条；未授权访问 401 |
| MQTT 消费状态 | Broker `$SYS`/容器日志/DB 最新时间 | 当前 Broker 连接数 1（仅后端）；三节点于 16:18:40–45 后离线（非本阶段断开）；历史遥测保留且最新数据合理；后端日志无 error；烟感告警 0 |
| 浏览器回归 | Vite 5173 打开首页/历史页 | 三节点卡片显示 `离线 · OFFLINE`、旧数据 `STALE`、`REAL` 标识；单位 `lux`/`%RH`/`℃`；模拟重量 `SIMULATED`；无 Mock/`bowls-01` 数据；历史按节点独立、无重量图；截图 `docs/experiments/assets/n6-e-dashboard-status.png` |

> 说明：N6-E 最终检查时三块实板已离线，因此本次浏览器回归展示的是离线保留数据状态；在线三节点真实数据展示、恢复、错误/重试/历史/10 分钟基线证据见 N6-D 报告与截图（`n6-d-dashboard-online.png` 等）。N6-E 未重新连接/复位/注入故障。

---

## 10. 固件检查结果

- 固件源码未修改；`BUILD.gn` 参数/板型隔离检查通过；`purrwatch_main.c` 旧节点任务仍不参与 N5-C/D 单板构建。
- 使用 MinGW gcc 在主机编译并运行全部主机 C 测试（临时目录输出，不修改仓库）：

| 测试 | 检查数 | 失败 | 结果 |
|---|---:|---:|---|
| `test_n4_modules.c`（sensor_frame + weight_sim） | 226 | 0 | `N4_B_TESTS_PASSED` |
| `test_n5_modules.c`（n5_payload + n5_ring + sensor_frame） | 7,890 | 0 | `N5_B_TESTS_PASSED` |
| `test_n5_policy.c`（n5_policy） | 22 | 0 | `N5_C_POLICY_TESTS_PASSED` |
| `test_n5_board_identity.c` IA1 | 85 | 0 | `N5_D_BOARD_TESTS_PASSED` |
| `test_n5_board_identity.c` IS1 | 88 | 0 | `N5_D_BOARD_TESTS_PASSED` |
| `test_n5_board_identity.c` SF1 | 88 | 0 | `N5_D_BOARD_TESTS_PASSED` |
| `test_n5h_buzzer.c`（n5h_buzzer_logic） | 135 | 0 | `N5_H_BUZZER_TESTS_PASSED` |
| **合计** | **8,534** | **0** | **全部通过** |

- 现有正式固件归档核对（未重新烧录）：
  - `build/n5c/purrwatch_n5c_ia1.fwpkg` SHA-256 `fa5b3fe390abc630a4eb3bb02da5b5822cdc71aa7879988a518177350225a7d3`（与 `.sha256` 一致）
  - `build/n5d/purrwatch_n5d_is1.fwpkg` SHA-256 `1165cb9a88fd4f244afb96191288d72277a47194f5c7ec9ff2eeb7f52485b09d`（一致）
  - `build/n5d/purrwatch_n5d_sf1.fwpkg` SHA-256 `ddb3e9bc9759fe3aa36b2fcc4910a02bc8a65f673879edc4c93422b54d158bc7`（正式恢复版本，一致）
- **未执行**：VMware SDK 内 `hb build`、BurnTool 烧录、实板复位/断网/高风险硬件测试（N6-E 无固件改动，且 N6-D 已完成实板联调；保留为未验证项，不冒充重新构建/烧录）。
- 蜂鸣器限制保留：默认 OFF；单次约 500ms 发声/自动关闭实板已验证；二次启动因 PWM group 返回 `START_FAILED`；连续多次/发声期间 `BUZZER_OFF` 未验证。

---

## 11. Docker 和实板状态

- 服务（N6-E 检查时）：`purrwatch-backend` Up、`purrwatch-mosquitto` Up；`/health` HTTP 200；后端日志无 error/traceback；Mosquitto 无异常日志。
- 镜像：后端 `deploy-backend`（`sha256:f5f1b8dd...`，含 N6-B 修复）；Mosquitto `eclipse-mosquitto:2`（`fa12172a...`）。
- 实板（16:23–16:24 最终只读快照）：
  - `env-01` offline，最后上报 16:18:40，DB 累计 6086 条；最新 `temp_c=23.2, humidity=31.25, illuminance=22.5`，其他字段 null；
  - `pir-01` offline，最后上报 16:18:45，累计 5718 条；最新 `pir_motion=false`，其他 null；
  - `smoke-01` offline，最后上报 16:18:41，累计 6605 条；最新 `smoke_mv=60.0, smoke_alarm=null`，其他 null；
  - 告警共 41 条：`传感器离线` 32 条（含历史/N6-D 测试/N6-E 前自然离线），旧演示告警保留（温度/湿度/重量/倾倒/活动等），**烟雾相关告警 0**；本阶段未清理/删除任何告警或数据。
- 数据保留：`data/purrwatch.db` 保留原节点与历史遥测；N6-E 未写入测试消息、未清库、未改结构；数据库可能因后端启动/节点上报正常增长。
- 三节点当前离线是 N6-D 结束后的现场状态（N6-E 未断开/操作设备）；如需最终在线展示需用户重新接通/连接热点后轻量确认。

---

## 12. PR 文件范围

### 12.1 已推送提交（已在分支上，不重做）

`8bd401c`、`c20b9d5`、`1b8812b`、`02e0424`、`612d3c6`、`1f47584`（N4/N5 固件、N5 后端协议测试、N5 文档、N5-H 测试/记录）。这些提交相对 `origin/main` 共 39 个文件差异（见 `git diff --stat origin/main...HEAD`）。

### 12.2 尚未提交的修改文件（应纳入 PR）

- 后端：`backend/app/mqtt_client.py`、`backend/app/services/ingest.py`
- 后端测试：`backend/tests/test_n6_sensor_pipeline.py`（新增）
- 前端：`frontend/package.json`、`frontend/src/App.vue`、`frontend/src/api/client.js`、`frontend/src/router/index.js`、`frontend/src/styles.css`、`frontend/src/views/Dashboard.vue`、`frontend/src/views/Environment.vue`
- 前端新增：`frontend/src/api/session.js`、`frontend/src/utils/polling.js`、`frontend/src/utils/sensors.js`、`frontend/src/views/Login.vue`、`frontend/tests/n6c-api.test.js`、`frontend/tests/n6c-sensors.test.js`
- 文档/契约：`README.md`、`deploy/README.md`、`docs/contracts/api.md`、`docs/contracts/db_schema.md`、`docs/contracts/mqtt_topics.md`、`docs/contracts/storage_layout.md`、`docs/presentation-outline.md`、`docs/test_report_template.md`、`firmware/bearpi-hm-nano2/README.md`、`simulator/README.md`、`simulator/tests/test_plan.md`、`.env.example`
- 报告/证据（新增未跟踪，均应保留并建议随最终交付提交）：`docs/experiments/n5-g-git-delivery-report.md`、`n5-h-git-delivery-report.md`、`n6-a-integration-audit-report.md`、`n6-b-backend-validation-report.md`、`n6-c-frontend-integration-report.md`、`n6-d-integration-recovery-report.md`、`n6-e-repository-structure-audit.md`、`n6-e-pr-body-draft.md`、`n6-e-final-delivery-report.md`
- 截图：`docs/experiments/assets/n6-c-*.png`（2）、`n6-d-*.png`（5）、`n6-e-dashboard-status.png`（1）

### 12.3 删除文件

无。全部改动为新增/修改；未删除任何已跟踪或未跟踪文件。

### 12.4 可能不应提交/需排除

- 已被 `.gitignore` 忽略的 `data/`（含数据库）、`storage/` 子目录、`frontend/node_modules/`、`frontend/dist/`、`firmware/bearpi-hm-nano2/build/`、`.venv/`、缓存/日志/`__pycache__`。
- 本地 `purrwatch_config.h`（若后续生成，含热点密码）与任何真实 `.env`。
- `frontend/src/mock/data.js` 已跟踪且无改动，若未来决定删除应单独确认；本 PR 不删除也不引入引用。
- 不提交临时测试脚本、提权助手、日志、Token/密码。

### 12.5 最终 PR 应包含范围

- 已推送 6 个提交（N4/N5）+ 上述未提交的 N6-B/C 代码/测试 + N6-E 文档/契约/报告/截图；建议在同步最新 `origin/main` 后统一作为一个 N4–N6 传感器集成交付 PR（或按团队评审需要拆分，但本次任务要求准备统一 PR 草稿）。
- **前置条件**：先获得用户授权执行 fetch/rebase/合并最新 `origin/main`，解决与 `origin/main`（32 个提交）的冲突；本阶段未执行 Git 写操作，未创建 PR。

---

## 13. PR 标题与描述草稿

### PR 标题

`feat(sensor): 完成 BearPi 三节点全链路接入与 N4-N6 统一交付`

（符合 Conventional Commits；完整正文已保存并经 `scripts/check_pr_body.py` 校验通过：`docs/experiments/n6-e-pr-body-draft.md`，RC=0）

### PR 描述（摘要；完整模板正文见草稿文件）

**1. 变更背景与目标**：完成 BearPi-HM Nano 2 三节点（`env-01`/`pir-01`/`smoke-01`）采集/联网/后端/前端真实数据全链路；解决认证缺失、Mock fallback、无节点隔离、字段串台/异常消息边界、过时文档和术语不统一问题；统一 N4–N6 交付与验证证据。

**2. 改了什么（改前 → 改后）**：

- 后端：Topic/payload 节点强校验、缺失 `node_id` 拒绝、`env-*`/`pir-*`/`smoke-*` 字段白名单、时间戳/字段清洗、`last_seen` 单调保护；新增 N6-B 回归测试；不改 Topic/阈值/DB 结构。
- 前端：登录页 + Bearer Token + 路由守卫 + 401 处理；移除静默 Mock fallback；三节点真实卡片/历史/5 秒防重叠轮询/节点级错误与旧数据 `STALE` 标注；IA1 ℃/%RH/lux、IS1 非猫识别、SF1 未标定原始 ADC mV、模拟称重 `SIMULATED` 隐藏与说明。
- 文档/部署：重写 README、部署说明，更新 REST/MQTT/DB/存储契约、固件当前状态、演示/测试文档；新增仓库结构审查、N6-E 最终报告与截图；历史报告保持原文。

**3. 改完后的实际效果**：登录后三节点卡片/历史按 `node_id` 独立显示真实数据，在线/离线/旧数据/错误清晰区分，不静默回退 Mock；N6-D 实测三板同时在线约 1Hz 持续 10 分钟、单节点隔离恢复、Mosquitto/后端重启恢复、后端/前端故障恢复；SF1 无虚假烟雾告警，模拟重量不进真实节点卡片/告警。

**4. 验证方式与结果**：后端 pytest 97 passed + Ruff check/format 通过；前端 npm test 16 passed + ESLint/Prettier/Vite build 通过；固件主机 C 测试 7 个测试二进制共计 8,534 checks/0 failures，现有正式固件 SHA-256 与 `.sha256` 一致；Docker `/health` 200、核心 API 200/401 验证通过、后端日志无错误；N6-D 实板 10 分钟与故障恢复证据；PR 正文经 `check_pr_body.py` 校验通过。

**5. 影响范围与兼容性**：不改固件协议/Topic/采样频率/烟雾阈值/蜂鸣器驱动/DB 结构；旧无前缀节点保持兼容；后端收紧非法 Topic/payload/缺失节点/跨板字段/非法时间戳（N6-B 安全修复）；前端正式页面必须有登录且不再回退 Mock；文档与当前实现/语义对齐。

**6. 关联 Issue**：无（如有可补充 Closes 编号）。

**7. 未完成项/风险/回滚说明**：分支基于旧 main（ahead 6/behind 32），PR 前需授权同步/rebase 并解决冲突；蜂鸣器二次启动限制、SF1 未标定、模拟称重、其他旧页面错误 UI、默认开发密钥/MQTT 匿名/Token localStorage、前端 Docker 未验证等限制保留；数据库无迁移，代码可回退，运行数据/历史报告未改写。

**8. 自检清单**：标题规范/后端测试/Ruff/前端测试/lint/format/build/文档同步/无运行数据与密钥提交均已完成；同步最新 main 项待用户授权（未勾选）。

---

## 14. 遗留问题

1. **分支落后 `origin/main` 32 个提交**：存在多文件重叠，需在用户授权下同步/rebase 并解决冲突；本阶段不执行 Git 写操作，不改变 main 历史。
2. 三块实板在 N6-E 最终检查时离线（最后上报 16:18:40–45），N6-E 未重新接入/操作；若需最终在线回归/答辩演示，需确保三块板与热点恢复在线后做轻量状态检查。
3. 固件 SDK 构建/烧录未在 N6-E 重跑；现有固件归档哈希与主机测试通过，N4/N5 历史构建记录有效；N5-H 蜂鸣器限制仍需单独修复 PWM 驱动后再完整验证。
4. SF1 MQ-2 未标定，后端 1500mV 阈值仅为未标定启发式；不得作为 ppm/准确烟雾浓度/认证报警；称重仍为模拟（`SIMULATED`）非真实 HX711。
5. 前端遗留：其他旧页面（Live/Playback/Events/Cats/Devices）缺少统一网络错误重试 UI；`mock/data.js` 未引用但保留；Vant 全局注册无用；bundle 2.0MB 警告；Token 存 localStorage；前端 Docker 生产镜像未验证。
6. 配置安全：共享/生产必须设置随机 `PURRWATCH_SECRET_KEY`；本地 Mosquitto 匿名无 TLS 仅适合实验环境；演示账号 `demo/demo123456` 仅本地演示。
7. 数据库/告警：保留 41 条告警（其中 32 条 `传感器离线`，含 N6-D 测试及自然离线）与历史演示告警；未清理数据；无烟感告警。
8. 历史文档/截图：N5/N6 历史报告原样保留旧环境数据/旧单位文字；N6-E 当前文档与截图（`n6-e-dashboard-status.png`）已统一 `lux`/状态码/`SIMULATED`/`STALE`。

---

## 15. 最终交付建议

- 最终状态 **`N6_E_READY_WITH_LIMITATIONS`**：仓库结构、文档口径、代码审查、前后端/固件主机回归、Docker/真实 API 检查、PR 文件范围与 PR 草稿均已完成；限制项已完整记录，无新的阻断性代码缺陷。
- 建议下一步（需用户审阅并授权后执行）：
  1. 重新 `git fetch origin`，确认 `origin/main` 最新状态；在授权下 rebase/合并并解决冲突（尤其前端/契约/README/固件文件重叠），不要重写已推送历史；
  2. 将 N6-B/C/E 修改及报告/截图按 Conventional Commits 中文提交（`feat`/`fix`/`test`/`docs`/`chore` 等），遵循用户此前约定；不要提交 `data/`、`storage/`、`build/`、`.env`、`purrwatch_config.h` 或真实凭据；
  3. 使用 `docs/experiments/n6-e-pr-body-draft.md` 作为 PR 正文（已通过规范检查）创建统一 PR，关联团队评审；
  4. 如答辩/验收需要在线画面，请恢复三块 BearPi 与热点后做一次轻量在线确认；不需要重复 N6-D 的故障注入测试；
  5. 后续单独排期处理蜂鸣器 PWM、真实称重/烟雾标定、前端旧页面错误 UI、默认密钥/MQTT TLS 加固与 frontend Docker 构建验证。

**本阶段已停止，未执行任何 Git 写操作或 PR 创建，等待审阅最终报告后再决定是否授权统一提交与创建 PR。**
