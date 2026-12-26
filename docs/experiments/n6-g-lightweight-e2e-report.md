# N6-G 轻量端到端测试记录

> 日期：2026-12-26
> 分支：`feat/guobiru-n4-sensor-integration`
> 测试范围：登录跳转、三节点独立展示、历史曲线与 5 秒轮询、后端断开 STALE/不静默 Mock、主动离线演示 MOCK、401 Token 清理与跳转、主分支原有页面回归

## 1. 测试环境（隔离，不触碰真实数据与硬件）

- 使用隔离临时后端：`127.0.0.1:8100`，`PURRWATCH_DB_PATH` 指向临时目录 `C:/Users/郭/AppData/Local/Temp/opencode/n6g_e2e/test.db`，`PURRWATCH_STORAGE_DIR` 指向临时 storage，`PURRWATCH_MQTT_ENABLED=false`。
- 临时 DB 由当前合并后代码初始化 `demo / demo123456` 账号并补种三节点 `env-01`、`pir-01`、`smoke-01` 与最近 3 小时、每 5 分钟一条的隔离字段遥测（共 111 条）；仅用于本次 E2E。
- 使用临时 Vite 配置启动在 `127.0.0.1:5174`，将 `/api`、`/health`、`/ws` 代理到 `127.0.0.1:8100`；临时配置文件在测试后已删除。
- **未使用/未修改**本机运行中的 Docker 后端（`127.0.0.1:8000` 旧镜像）与真实 `data/purrwatch.db`，未连接或操作 BearPi 实板，未触发烧录/蜂鸣器/阈值变更。
- 测试环境启动前确认 `5173` 空闲，本次仅使用 `5174`；测试结束后已停止临时后端与 Vite 进程。

## 2. 测试结果汇总

| # | 测试项 | 结果 | 关键证据 |
|---|---|---|---|
| 1 | demo 账号登录与跳转 | **通过** | 登录页填写 `demo / demo123456` 后跳转 `/`，标题「首页」，顶栏用户名 `demo`，模式徽标 `REAL · 真实数据`，localStorage 存在 `pw_token`、`pw_login`、`pw_login_at`、`pw_user` |
| 2 | 三节点独立展示 | **通过** | 点击「三节点监测」后三张卡片独立展示：`env-01`（E53-IA1，温度/湿度/光照真实读数）、`pir-01`（E53-IS1，PIR 状态 + 最近活动 + 不代表猫识别声明）、`smoke-01`（E53-SF1，MQ-2 原始 ADC mV + 未标定声明 + 后端 `smoke_alarm` 暂无有效数据）；接口请求分别带 `node_id=env-01/pir-01/smoke-01`，无字段串用 |
| 3 | 历史曲线与 5 秒轮询 | **通过（修复 1 处后）** | 默认 `env-01` 最近 24 小时图表 canvas 正常渲染；切换 `smoke-01` + 1 小时，标题/元信息更新为「烟感监测设备（smoke-01）· 最近 1 小时」且请求 `/api/telemetry/series?node_id=smoke-01&hours=1`，图表正常；干净刷新后轮询批次约每 5.0 秒一次（每次 1 个 `/api/sensor-nodes` + 3 个独立 `latest?node_id=`），刷新时间更新 |
| 4 | 后端断开旧数据 + STALE + 不静默 Mock | **通过（修复 1 处后）** | 停止临时后端后，下一次轮询失败，页面显示 `REAL 数据加载失败` + 「重试」，三张卡片保留最后一次有效数据和采样时间，出现 `STALE` 标签与「不是实时数据」说明；顶部仍为 `REAL · 真实数据`，`pw_mock` 为空，未切换 Mock；期间节点因超过离线判定也显示 `OFFLINE · STALE` |
| 5 | 主动离线演示明确 MOCK | **通过** | 清空会话回登录页，点击「离线演示模式（MOCK，内置样例，只读）」后跳转控制台：顶部徽标 `MOCK · 离线演示`，数据提示条以 `MOCK 离线演示模式` 开头，`pw_login.mode=mock`；进入三节点监测页显示 `MOCK` 标识与「不生成或展示 BearPi 三节点遥测」说明，无三节点卡片、无伪造遥测 |
| 6 | 401 Token 清理并跳转登录页 | **通过（修复 1 处后）** | 登录后进入三节点页，将 `pw_login` 与 `pw_token` 改为无效 Token 并点击「立即刷新」：接口返回 401，自动跳转 `/login`；localStorage/sessionStorage 会话键全部清空（`pw_token`/`pw_login`/`pw_user`/`pw_login_at`/`pw_mock`），跳转后 6 秒内不再产生三节点轮询请求；修复后通过 `error`/`unhandledrejection` 监听确认 401 流程无未捕获运行时异常 |
| 7 | 主分支原有功能回归 | **通过** | 依次打开首页、实时监控、回放与标记、事件与告警、猫档案、环境与盆重、设备与授权、阈值与 ROI、个人中心：全部正常渲染，无 `.err-bar` 页面渲染错误；首页统计/系统健康、实时监控离线占位、回放时间轴、告警列表与已读按钮、猫档案、环境页模拟称重/未标定烟感说明、设备列表与操作限制、阈值与 ROI 表单、个人中心账号与密码区均可见 |

## 3. 测试中发现并修复的问题

| 问题 | 现象 | 修复 | 修复后复测 |
|---|---|---|---|
| 全局后端断开时在线节点未标 `STALE` | `loadSensors` 首请求 `/api/sensor-nodes` 失败时只设置全局 `sensorError`，卡片 `stale` 仅依据节点级错误/状态，导致在线节点在保留旧数据时没有 `STALE` 标签 | `sensorCardsHtml` 中 `stale` 增加 `Boolean(state.sensorError)` 判断 | 断开后端后保留旧数据并出现 `STALE`；恢复后 `sensorError` 清空、`STALE` 消失 |
| 首次进入三节点页产生重复请求 | 导航/启动逻辑同时调用 `ensureSensorPoller()`（立即执行一轮）与 `loadSensors()`，首屏出现两批并发 `/api/sensor-nodes` 与节点最新遥测请求 | 复用 poller：`ensureSensorPoller()` 后仅在 `!isInFlight()` 时调用 `sensorPoller.refresh()`，移除显式重复 `loadSensors()` | 干净刷新后每次轮询仅 1 批请求（1 个节点列表 + 3 个节点 latest），约 5 秒周期稳定 |
| 401 跳转登录后异步收尾报 DOM 空引用 | `loadSensorSeries` 在 401 跳转、Console 外壳卸载后仍执行 `renderPage()`，`$('#pageTitle').textContent` 对 `null` 抛 `TypeError` | `renderPage()` 开头检查 `#pageTitle`/`#pageArea` 是否存在，外壳已卸载时直接返回 | 重新执行 401 流程无未捕获异常；登出后轮询停止且会话键清空 |

修复仅涉及 `frontend/src/prototype/console.js`，不改变接口契约、固件、阈值或数据库结构。

## 4. 修复后回归命令与结果

在修复后的工作树上执行：

- `npm test`：**17 passed / 0 failed**
- `npm run lint`：通过（0 error）
- `npm run format:check`：通过
- `npm run build`：通过（861 modules transformed；仅主分支既有的大 chunk 体积警告）

## 5. 说明与限制

- 本次测试使用隔离临时 DB 与人工种子遥测验证前端交互；真实 BearPi 硬件与 MediaMTX 摄像头仍未接入本次临时环境，因此实时监控页显示离线占位、告警页出现节点/摄像头离线告警，属于环境预期而非前端回归。
- 浏览器控制台仍会记录开发环境预期的资源错误：`/favicon.ico` 404、测试用无效 Token 的 401 响应、离线后端时的代理 500；未发现页面级渲染错误或未捕获 JS 异常。
- 测试用临时服务已停止，临时 Vite 配置已移除；未触碰真实运行数据库与硬件，未执行 push 或 PR 操作。
