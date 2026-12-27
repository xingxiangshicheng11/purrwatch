# N6-C 前端真实数据接入与三节点展示报告

## 最终状态

**`N6_C_READY_WITH_LIMITATIONS`**

核心结论：登录认证、Token 注入与 401 处理已接入；前端已移除静默 Mock fallback，所有页面默认使用真实 API；三块 BearPi 节点（`env-01`、`pir-01`、`smoke-01`）已按节点独立展示在线状态、最新数据及历史曲线；模拟称重已从三节点页面隐藏并明确说明；HTTP 轮询、异常提示、重试和节点级容错已实现并通过单元测试与浏览器验证。

当前真实 demo 环境中三块节点均为离线状态，因此浏览器真实验证覆盖了离线状态与旧数据保留；在线状态渲染由单元测试覆盖，实时在线状态的实际联调留待 N6-D 设备恢复后验证。本阶段未修改固件、MQTT Topic、烟雾阈值、蜂鸣器驱动、数据库结构或后端业务；未清理/重建数据库；未执行 Git 写操作。

---

## 1. Git 执行前状态

### 1.1 分支与提交

- 当前分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`（`docs: 记录 SF1 蜂鸣器实板测试结果`）
- upstream：`origin/feat/guobiru-n4-sensor-integration`
- ahead/behind：`0/0`
- `git diff --check`：`RC=0`

最近 10 条提交：

```text
1f47584 (HEAD -> feat/guobiru-n4-sensor-integration, origin/feat/guobiru-n4-sensor-integration) docs: 记录 SF1 蜂鸣器实板测试结果
612d3c6 test(firmware): 添加 SF1 蜂鸣器安全测试
02e0424 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b docs: 补充 N5 多板型网络交付文档
c20b9d5 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c feat(firmware): 完成 N4 多板型传感器集成
6b7ab13 feat(backend): 接入烟感异常告警与回放自动标记 (#30)
69da78e Merge pull request #24 from xingxiangshicheng11/feat/guobiru-is1-sensors
070fb33 feat(backend): 接入烟感异常告警与回放自动标记
9ab3234 feat(backend): 第一版范围调整为只识别猫 (#28)
```

### 1.2 执行前工作区状态

- staged：无
- unstaged（N6-B 后端改动，非 N6-C 新改动）：
  - `backend/app/mqtt_client.py`
  - `backend/app/services/ingest.py`
- untracked：
  - `backend/tests/test_n6_sensor_pipeline.py`（N6-B 新增测试）
  - `docs/experiments/n5-g-git-delivery-report.md`
  - `docs/experiments/n5-h-git-delivery-report.md`
  - `docs/experiments/n6-a-integration-audit-report.md`
  - `docs/experiments/n6-b-backend-validation-report.md`

上述文件均按基线识别保留；N6-B 后端改动未被当作 N6-C 前端改动。原有未跟踪报告未被删除、覆盖或提交。

### 1.3 执行后工作区状态

- 本阶段修改/新增文件见第 14 节。
- 仍未执行 `git add`、`commit`、`push`、`reset`、`rebase`、`merge`、`stash`、`clean`。
- 最终 `git diff --check`：`RC=0`。

---

## 2. 前端原有问题（C1 只读审查）

审查 `frontend/src` 后确认：

1. `frontend/src/api/client.js` 没有登录、Token 存储和 `Authorization` 注入逻辑；受保护接口在未认证时返回 401。
2. `getWithFallback()` 对任意请求异常直接返回 `frontend/src/mock/data.js` 的克隆，导致 401、403、404、500 和网络错误都被静默伪装成正常数据。
3. `Dashboard` 和 `Environment` 调用 `/api/telemetry/latest`、`/api/telemetry/series?hours=24` 时未传 `node_id`，会取全局最新/混合多节点数据。
4. 前端没有调用 `/api/sensor-nodes`，没有展示节点在线状态和最近上报时间。
5. 页面没有展示光照、PIR 活动；烟感读数缺少未标定 ADC 声明。
6. `food_g`/`water_g` 在 Dashboard 和 Environment 中作为真实重量卡片、趋势图展示，实际来自 mock 模拟值。
7. 没有 HTTP 轮询、组件卸载清理、请求重叠保护或节点级容错；页面加载也没有统一的错误/空状态。
8. 路由没有登录页和认证守卫；刷新后无登录恢复机制。

---

## 3. 认证方案和 Token 流程

### 3.1 复用后端现有认证接口

未新增重复认证体系。后端现有接口：

- `POST /api/auth/login`
  - 请求：`{ "username": "...", "password": "..." }`
  - 成功响应：`{ "access_token": "...", "token_type": "bearer", "user": { "id", "username", "role", "created_ts_ms" } }`
  - 失败：`401 {"detail": "invalid username or password"}`
- `GET /api/auth/me`
  - 请求头：`Authorization: Bearer <access_token>`
  - 用于认证有效性校验。
- Token 有效期由后端 `PURRWATCH_TOKEN_TTL_S` 控制，默认 7 天；过期或签名无效时受保护接口返回 401。

### 3.2 前端登录与 Token 流程

新增 `frontend/src/api/session.js`：

- 使用 `localStorage` 保存 Token（键 `purrwatch_access_token`）和用户摘要（键 `purrwatch_user`）；刷新页面后模块初始化自动恢复登录状态。
- Token 只注入请求头，不写入源码、不打印日志、不写入 Mock 文件。
- 退出登录只清理本地会话并跳转 `/login`；后端没有独立 logout/revocation 接口，本阶段未新增。
- 安全说明：`localStorage` 方案存在 XSS 读取 Token 风险；后端当前没有 HttpOnly Cookie/Refresh Token 机制。已在报告第 15 节列为已知限制。

新增 `frontend/src/views/Login.vue`：

- 用户名/密码表单、提交加载状态、错误提示。
- 登录成功后保存 Token 与用户信息，并支持 `redirect` 查询参数回跳原页面。
- 401 显示“用户名或密码错误”；网络异常显示连接失败提示。
- 失效回跳时显示“登录状态已失效，请重新登录”。

认证守卫与 401 处理：

- `frontend/src/router/index.js` 增加 `/login` 路由和全局前置守卫：未登录访问受保护路由跳转 `/login?redirect=...`；已登录访问 `/login` 跳转首页。
- `frontend/src/api/client.js` 收到 401 时调用 `clearSession()` 并派发 `purrwatch:unauthorized` 事件；路由监听该事件跳转登录页并携带 `reason=expired`。
- 403/404/500/网络错误保留为 `ApiError`，由页面展示真实错误状态，不转换为 Mock。

---

## 4. Mock fallback 修复说明

修改 `frontend/src/api/client.js`：

- 删除 `import * as mock from '../mock/data'` 与 `getWithFallback()`。
- 所有页面 API 封装默认走真实 `request()`。
- 请求结果分类：
  - 2xx：返回真实 JSON（空数组保持空数组）。
  - 401：清理会话并触发未授权跳转，抛出 `ApiError`。
  - 403/404/422/500：抛出带状态码、错误码和 detail 的 `ApiError`。
  - 网络失败：抛出 `status=0, code=NETWORK` 的 `ApiError`。
- 新增 `api.dataSource = 'REAL'`，页面统一显示“数据来源：真实硬件 REAL”标签。
- 保留原 `frontend/src/mock/data.js` 文件未删除，但已没有任何 `src` 模块导入它；Mock 不再进入真实数据页面。后续如恢复演示模式，必须显式标识 `MOCK` 并与 `REAL` 隔离。

---

## 5. 三节点展示效果

### 5.1 节点列表与在线状态

`Dashboard.vue` 通过 `GET /api/sensor-nodes` 获取节点列表，经 `buildSensorCards()` 只保留三块 BearPi 节点：

| 显示设备 | Node ID | 板型 | 传感器说明 |
|---|---|---|---|
| 环境监测设备（或后端返回名称） | `env-01` | E53-IA1 | 温度、相对湿度、光照 |
| IS1 PIR 活动节点 | `pir-01` | E53-IS1 | PIR 人体/热源活动（非猫识别） |
| SF1 MQ-2 电压节点 | `smoke-01` | E53-SF1 | MQ-2 原始 ADC mV |

- 名称优先使用 `/api/sensor-nodes` 返回的 `name`，无名称时使用 `SENSOR_NODE_DEFS` 默认名；当前真实 API 返回的名称分别为 `环境监测设备`、`IS1 PIR 活动节点`、`SF1 MQ-2 电压节点`。
- 后端 `/api/sensor-nodes` 仍会返回旧的 `bowls-01` 节点；前端在三节点页面中过滤掉非 `env-01`/`pir-01`/`smoke-01` 节点，避免旧称重节点混入 BearPi 展示。
- 在线/离线标签完全来自 API `online` 字段，不写死；当前真实环境三节点均为离线，页面显示“离线”并说明：

  > 节点离线：以下保留最后一次有效数据，不是实时数据；最近上报时间 ...

- 每个节点卡片固定展示：设备名、Node ID、板型、在线状态、最近上报时间、数据来源 `真实硬件 REAL`、数据采样时间。

### 5.2 IA1 环境监测（`env-01`）

- 只调用 `latest?node_id=env-01` 与 `series?node_id=env-01&hours=...`。
- 展示温度 ℃、相对湿度 %RH、光照 lx。
- 字段为 `null`/缺失时显示 `--`，不补造默认值，不用 0 替代。
- 真实 API 实测最新值：`temp_c=26.04`、`humidity=42.16`、`illuminance=653.3`；页面显示为 `26 ℃`、`42.2 %RH`、`653.3 lx`（保留 1 位小数）。
- 历史曲线含温度、相对湿度、光照三条系列；光照使用独立右侧 y 轴。

### 5.3 IS1 活动监测（`pir-01`）

- 只调用 `latest?node_id=pir-01` 与 `series?node_id=pir-01&hours=...`。
- 状态文案严格区分：
  - `true`：`检测到人体/热源活动`
  - `false`：`未检测到人体/热源活动`
  - `null`：`暂无有效数据`
- 显示“最近活动时间”：仅在当前页面会话实际观察到 `pir_motion=true` 时记录其采样时间；未观察到时显示“本次页面会话尚未检测到活动”，不伪造历史活动时间。
- 明确提示：“PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断。”未出现“猫在场/猫离开/猫活动识别”等文案。
- 真实 API 当前最新值：`pir_motion=false`。

### 5.4 SF1 烟感监测（`smoke-01`）

- 只调用 `latest?node_id=smoke-01` 与 `series?node_id=smoke-01&hours=...`。
- 展示“MQ-2 原始 ADC”数值与单位 `mV`；真实 API 当前最新值 `61.0 mV`。
- 页面显式展示：

  > **未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。**

- 不进行 mV→ppm 换算，不显示浓度数字，不根据前端数值生成报警状态，不触发蜂鸣器。
- `smoke_alarm` 仅按后端真实字段展示：当前 API 返回 `null`，页面显示“暂无有效数据（不代表已完成传感器标定）”；若后端返回 `true/false`，显示“现有后端规则：告警/未告警”，并注明不代表传感器标定。
- 历史图表系列名仅 `MQ-2 原始 ADC(mV)`。

---

## 6. API 字段映射

### 6.1 节点列表 `GET /api/sensor-nodes`

| 字段 | 类型 | 前端用途 |
|---|---|---|
| `node_id` | string | 节点身份与查询参数 |
| `name` | string/null | 设备名称（无值时回退默认名） |
| `location` | string/null | 未在 N6-C 卡片中展示 |
| `online` | boolean | 在线/离线标签、离线旧数据提示 |
| `last_seen_ts_ms` | int/null | 最近上报时间 |
| `sampling_mode` | string | 保留字段 |
| `updated_ts_ms` | int | 保留字段 |

### 6.2 最新遥测与历史遥测 `TelemetryOut`

- `GET /api/telemetry/latest?node_id=<id>`
- `GET /api/telemetry/series?node_id=<id>&hours=<1..720>`

| 字段 | 类型 | 页面映射 |
|---|---|---|
| `id` | int | 未展示 |
| `node_id` | string | 校验归属节点 |
| `ts_ms` | int | 采样时间/数据更新时间 |
| `temp_c` | float/null | 仅 `env-01` 温度 ℃ |
| `humidity` | float/null | 仅 `env-01` 相对湿度 %RH |
| `illuminance` | float/null | 仅 `env-01` 光照 lx |
| `pir_motion` | bool/null | 仅 `pir-01` 人体/热源活动状态 |
| `smoke_mv` | float/null | 仅 `smoke-01` 原始 ADC mV |
| `smoke_alarm` | bool/null | 仅按后端字段展示，不前端推断 |
| `food_g` | float/null | 三节点不展示；真实 API 均为 null |
| `water_g` | float/null | 三节点不展示；真实 API 均为 null |
| `sampling_mode` | string | 未展示 |

所有节点请求均强制要求 `node_id`，缺失时在 `api.getLatestTelemetry` / `api.getTelemetrySeries` 层抛出 `VALIDATION` 错误，避免再次退化为全局最新/混合数据。

---

## 7. 历史数据查询实现

`frontend/src/views/Environment.vue` 已重写为三节点历史页面（导航名“三节点历史”）：

- 设备选择：`env-01`、`pir-01`、`smoke-01`（选项名称/板型来自节点定义，数据点来自真实 API）。
- 时间范围：`1 / 6 / 24 / 72` 小时，均在 N6-B 后端支持的 `1..720` 范围内。
- 每个节点独立请求：

```text
GET /api/telemetry/latest?node_id=<selected>
GET /api/telemetry/series?node_id=<selected>&hours=<hours>
GET /api/sensor-nodes
```

- 切换节点或时间范围时：
  - 使用 `AbortController` 取消上一个未完成请求；
  - 请求序号校验防止过期响应覆盖新查询；
  - 参数变化时清空旧节点缓存，避免不同节点数据串显；
  - 同节点/同范围查询失败时保留上次成功结果，并明确标记缓存和采样时间。
- 图表使用 ECharts：
  - `env-01`：温度/相对湿度/光照，三系列 + 双 y 轴，缺失值为 `null` 并 `connectNulls:false`；
  - `pir-01`：0/1 阶梯图，`null` 保持为空，不补造 0；
  - `smoke-01`：仅原始 ADC mV，不生成 ppm 或报警推断；
  - 记录数 >60 时启用 dataZoom；不包含任何食盆/水盆重量系列。
- 真实 API 实测：
  - `env-01` 24h 返回 3824 条、1h 返回 0 条（旧数据超出 1h 窗口），页面 1h 显示真实空状态“所选时间范围暂无历史数据。”，最新卡片仍保留旧数据并标记离线；
  - `pir-01` 24h 返回 4076 条、1h 返回 0 条；
  - `smoke-01` 24h 返回 4997 条、1h 返回 943 条；页面 24h 图表正常渲染，显示未标定声明。
- 历史刷新为：用户切换节点/时间范围或点击“刷新历史”时请求，不做后台高频轮询。

---

## 8. HTTP 轮询方案和刷新间隔

- 新增 `frontend/src/utils/polling.js`：`createPoller({ task, intervalMs, onError })`。
- 首页三节点数据：
  - 每 **5000 ms** 请求一次 `/api/sensor-nodes`，再对筛选出的三个 BearPi 节点分别请求 `/api/telemetry/latest?node_id=...`；
  - 即每 5 秒 1 次节点列表 + 3 次 latest 请求；符合任务建议“设备列表 5–10 秒、最新遥测 3–5 秒”范围。
- 防止请求重叠：`inFlight` 标志保证上一轮未完成时不启动下一轮。
- 卸载清理：`onBeforeUnmount` 调用 `sensorPoller.stop()` 清除定时器并 abort 当前请求。
- 页面切换：路由切换组件卸载后轮询停止；`AbortController` 同时取消已发出的 fetch。
- 网络失败：
  - 不覆盖最后一次有效节点/最新数据；
  - 不切换 Mock；
  - 显示错误横幅、重试按钮和“以下为上次有效数据”提示；
  - poller 在失败后仍按间隔自动重试；恢复网络后下一次请求自动更新。
- 页面显示“最近刷新时间”和“数据采样时间”；节点离线或请求失败时明确不将旧数据称为实时数据。

---

## 9. 异常状态处理

### 9.1 覆盖的状态

- **未登录访问**：路由守卫跳转 `/login?redirect=...`，不展示 Mock 数据。
- **登录失败**：显示“用户名或密码错误”，不写入 Token。
- **Token 过期/无效**：API 401 清理本地会话，跳转 `/login?reason=expired` 并显示“登录状态已失效，请重新登录。”。
- **退出登录**：清理 Token 与用户信息，回登录页；再次直接访问受保护路径被重定向登录。
- **网络断开/后端不可用**：Dashboard/Environment 显示错误横幅与重试；保留上次有效数据并标注；不出现 Mock 数值。
- **单节点失败**：Dashboard 某一节点请求失败时仅该卡片显示错误，其他节点正常展示，失败节点保留上次有效数据。
- **节点离线**：保留最后一次有效数据，显示离线标签、最近上报时间及“不是实时数据”提示。
- **节点在线但无数据**：卡片显示“暂无有效遥测数据”；History 页面显示“该节点暂无有效遥测数据”及空图表提示。
- **字段为 null**：显示 `--` 或“暂无有效数据”，不以 0 替代。
- **历史查询失败**：显示错误横幅、重试按钮与缓存提示，不破坏当前页面布局。
- **多节点同时更新**：每节点独立请求/更新状态，单节点失败不影响整体渲染。

## 10. 浏览器验证结果（本机 Windows 11 桌面 Chromium）

验证环境：前端 Vite 开发服务 `http://127.0.0.1:5173`（代理 `/api` 到重建后的 `http://127.0.0.1:8000`），真实 demo 账号登录；报告不记录账号密码与 Token。

| 验证项 | 结果 |
|---|---|
| 未登录访问 `/` | 跳转 `/login?redirect=/`，显示登录表单 |
| 错误密码登录 | 显示“用户名或密码错误”，localStorage 无 Token/用户 |
| 正确登录 | 跳转首页，保存 Token/用户，导航显示“真实数据模式 REAL”和用户名 |
| 页面刷新/新标签恢复登录 | 仍保持登录并加载三节点真实数据 |
| 三节点列表 | 仅显示 `env-01`、`pir-01`、`smoke-01` 三张卡片，不显示 `bowls-01`；真实 API 当前均为离线 |
| 节点字段展示 | IA1 显示 26 ℃/42.2 %RH/653.3 lx；IS1 显示“未检测到人体/热源活动”及非猫识别说明；SF1 显示 61 mV 与未标定 ADC 声明 |
| 模拟重量 | 页面无 `food_g`/`water_g` 数值或重量图表；显示“食盆/水盆重量为软件模拟数据（非真实硬件称重），本页不展示模拟重量……” |
| HTTP 轮询 | 首页 5 秒周期观察到重复的 `sensor-nodes` + 三个 `latest?node_id=` 请求；不请求 `bowls-01` |
| 单节点失败注入（仅 `pir-01` latest 临时失败） | PIR 卡片显示更新失败并保留旧值；env/smoke 卡片正常；恢复后重试清除错误 |
| 全量 `/api` 网络失败注入 | 首页显示网络异常横幅、重试按钮；三张旧卡片保留；无 Mock 数据/`bowls-01` 文本；恢复后重试成功 |
| 无效 Token + 刷新 | 401 后跳转 `/login?redirect=/&reason=expired`，显示“登录状态已失效，请重新登录”，localStorage 已清空 |
| 退出登录 | 清除 Token/用户并返回 `/login`；未登录直接访问 `/` 再次被守卫重定向 |
| 历史页面默认 `env-01` 24h | 独立请求 `node_id=env-01&hours=24`；显示三指标和 ECharts 曲线；无重量图表 |
| 历史切换 `pir-01` | 独立请求 `node_id=pir-01&hours=24`；显示 PIR 活动状态/非猫识别提示/阶梯图 |
| 历史切换 `smoke-01` | 独立请求 `node_id=smoke-01&hours=24`；显示 4997 条记录、原始 ADC mV 曲线与未标定声明；无 ppm 数字 |
| 历史 1h 空窗口 | `env-01`/`pir-01` 返回 0 条时显示“所选时间范围暂无历史数据。”，同时保留最新卡片并标记离线 |
| 历史查询失败注入 | 显示网络错误横幅、重试与缓存提示；恢复后重试清除错误 |
| 浏览器控制台 | 仅出现静态 `favicon.ico` 404；无 Vue 运行时异常或未处理 Promise 错误（临时注入的网络失败按预期触发请求失败） |

截图（不含 Token/密码）：

- 首页三节点卡片：`docs/experiments/assets/n6-c-dashboard.png`
- 三节点历史（SF1 烟感与未标定声明）：`docs/experiments/assets/n6-c-history-smoke.png`

---

## 11. 模拟称重处理

- 首页原“食盆重量 / 水盆重量”mock 卡片已移除；Environment 原“食盆 / 水盆重量趋势”图已移除。
- 三节点卡片不展示 `food_g`/`water_g` 字段；真实 API 返回的 `food_g`/`water_g` 均为 `null`。
- 两个页面底部明确展示：

  > 食盆/水盆重量为软件模拟数据（非真实硬件称重），本页不展示模拟重量，也不触发真实低重量告警。

- 未新增任何模拟重量数据，未触发低重量告警；原 `mock/data.js` 未再被业务代码引用。

---

## 12. Docker 后端版本及验证结果

### 12.1 构建与重启过程

- Compose：`deploy/docker-compose.yml`，backend 构建上下文为 `../backend`，镜像名 `deploy-backend`，容器 `purrwatch-backend`，数据库仍挂载 `../data:/app/data`。
- 执行前运行镜像为旧 `deploy-backend:latest`（image ID `b78ea8f5f1e7`）。
- 尝试 `docker compose -f deploy/docker-compose.yml build backend` 时，Docker Hub 元数据拉取超时（`python:3.13-slim` 外部 registry 连接失败），因此未从远端重新拉基础镜像。
- 为完成授权范围内的重建且不改数据库：
  1. 将本地已有 `deploy-backend:latest` 标记为临时本地基础镜像 `purrwatch-backend-base:n6c`；
  2. 使用临时 stdin Dockerfile `FROM purrwatch-backend-base:n6c` + `COPY app ./app`，以当前 `backend` 构建上下文生成包含 N6-B 修复的新 `deploy-backend:latest`（镜像 manifest digest `sha256:f5f1b8dd398de54cf01d5a5701bf1306186ce5968e54cd2cb481761f203d18f4`）；
  3. 执行 `docker compose -f deploy/docker-compose.yml up -d --no-deps --no-build --force-recreate backend` 重建并启动容器。
- 未修改 `backend/Dockerfile`、`requirements.txt` 或数据库结构。

### 12.2 容器内容与健康验证

- 容器内代码已确认包含 N6-B 新增函数：
  - `/app/backend/app/mqtt_client.py::_sensor_topic_node`
  - `/app/backend/app/services/ingest.py::_allowed_sensor_fields`
- `GET /health` 返回 `200 {"status":"ok","service":"PurrWatch","version":"0.1.0"}`。
- Mosquitto 日志显示 `purrwatch-backend` 于容器重建后重新连接 `1883`；重建后 backend 日志无 error/traceback；MQTT 入库链路无异常日志。
- 容器当前运行状态 `Up`（无独立 healthcheck 配置，HTTP `/health` 已验证）。

### 12.3 真实 demo 数据库观察

- 未清空、未重建、未删除用户/节点、未修改结构。
- 后台启动流程（`init_db`/`seed_demo_data` 等既有启动逻辑）在重启后可能产生正常写入，数据库文件 SHA-256 从 N6-B 读取时的 `c42615...` 变为 `ff4b56...`；未执行任何清库/建库脚本。
- 只读核对：节点 `bowls-01`、`env-01`、`pir-01`、`smoke-01` 均保留，`owner_id=1`；读数条数 `env-01=4421`、`pir-01=4076`、`smoke-01=4997`；烟雾相关告警 0 条；当前节点状态均 offline。

### 12.4 真实 API 联调摘要

不包含 Token/密码。

| 接口 | 结果 |
|---|---|
| `POST /api/auth/login` | 200，`token_type=bearer`，`user.username=demo` |
| `GET /api/auth/me` | 200，`username=demo`，`role=user` |
| `GET /api/sensor-nodes` | 200，返回 `bowls-01`、`env-01`、`pir-01`、`smoke-01`，四节点当前离线；前端只保留三块 BearPi 节点 |
| `GET /api/telemetry/latest?node_id=env-01` | 200，`temp_c=26.04, humidity=42.16, illuminance=653.3`，其余字段 null |
| `GET /api/telemetry/latest?node_id=pir-01` | 200，`pir_motion=false`，其余字段 null |
| `GET /api/telemetry/latest?node_id=smoke-01` | 200，`smoke_mv=61.0, smoke_alarm=null`，其余字段 null |
| `GET /api/telemetry/series?node_id=env-01&hours=24` | 200，3824 条 |
| `GET /api/telemetry/series?node_id=pir-01&hours=24` | 200，4076 条 |
| `GET /api/telemetry/series?node_id=smoke-01&hours=24` | 200，4997 条 |
| `GET /api/telemetry/series?node_id=env-01&hours=1` | 200，0 条（真实空窗口） |
| 未携带 Token 请求 `/api/sensor-nodes` | 401 `not authenticated` |

---

## 13. 测试数量、通过数和失败数

| 范围 | 数量 | 通过 | 失败 | 跳过 | 备注 |
|---|---:|---:|---:|---:|---|
| 前端测试 `npm test`（`tests/n6c-api.test.js` + `tests/n6c-sensors.test.js`） | 16 | 16 | 0 | 0 | 使用 Node 内置测试运行器，无新增运行时依赖 |
| 后端回归 `pytest`（N6-B 测试套件，隔离临时库） | 97 | 97 | 0 | 0 | 无回归 |
| 前端 ESLint `npm run lint` | - | 通过 | 0 | - | 0 error |
| 前端 Prettier `npm run format:check` | - | 通过 | 0 | - | 全部匹配 |
| 前端生产构建 `npm run build` | - | 通过 | 0 | - | Vite 构建成功 |

前端测试覆盖：

- 登录成功、登录失败；
- Token 保存与刷新恢复；
- Authorization Bearer 注入；
- 401 清理会话与未授权事件；
- 403/404/500 与网络错误不静默回退 Mock；
- 空数组真实空结果；
- 历史查询强制携带 `node_id` 与 `hours`；
- 三节点列表板型/在线状态/真实来源映射；
- 三节点字段映射与 null 不替换为 0；
- 离线状态、PIR 状态文案、SF1 未标定声明；
- 模拟重量不进入卡片/摘要/图表；
- PIR 图表 null 保留、最近活动时间逻辑；
- 轮询启动、防重叠、停止、失败后自动重试与恢复；
- 存在过滤 `bowls-01` 的断言。

构建警告：Vite 提示主 bundle 超过 500 kB（约 2.02 MB，含 ECharts/Vant），为既有依赖体积警告，非构建失败；本地页面可正常加载。未引入新运行时依赖。

---

## 14. 修改文件清单

### 14.1 N6-C 新增

- `frontend/src/api/session.js`：Token/用户本地会话存储与响应式状态。
- `frontend/src/utils/sensors.js`：三节点定义、过滤、字段格式化、PIR/SF1 语义、图表配置、模拟重量提示。
- `frontend/src/utils/polling.js`：可停止、防重叠、自动重试的 HTTP 轮询器。
- `frontend/src/views/Login.vue`：登录页。
- `frontend/tests/n6c-api.test.js`：API/认证/错误处理测试。
- `frontend/tests/n6c-sensors.test.js`：三节点映射/字段/图表/轮询测试。
- `docs/experiments/n6-c-frontend-integration-report.md`：本报告。
- `docs/experiments/assets/n6-c-dashboard.png`
- `docs/experiments/assets/n6-c-history-smoke.png`

### 14.2 N6-C 修改

- `frontend/src/api/client.js`：移除 Mock fallback；新增认证、统一错误、节点/遥测接口封装、`dataSource='REAL'`。
- `frontend/src/router/index.js`：登录路由、认证守卫、401 全局回登录。
- `frontend/src/App.vue`：登录页隐藏导航、真实模式/用户信息、退出登录、导航文案更新。
- `frontend/src/views/Dashboard.vue`：三节点卡片、真实数据、PIR/IA1/SF1 展示、5s 轮询、错误/离线/重试、移除模拟重量、概览错误处理。
- `frontend/src/views/Environment.vue`：三节点独立历史查询、时间范围选择、按板型 ECharts、空状态/错误重试、移除重量图。
- `frontend/src/styles.css`：登录页、三节点卡片、告警/提示/离线/免责声明等样式。
- `frontend/package.json`：新增 `test` 脚本，`lint` 覆盖 `tests`。

### 14.3 既有但非 N6-C 新改动（保留）

- `backend/app/mqtt_client.py`（N6-B）
- `backend/app/services/ingest.py`（N6-B）
- `backend/tests/test_n6_sensor_pipeline.py`（N6-B）
- 原有未跟踪报告（N5-G、N5-H、N6-A、N6-B）均未改动。

### 14.4 未修改

- 固件全部文件；
- MQTT Topic 与固件消息协议；
- 烟雾阈值；
- 蜂鸣器 PWM 驱动；
- 数据库结构/迁移；
- 后端业务接口与前端之外的业务逻辑；
- `frontend/src/mock/data.js` 内容（仅不再引用）。

---

## 15. 剩余问题与已知限制

1. **真实节点当前均离线**：浏览器真实验证展示了离线、旧数据保留和最近上报时间；在线状态渲染由单元测试覆盖，尚未在真实在线数据下完成浏览器联调。需 N6-D 在设备恢复/联网后验证实时在线变化。
2. **Token 存储与安全**：Token 存在 `localStorage`，存在 XSS 读取风险；当前无 HttpOnly Cookie、Refresh Token 或服务端登出/吊销接口。不得将 Token 写入源码/日志/Mock。
3. **其他旧页面未统一改造**：Login、Dashboard、Environment 已完成真实认证/错误/轮询/空状态改造；Live、Playback、Events、Cats、Devices 仅因 API 客户端改造自动使用真实认证并移除 Mock fallback，未逐一增加与三节点页面同等粒度的网络异常重试 UI（本阶段范围聚焦三节点接入）。
4. **Mock 文件仍存在**：`frontend/src/mock/data.js` 保留但无业务引用；后续若启用演示模式，必须显式标注 `MOCK` 并与 `REAL` 页面隔离。
5. **无 WebSocket 遥测推送**：按基线使用 HTTP 轮询；Dashboard 每 5 秒刷新，Environment 仅用户切换/刷新时查询。
6. **历史数据量较大**：24h 曲线约 4k–5k 点（1 Hz 采样），当前本机渲染正常；更长范围未来可考虑后端降采样/聚合，但本阶段未补造或丢弃数据。
7. **构建体积**：Vite 主 bundle >500 kB 警告；本地运行流畅，后续可做路由级代码分割。
8. **Docker 镜像重建依赖**：本机外网拉取 `python:3.13-slim` 元数据失败，本次采用本地基础镜像叠加当前 `backend/app` 源码方式重建；当前容器已包含 N6-B 修复并通过接口验证。未来标准 `docker compose build` 仍需要可用的镜像仓库网络或本地基础镜像缓存。
9. **真实库启动写入**：容器重建启动时既有启动流程导致 demo 数据库文件哈希发生变化，但节点、读数数量、用户归属和烟感告警保持正常，未执行清库/删数据/结构修改。
10. **静态 favicon 404**：浏览器控制台仅有 `favicon.ico` 缺失 404，无应用运行时错误。

---

## 16. 是否具备进入 N6-D 的条件

**具备进入 N6-D 的条件。**

### 已可靠完成

- 后端已重建并包含 N6-B 身份校验、缺失节点拒绝、字段白名单、时间戳/乱序保护等修复；容器健康、真实 API 认证/查询通过。
- 前端登录、Token 注入、刷新恢复、退出、401 失效回跳、Mock fallback 移除完成。
- 三节点真实设备卡片、在线/离线状态、最近上报、板型、真实来源标识完成。
- IA1 温度/湿度/光照、IS1 PIR 非猫识别语义、SF1 原始 ADC mV 与未标定声明完成。
- 按节点独立历史查询、时间范围、空状态与 ECharts 曲线完成。
- 5 秒防重叠 HTTP 轮询、失败保留旧数据、自动重试、卸载清理完成。
- 模拟称重已隐藏并明确标识，未进入真实节点卡片/图表。
- 前端 16 项测试、后端 97 项回归、ESLint、Prettier、生产构建全部通过；浏览器验证通过。

### N6-D 建议重点

1. 在设备恢复/联网后验证真实在线/离线切换、LWT 离线与恢复、页面轮询自动更新；本阶段未操作实板。
2. 验证单板断网、三板并发、Mosquitto/后端重启、前端刷新/重连及异常数据展示。
3. 继续观察真实设备 `smoke_mv` 原始 ADC 与既有阈值行为；不得将未标定 ADC 表述为 ppm/准确浓度。
4. 如后续需要前端容器部署，需确认 Docker 镜像仓库网络或基础镜像缓存可用，并重建 frontend 镜像。

**最终状态：`N6_C_READY_WITH_LIMITATIONS`。本阶段结束，未自动进入 N6-D，等待审阅与授权。**
