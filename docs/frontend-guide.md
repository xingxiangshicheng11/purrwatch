# Web 管理端操作说明（当前版本）

> 入口：`http://localhost:5173/login`（也可 `npm --prefix frontend run dev -- --port 5174`）
> 后端接口文档：`http://127.0.0.1:8000/docs`
> 前端代码：`frontend/`（Vue3 + Vite + ECharts + hls.js；全部控制台页面由 `src/prototype/console.js` 驱动，`src/views/Login.vue` 为登录/注册页）

## 1. 启动与登录

1. 启动后端（仓库根目录）：
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```
2. 启动前端（另开终端）：
   ```powershell
   npm --prefix frontend run dev
   ```
3. 浏览器打开 `http://127.0.0.1:5173/login`：
   - 演示账号：`demo` / `demo123456`（点「用演示账号直接进入」）；
   - 新用户：切到「注册」，填写账号（2–32 位，字母/数字/下划线/横线/点/中文）、密码（至少 6 位）与确认密码，注册成功后自动登录；
   - 后端没启动时可主动点「离线演示模式（MOCK，内置样例，只读）」查看内置样例；写操作不会保存，也不会在真实 API 请求失败时自动切换 Mock。
4. 登录后进入控制台 `/`，左侧页面为：**首页、监控、事件与告警、猫档案、环境与盆重、设备与授权**；右上角头像菜单可修改用户名/退出登录，右上角铃铛旁齿轮进入「设置」页。旧版独立的“三节点监测 / 回放与标记 / 阈值与 ROI / 个人中心”页面已合并到上述页面。
5. 收到 401 时会清理会话并跳回登录页；退出登录会清空 `pw_token`/`pw_user`/`pw_login` 等会话键。

## 2. 各页面怎么用

| 页面 | 数据接口 | 可做的操作 |
| --- | --- | --- |
| 首页 | `/api/events`、`/api/alerts`、`/api/telemetry/latest`、`/api/cameras` | 查看当前摄像头/系统概览、今日事件时间线与快捷入口；事件可跳到回放；实时数据失败时保留旧值并标记 STALE，不静默回退 Mock |
| 监控 | `GET /api/cameras`、`/api/cameras/{id}/tracking`、`/api/recordings`、`/api/events/{id}/clip` | “今天”标签用 hls.js 播放当前摄像头 HLS 流并叠加 tracking 检测框/ROI 叠层（检测到猫显示 `猫 #track_id` 框与“识别中 · 检测到 N 只猫”状态），点击「看今天回放」或底部「回放」进入当天录像；“回放”标签支持今天及保留期内日期、时间轴缩放/拖拽、事件跳转；时间轴分段底色显示 有猫或其他事件/已录像（无 AI 事件）/没有猫/录像缺失，进食/饮水/异常按事件真实起止时间（`start_ts_ms ~ end_ts_ms`）叠加高亮 疑似进食/疑似饮水/异常事件；夜间 PIR 热源活动按活动区间叠加红色底层区间（阈值/设置页可配置夜间开关与起止时间）；进入回放/切换日期/点击「刷新录像」会重新拉取 `/api/recordings`，并支持跨午夜分段与“事件时刻无录像时跳到最近可用分段”；当天无录像时显示录制引导；右上角「摄像头管理」可添加/编辑摄像头（初版单账号仅 1 路，已有摄像头时不再显示新增）；无 `snapshot`/抓帧按钮 |
| 事件与告警 | `/api/alerts`、`/api/alerts/{id}/read`、`GET/PATCH /api/settings`、`GET/PUT /api/settings/roi` | 按“需要处理/需要关注”和全部/未读/已读查看告警，单条或全部标为已读并写回后端；配置环境/盆重阈值、设备离线判定、录像保留、烟雾阈值；配置当前摄像头食盆区/水盆区/禁区 ROI：在 4:3 预览图上直接拖动框体移动、拖拽 8 个手柄拉伸/缩放（不再显示 x/y/w/h 数值输入，预览下方只读显示当前框百分比），保存时转为 0–1 归一化坐标并推送 `pet/ai/{camera}/config/roi`；多摄像头历史账号可在 ROI 卡片切换摄像头 |
| 猫档案 | `/api/cats`、`POST/PATCH/DELETE /api/cats`、`POST/GET/DELETE /api/cats/{id}/reference-images/...` | 新增/编辑/删除猫档案；一次上传多张参考图到后端 `storage/reference_images/{cat_id}/`，显示缩略图并可在缩略图右上角删除；参考图仅用于档案展示与后续扩展，第一版不做个体身份识别 |
| 环境与盆重 | `/api/sensor-nodes`、`/api/telemetry/latest?node_id=`、`/api/telemetry/series?node_id=&hours=` | 查看温度/湿度/光照、食盆/水盆模拟称重、烟感原始 mV 等 KPI 与曲线；右上角「传感器管理」可添加/编辑 `env-* / pir-* / smoke-*` 前缀节点（如 `env-02`），节点列表与历史下拉动态更新；遥测/节点状态通过 WebSocket 实时更新，WS 断开自动退回 HTTP 轮询；模拟称重标注 `SIMULATED` |
| 设备与授权 | `/api/devices`、`PATCH /api/devices/{id}/authorization`、`POST /api/devices/{id}/commands`、`/api/auto-rules` | 添加/移除设备；逐设备授权/取消授权；手动控制（离线会被拦截，超限返回原因）：空调弹窗选择 16–30°C 目标温度，开启时携带温度，已开启时可调节温度或关闭；风扇仅开启/关闭，无档位；查看指令记录；配置出粮器/饮水机操作限制（出粮量按 5/10/15 g 选择，内部按 1 份=15 g 换算）；自动规则新增/编辑/删除/启用/停用，可选择立即或持续 1/3/5/10/30 分钟后触发并传递空调目标温度。手动出粮成功回执后，模拟食盆重量会增加对应克数（如 15 g） |

## 3. 接入说明与边界

- **摄像头（初版只做一路）**：平台只登记摄像头名称、位置、RTSP/HLS 地址；不会自动启动流媒体或 AI。完整接入还需要：
  1. 在 MediaMTX 配置对应路径的视频源（HLS 地址形如 `http://127.0.0.1:8888/<camera_id>/index.m3u8`）；
  2. 运行 `python scripts\camera_heartbeat.py --camera-id <camera_id> ...` 上报心跳，否则摄像头显示离线；
  3. 在 `ai-service/configs` 配置同一 `camera_id` 的 YAML 并启动 AI 服务，才能产生 tracking/zone 事件。
- **摄像头休眠时间**：当前版本没有单独的“摄像头休眠/无人自动停流”开关，设置中的“设备离线判定”（`offline_threshold_s`）只用于 MQTT 心跳超时判离线。
- **传感器节点**：新增节点 ID 必须以 `env-` / `pir-` / `smoke-` 开头；后端 `node_id` 全局唯一，demo 账号已占用 `env-01`/`pir-01`/`smoke-01`/`bowls-01`，新账号请使用 `env-02` 等未占用 ID。`bowls-01` 为系统预置的模拟称重节点，不在“传感器管理”中新增。
- **参考图与身份识别**：第一版只检测/跟踪“猫”，不做多猫个体身份识别、不按猫归因；参考图上传后仅存储/展示/可删除，特征注册接口固定返回 `deferred`。
- **实时/回放**：回放数据来自 `storage/recordings/{camera}/{日期}/` 的真实 mp4，并通过 `scripts/media_pipeline.py record ... --register` 注册到 `/api/recordings`；`deploy/demo.ps1` 默认会自动启动录像并分段增量注册（`-SkipRecord` 可关闭），真实摄像头需单独运行录制作业，持续录像可用 `--duration 0 --auto-restart --register-interval 2`（运行中每完成一段即登记，跨午夜分段按开始日期归档）；`record`/`cleanup` 依赖 Python `httpx`（`scripts/requirements.txt`），Windows 需要 `ffmpeg.exe` 与 `ffprobe.exe`（可用 `--ffmpeg`/`--ffprobe` 或 `FFPROBE_EXE` 指定）。**当天录制的录像已开放查看**：页面不刷新时点监控页「看今天回放」/「回放 → 今天」并点「刷新录像」即可播放；今天录制的录像在第二天会自动作为“回放 → 昨天”按日期出现（默认保留 7 天）；页面跨零点会自动更新日期。时间轴按事件真实起止区间叠加着色（进食/饮水/异常），没有录像时显示空态和刷新/录制引导，不伪造录像；事件片段需 `storage/clips/{event_id}.mp4` 存在才可播放。
- **模拟数据边界**：`MOCK` 离线演示只在登录页主动选择后启用且只读；模拟称重（`SIMULATED`）不作为真实硬件重量或真实低重量告警依据；PIR 不代表猫识别，SF1 原始 ADC mV 不代表 ppm 或准确烟雾浓度。
- **手机/热点访问**：前端请求统一走同源 `/api`、`/ws`，由 Vite/Nginx 代理；手机访问 `http://<笔记本IP>:5173/login` 即可，需保证 MediaMTX 的 8888 端口对热点网段放行。
- **未提供能力**：不做手机 App/小程序/锁屏推送；漏水监测首版不实现；不做主机断电提醒或双向语音。

## 4. 联调依赖

| 需要的东西 | 提供方 | 前端现状 |
| --- | --- | --- |
| 摄像头 RTSP → MediaMTX HLS | 集成与设备接入 / 硬件与嵌入式 | 监控页已接 hls.js，无流时显示占位/错误提示；新增摄像头需按第 3 节手工配置 |
| FFmpeg 分段录像 + `recordings` 索引 | 集成与设备接入 / 后端平台 | 回放页按 `/api/recordings` 播放分段并支持时间轴/倍速；无文件时显示缺失占位 |
| 事件片段 `storage/clips/{event_id}.mp4` | 集成与设备接入 / AI 视觉 | 事件详情/此刻卡片通过 `/api/events/{id}/clip` 播放 |
| AI 检测/跟踪/区域事件 | AI 视觉 / 后端平台 | tracking 读取 `/api/cameras/{id}/tracking`；行为 A 由后端融合生成事件与告警 |
| 传感器遥测/烟感实时数据 | 硬件与嵌入式 / 模拟器 | WebSocket + 轮询兜底；环境页显示动态节点数据与历史曲线 |
| 猫参考图 | 前端/用户 | 上传、缩略图显示、删除均已接入后端接口 |

## 5. 页面截图

`docs/screenshots/` 中旧截图（含 `06-history.png`、`10-settings.png` 等）对应历史版多页面布局；当前精简版控制台的页面截图待最终 UI 冻结后统一补拍更新。当前页面结构以本说明和 `/login` 实际界面为准。

## 6. 回归与验证入口

- 当前回归记录：`docs/test_report_2026-12-29.md`
- 历史基线：`docs/test_report_2026-12-25.md`
- 接口/MQTT 契约：`docs/contracts/api.md`、`docs/contracts/mqtt_topics.md`
