# Web 管理端操作说明（前端交付）

> 工程版入口：`http://localhost:5174/login`（默认端口 5173 也可，`npm run dev -- --port 5174`）
> 后端接口文档：`http://127.0.0.1:8000/docs`
> 前端代码：`frontend/`（Vue3 + Vite + Vant + ECharts + hls.js，全部页面由 `src/prototype/console.js` 驱动，`src/views/Login.vue` 为登录页）

## 1. 启动与登录

1. 启动后端（仓库根目录）：
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```
2. 启动前端（另开终端）：
   ```powershell
   npm --prefix frontend run dev -- --port 5174
   ```
3. 浏览器打开 `http://localhost:5174/login`：
   - 演示账号：`demo` / `demo123456`（点「用演示账号直接进入」）；
   - 后端没启动时可主动点「离线演示模式（MOCK，内置样例，只读）」查看内置样例，页面顶部明确标识 `MOCK`；写操作不会保存，也不会在真实 API 请求失败时自动切换 Mock。
   - 真实登录后顶部标识 `REAL · 真实数据`；真实 API 失败时显示错误/旧数据（STALE），不伪装成实时数据。
4. 登录后进入控制台 `/`，左侧页面包括：首页、三节点监测、实时监控、回放与标记、事件与告警、猫档案、环境与盆重、设备与授权、阈值与 ROI、个人中心。
5. 右上角「退出登录」会清空 token（兼容 `pw_token`/`pw_user`/`pw_login` 与旧键迁移）并回到登录页，可再次登录；收到 401 时同样清会话并跳转登录。

## 2. 各页面怎么用

| 页面 | 数据接口 | 可做的操作 |
| --- | --- | --- |
| 首页 | `/api/events`、`/api/alerts`、`/api/telemetry/latest`、`/api/cameras`、`/health` | 查看今日事件、24 小时进食/饮水柱条、系统健康、当前摄像头状态；点事件跳到回放 |
| 实时监控 | `GET /api/cameras`、`/api/cameras/{id}/tracking`、摄像头 `hls_url` | 顶部标签切换摄像头；用 hls.js 播放 MediaMTX 的 HLS 地址；叠加后端实时检测框（`猫` / `猫 #track_id`）；摄像头离线或没有视频流时显示占位/错误提示，不白屏 |
| 回放与标记 | `/api/recordings`、`/api/events`、`/api/events/{id}/clip` | 选摄像头和日期；24 小时时间轴显示进食/饮水/异常标记和录像缺口；点标记或事件跳到对应时间并定位录像；右侧显示此刻事件与录像分段列表（可点分段跳转）；支持事件片段弹窗播放、播放/暂停、倍速 |
| 事件与告警 | `/api/alerts`、`/api/alerts/{id}/read`、`/api/events` | 「告警」区列出全部告警，可按全部/未读/已读筛选，单条或全部标为已读（写回后端）；「事件」区可按日期 + 全部/进食/饮水/异常筛选，详情里显示「身份不确定」，多猫共用容器显示「仅记录整体重量变化」；页面打开时 WebSocket 收到新事件/告警会弹提示并自动刷新 |
| 历史记录 | `/api/events`、`/api/activity/records`、`/api/devices/{id}/commands`、`/api/alerts` | 今天/近 7 天/近 30 天切换，按类型筛选活动、进食、饮水、异常、设备记录；近 7 天趋势；按真实记录计算「进食/饮水偏少」「长时间无活动」关注提醒；「重新加载」重新拉后端数据 |
| 猫档案 | `/api/cats`、`POST/PATCH/DELETE /api/cats`、`POST /api/cats/{id}/reference-images`、`GET /api/cats/{id}/reference-images/{filename}` | 新增/编辑/删除猫档案；点「上传参考图」多选图片上传到后端 `storage/reference_images/{cat_id}/`，上传后从后端拉回并实际显示缩略图（无图时显示占位插画） |
| 三节点监测 | `GET /api/sensor-nodes`、`GET /api/telemetry/latest?node_id=`、`GET /api/telemetry/series?node_id=&hours=` | 三张卡片分别展示 `env-01`（温度 ℃、湿度 %RH、光照 lux）、`pir-01`（PIR 人体/热源活动，非猫识别）、`smoke-01`（MQ-2 未经标定原始 ADC mV，不代表 ppm/准确浓度）；按节点选择 1/6/24/72 小时历史；遥测与节点状态优先通过 WebSocket `/ws/events` 的 `telemetry`/`sensor_state` 实时推送（状态变化即时更新并提示），WS 断开时自动退回 HTTP 轮询兜底（连接期间 30 秒低频、断开后 5 秒）、防重叠、失败保留旧数据并标 `STALE`；节点状态 `ONLINE/OFFLINE/UNKNOWN`；模拟称重标注 `SIMULATED` 不冒充真实数据；离线演示仅显示明确 `MOCK` 说明 |
| 环境与盆重 | `/api/telemetry/latest`、`/api/telemetry/series?hours=720`、`/api/settings` | 显示实时温度、湿度、食盆/水盆重量（明确标注模拟称重）、烟感 mV（未标定原始 ADC 启发式阈值）；ECharts 画今日/近 7 天/近 30 天曲线并标阈值区间；WebSocket 收到 `telemetry` 后实时更新 env-01 温湿度/光照、smoke-01 烟感与 bowls-01 模拟称重，并把新点追加到当前曲线；阈值提示随 `/api/settings` 变化 |
| 设备与授权 | `/api/devices`、`PATCH /api/devices/{id}/authorization`、`POST /api/devices/{id}/commands`、`/api/devices/{id}/commands`、`/api/devices/{id}/limits`、`/api/auto-rules` | 添加/移除设备；逐设备授权/取消授权；手动开关/出粮/出水（未授权或离线会被拦截，手动控制后后端按契约收回自动授权）；查看指令记录与回执/失败/超限拒绝；配置出粮器/饮水机每日操作次数与单次量；自动规则新增/编辑/删除/启用/停用并选择执行设备 |
| 阈值与 ROI | `GET/PATCH /api/settings`、`GET/PUT /api/settings/roi` | 修改温湿度阈值、低粮/低水阈值、设备离线判定、录像保留天数、码率上限、烟感阈值；配置食盆区、水盆区以及任意多个禁入区（百分比输入，保存为 0–1 归一化坐标并推送 `pet/ai/{camera}/config/roi`） |
| 个人中心 | `/api/auth/me`、`POST /api/auth/password` | 查看账号信息、重新校验登录状态；修改密码（校验当前密码、新密码 6～128 位、两次一致，成功后当前登录保持、下次用新密码登录） |

## 3. 手机/热点访问与自适应

- 前端所有请求都用同源相对路径 `/api`、`/ws`，由 Vite 开发服务器（或 Docker 的 Nginx）代理到后端；手机浏览器打开 `http://<笔记本IP>:5174/login` 即可，不需要后端监听局域网或改 CORS。
- 摄像头 HLS 地址由后端 `hls_url` 给出（默认 `http://127.0.0.1:8888/cam_x/index.m3u8`）。页面检测到用非本机地址访问时会自动把 `127.0.0.1/localhost` 换成当前访问的笔记本 IP；需保证 MediaMTX 的 8888 端口对热点网段放行。
- 侧栏自适应：桌面端窗口变窄时侧栏宽度自动从 232px 收窄到最小 184px；可点击侧栏右上角按钮收起为 74px 图标栏；可拖动侧栏右边缘调整宽度（160–320px，双击恢复默认，宽度会记住）；≤900px 未收起时为抽屉（左上角菜单按钮展开、带遮罩），收起后保留 74px 图标栏在页面左侧、内容区在右侧，图标栏顶部箭头可再次展开为抽屉，缩小窗口/浏览器缩放不会让侧栏消失或变回宽面板。
- 响应式断点：≤1180px 首页主视觉与双栏页面改单列；≤900px 侧栏变抽屉（左上角菜单按钮展开）；≤768px 收窄页面/顶栏留白、弹窗可内部滚动、筛选条换行；≤560px 卡片/表单单列、告警操作按钮换行、ECharts 自适应宽度；≤480px 隐藏顶栏用户名、缩小按钮和间距。已实测 360/390/430/600/768/900/1024/1280/1440px 宽度下全部页面无横向溢出。

## 4. 联调依赖（需要其他同学提供）

| 需要的东西 | 提供方 | 前端现状 |
| --- | --- | --- |
| 摄像头 RTSP → MediaMTX HLS（`hls_url` 可访问） | 集成与设备接入 / 硬件与嵌入式模块 | 实时监控页已接 hls.js，无流时显示占位/错误提示；本机需装 MediaMTX 并推流后才有画面 |
| FFmpeg 分段录像文件 + `recordings` 索引（`available=true`） | 集成与设备接入 / 后端平台模块 | 回放页按 `/api/recordings` 播放分段并支持跳转/倍速；没有 mp4 文件时段落显示「文件缺失」占位 |
| 事件片段 `storage/clips/{event_id}.mp4` | 集成与设备接入 / AI 视觉服务模块 | 事件详情「播放事件片段」已接 `/api/events/{id}/clip`，有文件才可播 |
| AI 检测/跟踪/区域事件经 MQTT 入库 | AI 视觉服务 / 后端平台模块 | 实时监控检测框读取 `/api/cameras/{id}/tracking`，事件/回放标记读取 `/api/events` |
| 传感器遥测、烟感实时数据 | 硬件与嵌入式 / 集成模拟器模块 | 后端已通过 WebSocket 推送 `telemetry` / `sensor_state`；三节点监测页与环境页实时更新，WS 断开时自动退回 HTTP 轮询兜底 |
| 猫参考图与测试视频（`data/cat_gallery/`、`data/test_videos/`、索引表） | 前端模块（需实际拍摄/收集） | 目录与采集计划已建好，页面已可上传并显示；真实素材需人工拍摄放入 |
| 后端参考图读取/删除接口 `GET/DELETE /api/cats/{cat_id}/reference-images/{filename}` | 后端平台模块（已合入 #34） | 后端已提供，前端已接入读取并显示缩略图；删除接口已就绪，当前页面未放置单独删除按钮 |

## 5. 页面截图

各页面桌面端截图见 `docs/screenshots/`：`01-login.png`（登录）、`02-home.png`（首页）、`03-live.png`（实时监控）、`04-replay.png`（回放与标记）、`05-alerts.png`（事件与告警）、`06-history.png`（历史记录）、`07-cats.png`（猫档案与参考图）、`08-env.png`（环境与盆重）、`09-devices.png`（设备与授权）、`10-settings.png`（阈值与 ROI）。

## 6. 已知边界

- 三节点监测只展示真实 `env-01`/`pir-01`/`smoke-01` 数据；`MOCK` 离线演示不生成/不伪造三节点遥测；模拟称重（`SIMULATED`）不作为真实硬件称重或真实低重量告警依据；PIR 不代表猫识别，SF1 原始 ADC mV 不代表 ppm 或准确烟雾浓度。
- 第一版只识别「猫」并跟踪编号，不做多猫个体身份识别、不按猫归因；猫档案参考图上传后仅存储与显示，特征注册接口固定返回 `deferred`。
- 不做手机 App / 小程序 / 锁屏推送；告警只在网页打开时通过 WebSocket 提示。
- 漏水监测首版不实现（烟感已接入）；不做主机断电提醒；不提供双向语音。
- 参考图读取已接入；单张参考图删除接口后端已具备，页面暂未提供删除入口。
