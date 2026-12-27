# N6-G 主分支集成与冲突处理报告

> 日期：2026-12-26
> 分支：`feat/guobiru-n4-sensor-integration`
> 集成策略：**方案 B：将 `origin/main` 合并（merge）进功能分支**，不改写已发布历史、不 rebase、不 force push
> 状态：合并提交与回归测试已完成；**未执行 push、未创建 PR**，等待用户授权后再进行远端 Git 操作

## 1. 目标与最终决策

本次 N6-G 的目标是把最新的 `origin/main` 与 N4–N6 三节点真实数据集成工作合并，同时保留双方有效成果：

- 保留 N5-G/N5-H、N6-A–F 报告、截图与实验证据；历史报告保持原文，不改写当时环境与结论。
- 保留 N6-B 后端 MQTT 字段隔离与三节点校验能力。
- 保留 N6-C 登录认证、禁止静默回退 Mock、三节点真实数据语义、5 秒轮询与历史查询能力。
- 采用 `origin/main` 的 `Console.vue` + `prototype/console.js` + 登录/路由/API 客户端架构作为前端基线，不恢复旧 Dashboard 页面。
- 保留 `origin/main` 新增的修改密码、猫参考图、设备操作限制 `used_today`、ROI 等后端与前端能力。
- `firmware/esp32-s3-sensor/` 删除为最终决策，合并后保持删除，不恢复 ESP32-S3 遗留骨架。
- 不修改固件协议/Topic/采样/蜂鸣器逻辑、数据库结构、烟感阈值；不重新烧录、不修改 SDK 工作区、不做实板故障测试。

## 2. 合并基线与 Git 状态

| 项目 | 值 |
|---|---|
| 合并前功能分支 HEAD | `dfa7532ee61e96f11ce061ccf9b9d1e9584e2c02` |
| `origin/main` | `bb0806d4d0314057bc7e0d98e16a73fb7a1d40ff` |
| 共同祖先（merge-base） | `6b7ab137d79bfdb5e378e02e35a2ef23e21ed3eb` |
| 合并带入的主分支提交数 | 32 |
| 合并前功能分支领先主分支提交数 | 12（含 N6-G 前已提交的 6 个提交） |
| 合并后 merge commit | `18139727fa5b5c7cf86a7aa23330e543fc4640f8` |
| 合并提交 `1813972` 时 `git rev-list --left-right --count HEAD...origin/main` | `13  0`（领先 13，落后 0；随后新增本 N6-G 报告提交 1 个，最终以 `git log` 为准） |
| 远端功能分支 `origin/feat/guobiru-n4-sensor-integration` | 仍为 `1f47584b648178ff573ff70cee8785806f9d8e99`（未推送新提交） |

合并前的外部备份位于：

`C:/Users/郭/AppData/Local/Temp/opencode/n6g_backup/`

包含 `worktree.patch`、未跟踪文件副本及哈希校验、合并前 bundle，可在需要时用于恢复。

## 3. 合并前已提交内容（N6-G 保护提交）

在 merge 之前，将原未提交工作拆分为 6 个提交，便于审查与回滚：

1. `da67e3e` `fix(backend): 加强三节点 MQTT 校验与字段隔离`
2. `2d97c05` `feat(frontend): 接入登录认证与三节点真实数据展示`
3. `265b9bf` `chore(firmware): 移除未采用的 ESP32-S3 遗留骨架`
4. `42184ed` `chore(config): 补充默认密钥环境变量安全提示`
5. `1176d7a` `docs: 统一 N4-N6 文档、部署说明与接口契约`
6. `dfa7532` `docs(experiments): 补充 N5-G/N5-H 与 N6-A 至 N6-F 交付报告及截图`

## 4. 冲突文件与解决方式

`origin/main` 整体引入了 Console/prototype 前端重构、登录与认证、修改密码、参考图、操作限制等改动，与功能分支的 N6-C 旧 Dashboard 前端和文档产生冲突。逐项解决如下：

| 文件 | 冲突类型 | 主分支内容 | N6 功能侧内容 | 最终处理 |
|---|---|---|---|---|
| `README.md` | 双方修改（UU） | 新前端 5174/手机访问、同源代理、离线演示说明、frontend-guide 链接等 | N6-E 三节点、REAL 语义、固件与限制说明、ESP32 历史骨架 | 手工合并：保留主分支网络/演示/前端说明与 N6-E 三节点/测试/限制；明确 ESP32-S3 遗留骨架已移除；当前前端为 Console 架构；同步 `MOCK` 仅离线演示、真实失败不回退 Mock |
| `deploy/README.md` | 双方修改（UU） | 本机裸跑/Docker、MediaMTX/HLS、网络校时、`net_check.py`、`net-setup.ps1`、`demo.ps1` | N6-E 三节点接入、组件端口、演示与验证说明 | 以合并稿重写：保留主分支 MediaMTX/HLS、网络配置、演示脚本、Docker 与 5174/手机访问；合并 N6-E 三节点真实数据、固件、验证表与限制；去除 `D:\cat\purrwatch` 等个人硬编码路径；补充 N6-G 报告链接 |
| `frontend/src/App.vue` | 双方修改（UU） | 仅 `<RouterView />`，由路由控制登录页/控制台 | 旧 Dashboard 入口 | 采用主分支版本，删除旧入口 |
| `frontend/src/router/index.js` | 双方修改（UU） | `/login` 与 Console 兜底路由、认证守卫 | 旧路由表 | 采用主分支版本，保留认证守卫 |
| `frontend/src/views/Login.vue` | 双方新增（AA） | 账号密码登录、演示账号、离线演示按钮 | N6-C 登录认证页面 | 采用主分支版本，仅将离线演示按钮文案改为「离线演示模式（MOCK，内置样例，只读）」，明确离线演示为 Mock |
| `frontend/src/api/client.js` | 双方修改（UU） | 登录/注册/me、相机/猫/事件/设备/ROI 等 API，`pw_*` 会话键 | N6-C Token、三节点 API 与禁止静默回退 Mock | 合并客户端：保留主分支认证与全部 API；新增 `getSensorNodes`/`getLatestTelemetry`/`getTelemetrySeries` 并强制携带 `node_id`；移除 Mock 导入与 `getWithFallback` 静默回退；401 清理 `pw_token`/`pw_user`/`pw_login_at`/`pw_login`/`pw_mock` 并触发跳转；兼容迁移旧键 `purrwatch_access_token`/`purrwatch_user`；网络错误抛 `NetworkError`，HTTP 错误保留 status 与 detail |
| `frontend/src/styles.css` | 主分支删除，功能侧修改（UD） | 已删除旧全局样式 | 旧页面样式修改 | 接受主分支删除，执行 `git rm` |
| `frontend/src/views/Dashboard.vue` | 主分支删除，功能侧修改（UD） | 已删除旧 Dashboard | 旧三节点展示页 | 接受主分支删除，执行 `git rm`，三节点能力迁移进 Console |

### 额外清理的旧前端文件

为避免死代码与旧路由残留，合并时移除以下已不再被引用的旧 N6-C 前端文件：

- `frontend/src/views/Environment.vue`（旧独立环境页；三节点能力已迁移到 Console 的「三节点监测」页）
- `frontend/src/api/session.js`（旧会话模块；由合并后的 `api/client.js` 替代）
- 保留主分支对 `Cats.vue`、`Devices.vue`、`Events.vue`、`Live.vue`、`Playback.vue` 的删除。

### 自动合并成功的文件

- `docs/contracts/api.md`：自动合并后同时保留主分支的修改密码、参考图读写/删除、设备限制与 `used_today`、ROI 契约，以及 N6-E 三节点 `node_id` 强制参数说明与字段映射表。
- `docs/contracts/mqtt_topics.md`：自动合并后同时保留主分支 Topic/设备说明与 N5/N6 三节点约定、字段隔离要求。
- 后端与部署主分支新增文件（`backend/tests/test_auth_password.py`、`test_device_limits_used_today.py`、`test_reference_images.py`、`deploy/net-setup.ps1`、`scripts/net_check.py` 更新等）均保留。
- N6-B 后端 MQTT 校验与字段隔离代码（`backend/app/services/ingest.py` 等）未被主分支覆盖，合并后仍在。

## 5. 前端 Console 三节点能力迁移（N6-C → 主分支架构）

以 `frontend/src/prototype/console.js` 为唯一页面驱动脚本，迁移并保留 N6-C 能力：

### 5.1 新增页面与导航

- `NAV` 新增 `sensors`（「三节点监测」）入口，图标沿用 `env`，位于首页之后。
- 新增 `renderers.sensors` 与对应 `sensor-*` 状态字段；保留主分支全部既有页面（首页、实时监控、回放与标记、事件与告警、猫档案、环境与盆重、设备与授权、阈值与 ROI、个人中心）。

### 5.2 三节点卡片语义

- 每个节点独立请求 `GET /api/sensor-nodes` 与 `GET /api/telemetry/latest?node_id=...`，不把其他节点字段混合展示。
- `env-01`（IA1）：温度 ℃ / 湿度 %RH / 光照 lux。
- `pir-01`（IS1）：仅显示 PIR 人体/热源活动状态与最近活动时间，并明确说明「PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断」。
- `smoke-01`（SF1）：显示未标定 MQ-2 原始 ADC mV 读数，明确标注「未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度」；展示后端 `smoke_alarm` 字段并注明固件不上报 `smoke_alarm`、不代表完成标定。
- `food_g` / `water_g` 在三节点语义下为 `null`，页面不伪造称重；模拟称重 `SIMULATED` 在环境与盆重页明确标注「模拟称重」，在三节点页提示其不属于真实硬件数据。
- 缺失字段统一显示 `--` 或「暂无有效遥测数据」，不把 `null` 替换为 0。
- 节点状态按 `ONLINE` / `OFFLINE` / `UNKNOWN` 展示；节点离线或最新数据更新失败时保留最后有效数据并标注 `STALE`，附「不是实时数据」说明。

### 5.3 轮询、历史与错误处理

- 使用 `utils/polling.js` 的 `createPoller`，每 5 秒 HTTP 轮询三节点列表与各节点最新遥测，避免请求重叠；离开 Console 或登出时停止轮询。
- 历史数据按设备 + 时间范围（1/6/24/72 小时）独立请求 `GET /api/telemetry/series?node_id=...&hours=...`；通过 `AbortController` 与序号丢弃过期响应。
- 历史图表使用 `utils/sensors.js::buildChartOption`，注册 `LegendComponent` / `DataZoomComponent`；PIR 图表保留 `null`，不补造 0，不包含重量系列。
- `apiGet` 支持 `AbortSignal`；网络异常抛出「网络异常，无法连接后端服务」；401 触发统一的登出/跳转登录逻辑；非 2xx 展示后端 `detail` 并提供重试。
- 真实模式加载失败时显示错误横幅与「重试」，节点级失败保留旧数据并标注 STALE，**不会静默回退 Mock**。
- `MOCK` 离线演示模式下，三节点页显示明确的 `MOCK` 标识，不生成或展示 BearPi 三节点遥测。

### 5.4 界面与模式标识

- `prototype/shell.js` 顶栏新增 `#pwModeBadge`：真实登录显示 `REAL · 真实数据`，离线演示显示 `MOCK · 离线演示`。
- `console.js` 更新数据状态提示：真实加载失败提示以「REAL 数据加载失败：」开头；离线演示提示以「MOCK 离线演示模式：」开头。
- `console.css` 新增三节点卡片、告警说明、错误横幅、图表与响应式样式。
- `views/Console.vue` 导入 `teardownConsole`，卸载时停止轮询/定时器并释放图表，避免登出后后台继续轮询。
- 登出动作清理 `pw_login`、`pw_token`、`pw_user`、`pw_login_at`、`pw_mock` 以及旧键 `purrwatch_access_token`、`purrwatch_user`，并关闭 WebSocket / 轮询。
- 环境与盆重页保留主分支图表与阈值能力，同时将食盆/水盆标注为「模拟称重」，烟感说明改为未经标定原始 ADC 的启发式阈值表述，并补充模拟称重说明。

## 6. 文档更新

- `README.md`：合并主分支的启动/手机访问/演示说明与 N6-E 三节点说明；更新前端架构描述、REAL/MOCK 语义、已知边界，并明确 ESP32-S3 遗留骨架已移除。
- `deploy/README.md`：合并主分支部署、MediaMTX/HLS、网络自检、演示脚本、Docker 说明与 N6-E 三节点接入/固件/验证/停止说明；移除个人路径，补充 N6-G 报告入口。
- `docs/frontend-guide.md`：新增三节点监测页说明、REAL/MOCK 模式说明、无静默回退说明与三节点已知边界。
- `firmware/bearpi-hm-nano2/README.md`、`docs/presentation-outline.md`：将仍声称 ESP32-S3 遗留骨架存在的过期描述改为已移除说明。
- N6-E/N6-F 等历史报告未修改，保留当时结论与测试记录；其中关于 ESP32 骨架保留的表述由本次 N6-G 决策取代。

## 7. 测试与回归结果

所有测试在后端/前端合并后的工作树上执行，后端使用隔离临时数据库与存储目录（`PURRWATCH_DB_PATH`、`PURRWATCH_STORAGE_DIR`、`PURRWATCH_MQTT_ENABLED=false`），未触碰运行数据库、存储与真实硬件。

### 7.1 后端

| 检查 | 命令 | 结果 |
|---|---|---|
| pytest | 隔离环境变量下 `python -m pytest -q`（`backend/`） | **102 passed**，1 条 Starlette/httpx 弃用警告（既有） |
| ruff check | `ruff check .` | **All checks passed** |
| ruff format | `ruff format --check .` | **120 files already formatted** |

### 7.2 前端

| 检查 | 命令 | 结果 |
|---|---|---|
| 单元测试 | `npm test`（`frontend/`，Node test runner） | **17 passed / 0 failed** |
| ESLint | `npm run lint` | 通过（0 error） |
| Prettier | `npm run format:check` | 通过（`All matched files use Prettier code style!`） |
| 生产构建 | `npm run build` | 通过（861 modules transformed；`dist/assets/index-*.js` 约 1.64 MB，存在主分支既有 chunk 体积警告） |

前端测试覆盖：

- `tests/n6c-api.test.js`：登录保存主分支兼容会话键、登录失败 401、Bearer 注入、401 清理会话并触发未授权处理、403/404/500 与网络错误显式失败、无 Mock 导入/无 `getWithFallback`、空数组响应、三节点接口强制携带 `node_id`/`hours`、退出登录、刷新恢复与旧键迁移。
- `tests/n6c-sensors.test.js`：三节点卡片映射与状态、字段映射与 null 保留、模拟称重不进入三节点卡片/摘要/图表、PIR null 保留与最近活动时间、图表配置、轮询防重叠与失败重试/停止清理。

## 8. 提交与回滚

- 合并提交：`1813972`（`chore: 合并 origin/main 并保留主分支 Console 架构与三节点真实数据能力`），父提交为 `dfa7532` 与 `bb0806d`。
- 报告提交：`docs(experiments): 补充 N6-G 主分支集成与冲突处理报告`（位于合并提交之后，仅新增本报告文件）。
- 提交信息遵循仓库 pre-commit 的 Conventional Commits 校验（仓库钩子不接受 `merge:` 类型，因此使用 `chore:` 类型，但 Git 记录为双亲合并提交）。
- 合并前的 6 个保护提交与外部备份可用于回滚或拆分审查。
- 合并后工作树在报告提交前保持干净；仅新增本报告文件。

## 9. 已知限制与后续建议

1. **浏览器端轻量 E2E 已完成**：已在隔离临时后端（`8100` + 临时 DB/存储）与临时 Vite（`5174`）环境下完成登录、三节点展示、历史/5 秒轮询、断连 STALE、离线 Mock、401 跳转与主页面回归，详见 `docs/experiments/n6-g-lightweight-e2e-report.md`；期间发现并修复 3 处前端问题（断连 STALE、进入页面重复轮询、401 卸载后渲染空引用），修复后前端单测/构建通过。
2. **真实硬件状态**：本次未触碰、未重连、未重烧任何 BearPi 板；E2E 使用人工种子遥测，未验证实板实时上报与 MediaMTX 视频流（属于运行环境限制，不是代码失败）。
3. **Mock 策略**：`MOCK` 仅用于登录页用户主动选择的只读离线演示；真实 API 的 401/403/404/500/网络错误均显式报错或保留旧数据（STALE），不会自动回退 Mock。三节点页在 `MOCK` 模式下不伪造真实遥测。
4. **传感器语义**：PIR 不用于猫识别/猫在场判断；SF1 仅展示未标定原始 ADC mV，不代表 ppm/准确浓度，固件不上报 `smoke_alarm`；三节点 `food_g`/`water_g` 为 `null`，模拟称重仅作软件演示标识 `SIMULATED`。
5. **既有风险**：Token 存于浏览器 localStorage（`pw_token`/`pw_user`/`pw_login` 等），存在 XSS 风险；生产环境需设置随机 `PURRWATCH_SECRET_KEY`；Vite 构建存在大于 500 kB 的 chunk 体积警告（需求侧未拆分，属于既有前端限制）。
6. **后续 Git 操作**：目前**未推送**新提交，也未创建 PR。建议用户确认后再执行（GitHub 网络需本机代理 `127.0.0.1:10808`）：
   - 推送前复核：`git status`、`git log --oneline origin/main..HEAD`
   - 推送命令示例：`git -c http.proxy=http://127.0.0.1:10808 push origin feat/guobiru-n4-sensor-integration`
   - 建议按现有提交历史创建 PR，PR 说明引用本报告与 N6-E/N6-F 报告；合并前由用户在浏览器完成一次人工冒烟。

## 10. PR 就绪度

- [x] 合并冲突全部解决，无残留冲突标记
- [x] ESP32-S3 遗留骨架保持删除；三块 BearPi 固件目录保留
- [x] N5/N6 历史报告与证据保留
- [x] 主分支后端新能力与测试保留
- [x] N6-B 后端字段隔离保留
- [x] N6-C 三节点、认证、REAL/MOCK 语义迁移至主分支 Console 架构
- [x] 前端 test/lint/format/build 通过
- [x] 后端 pytest/ruff check/ruff format 通过
- [x] 文档（README/deploy/frontend-guide/contracts）合并更新
- [x] 浏览器轻量 E2E 冒烟（隔离环境完成，见 `docs/experiments/n6-g-lightweight-e2e-report.md`；发现的问题已修复并复测）
- [ ] push 与 PR 创建（等待用户授权）
