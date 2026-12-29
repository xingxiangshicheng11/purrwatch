# PurrWatch 部署说明

本说明覆盖两种运行方式：**本机裸跑（推荐用于开发/答辩演示）** 与 **Docker Compose**。命令均在仓库根目录（当前检出目录）执行；请勿使用个人机器硬编码路径。

> P1.1 跨设备便携部署（Windows 一键安装/启停/诊断、模型 SHA256 清单、树莓派便携 launcher/Heartbeat/LCD 可选/用户级 systemd）见 [docs/P1_1_PORTABLE_DEPLOYMENT.md](../docs/P1_1_PORTABLE_DEPLOYMENT.md)，脚本位于 `deploy/portable/`。`deploy/docker-compose.yml` 保持原有默认值，仅新增可选环境变量覆盖端口/容器名前缀/HLS 基址。

## 0. 组件与端口

| 组件 | 作用 | 端口 | 必需性 |
|---|---|---|---|
| Mosquitto | MQTT Broker，真实 BearPi 与后端/模拟器的消息通道 | 1883 | 必需 |
| backend（FastAPI） | 认证、MQTT 消费、遥测入库、告警/规则、REST API | 8000 | 必需 |
| frontend（Vite/Vue3） | Console 管理端：登录/注册、监控（今天/回放）、事件与告警（含阈值/ROI）、猫档案、环境与盆重、设备与授权 | 5173（dev，可用 5174）/ 8080（Docker nginx） | 演示必需 |
| sensor_sim / virtual_devices / ai_event_sim | 无真实硬件/摄像头时的模拟数据源 | — | 可选 |
| MediaMTX | RTSP/HLS 推流 | 8554 / 8888 | 可选（无摄像头可不起） |
| ai-service | YOLO 检测/ByteTrack/ROI + 行为 A 规则（桌面 PyTorch / 树莓派 NCNN） | 内部调用 | 可选 |

## 1. 本机裸跑（推荐）

### 1.1 环境要求

- Python 3.13（仓库通常使用 `.venv/`）
- Node.js 24 + npm（其他满足 Vite 6 的 Node 版本亦可）
- Docker Desktop（用于 Mosquitto/MediaMTX）或本机 Mosquitto 2.x
- 可选：FFmpeg / FFprobe（录像、分段、事件片段脚本；Windows 装 `winget install --id Gyan.FFmpeg -e` 会同时提供 `ffmpeg.exe` 与 `ffprobe.exe`，需在 PATH 或通过 `-FfmpegExe` / `-FfprobeExe` / `FFMPEG_EXE` / `FFPROBE_EXE` 指定）、MediaMTX
- 录像脚本依赖 Python `httpx`（查询/注册 `/api/recordings`、读取设置）；`backend/requirements.txt` 已包含，若用系统 `python` 跑 `scripts\media_pipeline.py` 而未用 `.venv`，请单独安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
python -m pip install -r scripts\requirements.txt   # 仅用系统 python 跑录像脚本时需要（httpx>=0.27）
npm --prefix frontend install
```

### 1.2 启动顺序

**终端 1：Mosquitto（Docker，最简单）**

```powershell
docker compose -f deploy/docker-compose.yml up -d mosquitto
```

或使用本机 Mosquitto（监听地址需覆盖局域网设备访问：`listener 1883 0.0.0.0`，并放行 TCP 1883 入站；配置样例见 `deploy/mosquitto/mosquitto.conf`）。`allow_anonymous true` 仅适合课程演示内网，接入真实设备或对外时需启用账号密码/TLS。

**终端 2：后端**

```powershell
$env:PURRWATCH_DB_PATH = "data/purrwatch.db"
$env:PURRWATCH_STORAGE_DIR = "storage"
$env:PURRWATCH_MQTT_ENABLED = "true"
$env:PURRWATCH_MQTT_HOST = "127.0.0.1"
$env:PURRWATCH_MQTT_PORT = "1883"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

- 首次启动自动创建 SQLite 数据库、演示账号 `demo / demo123456` 与演示数据；数据库结构由应用自动创建/补列。
- 共享/生产环境必须设置随机 `PURRWATCH_SECRET_KEY`；不要提交真实 `.env`、数据库、日志或热点配置。
- 健康检查：<http://127.0.0.1:8000/health>；OpenAPI：<http://127.0.0.1:8000/docs>。
- 受保护接口需登录：`POST /api/auth/login` 或 `/api/auth/register` 获取 token，请求头携带 `Authorization: Bearer <token>`。

**终端 3：前端**

```powershell
npm --prefix frontend run dev
```

- 打开 <http://127.0.0.1:5173>；也可使用 5174：`npm --prefix frontend run dev -- --port 5174`，手机连接同一热点后访问 `http://<笔记本IP>:5174/login`。
- 前端统一走同源相对地址 `/api`、`/ws`，由 Vite（生产由 Nginx）代理到 `http://127.0.0.1:8000`；页面操作说明见 [docs/frontend-guide.md](../docs/frontend-guide.md)。
- 默认 `REAL` 真实数据模式：登录页支持「登录 / 注册」，注册后自动登录；新账号可添加 1 路摄像头与 `env-*` / `pir-*` / `smoke-*` 传感器节点。左侧页面为首页、监控（今天/回放）、事件与告警（阈值/ROI 在此页）、猫档案、环境与盆重、设备与授权；真实 API 失败时显示错误/保留旧数据（STALE），不会静默回退 Mock。
- 新增摄像头仅为平台登记，不会自动启动流媒体/AI：需在 MediaMTX 配置对应路径、运行 `scripts/camera_heartbeat.py --camera-id <id>` 保持在线，并在 `ai-service/configs` 配置同 `camera_id` 的 YAML；初版没有单独的摄像头休眠开关（只有 `offline_threshold_s` 离线判定）。
- 登录页的「离线演示模式（MOCK，只读）」仅在用户主动选择时显示内置样例，写操作不可用，不冒充真实硬件数据。
- 需要生产构建可执行 `npm --prefix frontend run build`。

**终端 4+：无硬件时的模拟数据（可选）**

```powershell
# 传感器节点：默认模拟旧协议 bowls-01（含软件模拟称重，不代表真实硬件）
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id bowls-01 --count 0

# 烟感模拟（模拟器可发 smoke_mv/smoke_alarm；真实 SF1 固件只发 smoke_mv，不发 smoke_alarm）
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id smoke-01 --smoke-mv 1800 --smoke-only --count 0

# 智能设备虚拟回执
.\.venv\Scripts\python.exe simulator\virtual_devices.py

# AI 事件/区域报文
.\.venv\Scripts\python.exe simulator\ai_event_sim.py --scenario feed
```

模拟器数据不是实测硬件数据；真实 BearPi 三节点数据通过 `pet/sensor/env-01|pir-01|smoke-01/...` 进入同一后端。

### 1.3 真实 BearPi 三节点接入

1. 三块 BearPi（E53-IA1/IS1/SF1）与电脑连接同一 2.4 GHz 手机热点，关闭热点客户端隔离。
2. 在 `firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.h`（不提交 Git）中填写热点与电脑在热点网段的 IPv4；`PURRWATCH_MQTT_HOST` 不能写 `127.0.0.1`。
3. Windows 防火墙允许 TCP 1883 入站；电脑 IP 变化后需重新编译/烧录对应板型联网固件。
4. 后端启动时 `PURRWATCH_MQTT_HOST=127.0.0.1` 即可连本机 Docker Mosquitto；真实节点通过热点 IP 访问同一 1883 端口。
5. 三节点 ID 与语义：`env-01`（温度℃/湿度%RH/光照lux）、`pir-01`（PIR 人体/热源活动，非猫识别）、`smoke-01`（MQ-2 未经标定的原始 ADC mV，不代表 ppm 或准确浓度）；`food_g/water_g` 为 null，称重为 `SIMULATED` 软件模拟。

固件接线、构建、烧录和限制见 `firmware/bearpi-hm-nano2/README.md`；N4/N5/N6 实板证据见 `docs/experiments/`。

### 1.4 验证与停止

| 检查 | 方法 | 期望 |
|---|---|---|
| 后端存活 | `Invoke-RestMethod http://127.0.0.1:8000/health` | HTTP 200 / `status=ok` |
| MQTT 消费 | 真实 BearPi/模拟器发数后查询 `/api/telemetry/latest?node_id=...` | 有对应节点遥测记录 |
| 传感器节点列表 | 登录后 `GET /api/sensor-nodes` | 返回当前用户节点、在线状态、最近上报 |
| 环境与盆重页 | 浏览器打开前端并登录，进入「环境与盆重」 | 环境 KPI、按节点历史曲线、传感器管理入口正常；无数据时给出空态提示 |
| 监控/回放页 | 登录后进入「监控」，切换今天/回放 | 有 HLS 时显示画面/检测框；回放可看今天及保留期内录像；无流/无文件显示占位 |
| 离线演示 | 登录页主动进入离线演示 | 页面明确标识 `MOCK`，只读，不伪装为真实数据 |
| 自动测试 | 见仓库根 `README.md` 的测试命令 | 后端 pytest、前端 test/lint/format/build 通过 |

停止：各终端 `Ctrl+C`；停止 Docker 服务用 `docker compose -f deploy/docker-compose.yml down`（不要删除数据卷/本地 `data/`）。

### 1.6 媒体与传感器验收自检（录像 / 片段 / 探针）

媒体链路的四条命令，按顺序跑一遍就能出验收证据（token 用 `/api/auth/login` 拿）：

```powershell
# 1) 从实时流分段录像并增量入库（每段完成即登记，运行中前端刷新录像即可看到）
python scripts\media_pipeline.py record --source rtsp://127.0.0.1:8554/cam_bowls --camera-id cam_bowls --segment 60 --duration 180 --register --register-interval 2 --token <token>

# 1b) 持续录像：不设总时长，断流/退出后自动重启（Ctrl+C 优雅停止，已分段增量登记）
python scripts\media_pipeline.py record --source rtsp://127.0.0.1:8554/cam_bowls --camera-id cam_bowls --segment 60 --duration 0 --auto-restart --restart-delay 3 --register --register-interval 2 --token <token>

# 2) 按事件时间截片段（跨段自动拼接，落 storage/clips/{event_id}.mp4；需要 ffprobe）
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id <event_id> --start-ts-ms <事件start_ts_ms> --duration 60

# 3) 码率 / 连续性 / 占用检查
python scripts\media_pipeline.py check --camera-id cam_bowls --json storage\test\recording_check.json

# 4) 7 天清理演练（不加 --apply 不删；clips/、snapshots/ 永远不动）
python scripts\media_pipeline.py cleanup --days 7
```

前端侧：回放页点时间轴色块、可用分段按钮或事件会跳到对应时刻并起播分段；事件时刻没有录像时会自动跳到最近可用分段并提示；当天没有录像时显示“刷新录像/启动录制”引导。点「刷新录像」会重新请求 `/api/recordings`，无需整页刷新。事件详情里的 `▶ evt-xxx.mp4` 是**事件片段播放入口**，走 `/api/events/{id}/clip/file`（带 token 查询参数）。今天录制并注册的 mp4 在第二天会按时间戳自动出现在“回放 → 昨天”，默认保留 7 天。

摄像头心跳（后台默认 30 秒无心跳会判离线；`deploy/demo.ps1` 在 MediaMTX 启动后会自动拉起此脚本）：

```powershell
# 使用已登录 token（演示脚本会写入 PURRWATCH_TOKEN 环境变量）
python scripts\camera_heartbeat.py --camera-id cam_bowls --interval 10

# 或直接提供演示账号密码（脚本自动登录取 token）
python scripts\camera_heartbeat.py --camera-id cam_bowls --username demo --password demo123456 --once
```

传感器侧（板子到手前先用模拟器把契约跑通）：

```powershell
# 模拟器默认只发温湿度/盆重；光照与 PIR 是契约里的可选扩展字段，要给值才发
python simulator\sensor_sim.py --node-id env-01 --interval 1 --illuminance 320 --pir-motion 1

# 探针：看上报频率、时间戳回退、缺失字段；判定通过退出码 0
python scripts\sensor_probe.py --node env-01 --duration 20 --expect illuminance,pir_motion --json storage\test\probe_env01.json
```

真板联调时把 `--node` 换成板上固件实际用的 `node_id`，其余不用改；节点要先在
`POST /api/sensor-nodes` 注册，否则后台不落库（返回 404 `no telemetry readings`）。

## 2. MediaMTX：摄像头 HLS 实时画面（可选）

摄像头未接入时，可先用测试视频跑通 RTSP → HLS。将 MediaMTX 可执行文件放在任意本地目录（或加入 PATH），以配置文件作为**位置参数**启动：

```powershell
<mediamtx目录>\mediamtx.exe deploy\mediamtx\mediamtx.yml
```

日志出现 RTSP `:8554` 与 HLS `:8888` 监听即启动成功。推一路测试流（另开终端，需 FFmpeg 与已有测试视频）：

```powershell
ffmpeg -re -stream_loop -1 -i storage\test\pattern.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/cam_bowls
```

- 主播放列表：`http://127.0.0.1:8888/cam_bowls/index.m3u8`。
- 配置需保持 `hlsAlwaysRemux: yes`；真实摄像头接入时只修改 `deploy/mediamtx/mediamtx.yml` 中对应 `cam_bowls.source`（不要把含密码的 RTSP 地址提交到 Git）。
- 前端实时监控通过摄像头 `hls_url` + hls.js 播放；检测框读取 `/api/cameras/{id}/tracking`；无流时显示占位/错误，不白屏。

## 3. 网络配置与自检

真实 BearPi 通过 Wi-Fi 连接运行 Broker 的电脑，需同时满足：Broker 监听局域网地址、防火墙放行 TCP 1883、电脑与设备时间同步。

```powershell
# 只读自检（退出码 0 全过 / 1 有失败 / 2 有项无法判定）
.\.venv\Scripts\python.exe scripts\net_check.py
.\.venv\Scripts\python.exe scripts\net_check.py --json storage\test\net_check.json
```

- `deploy/mosquitto/mosquitto.conf` 已使用 `listener 1883 0.0.0.0`；若使用本机 Windows Mosquitto 服务，请同步该监听配置并重启服务。
- 需要管理员权限时可运行 `deploy/net-setup.ps1`（仅做备份/补 `listener`/重启服务/放行 1883/校时/复检，可用 `-SkipFirewall`、`-SkipTimeSync` 跳过对应步骤；执行前请确认脚本内容）。
- 热点建议使用 2.4GHz，关闭客户端隔离；将电脑热点网卡设为固定 IP，板子固件中的 Broker 地址即为该 IP。

## 4. 演示脚本

`deploy/demo.ps1` 可一条命令拉起演示链路（预检 → 登录取 token → 可选 MediaMTX/FFmpeg HLS → 自动录像并注册到 `/api/recordings` → 模拟数据源 → 收尾清理），不修改数据库、不删除文件：

```powershell
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -DemoSeconds 30
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -KeepBackend
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -SkipMedia
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -SkipRecord   # 只推流/演示，不自动录像
```

常用参数：`-DemoSeconds`（默认 30）、`-RecordSegment`（默认 20 秒）、`-SkipRecord`、`-KeepBackend`、`-SkipChecks`、`-BackendPort`（默认 8000）、`-SkipLogin`、`-Username`/`-Password`、`-SkipMedia`、`-MediaMtxExe`、`-FfmpegExe`、`-FfprobeExe`、`-MediaSource`。MediaMTX/FFmpeg/FFprobe 自动查找路径，找不到会提示；可用环境变量 `MEDIAMTX_EXE`/`FFMPEG_EXE`/`FFPROBE_EXE` 指定。预检会检查 Python `httpx`（缺失时提示 `python -m pip install -r scripts\requirements.txt`）、`ffmpeg.exe` 与 `ffprobe.exe`（缺失时提示安装 Gyan.FFmpeg）。默认 `storage/test/pattern.mp4` 不存在时会自动调用 `media_pipeline.py testvideo` 生成 120 秒测试源；录制作业分段增量注册到 `/api/recordings`，前端监控页点「看今天回放」或在「回放」标签选「今天/昨天」并点「刷新录像」即可播放。

## 5. Docker Compose

`deploy/docker-compose.yml` 定义 `mosquitto`、`mediamtx`、`backend`、`frontend` 四个服务；数据目录挂载 `../data`，存储目录挂载 `../storage`。

```powershell
cd deploy
docker compose up -d
docker compose ps
docker compose down
```

- Mosquitto 端口 1883、后端 8000、前端 nginx 8080（nginx 已代理 `/api`、`/ws`、`/health`）、MediaMTX 8554/8888。
- Docker 构建需可从镜像仓库获取基础镜像（`python:3.13-slim`、`node`、`nginx`、`eclipse-mosquitto:2` 等）；网络受限时可使用本机已有基础镜像缓存或改用本机裸跑演示。
- 不修改运行数据库结构、不清空数据库；生产部署请通过环境变量设置 `PURRWATCH_SECRET_KEY` 等敏感配置。

## 6. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `No module named paho` | 未安装后端依赖 | 安装 `backend/requirements.txt` 到当前 Python |
| 后端无法连接 MQTT | MQTT 未启动或地址/开关错误 | 启动 Mosquitto，确认 `PURRWATCH_MQTT_ENABLED=true`、Host/Port 正确 |
| 真实节点无法连 Broker | 热点隔离、IP 变化、防火墙未放行 1883、Broker 仅监听回环 | 关闭客户端隔离、核对电脑热点 IP 与固件配置、运行 `scripts/net_check.py`、允许 TCP 1883 |
| 前端 401/500/网络错误 | 未登录/Token 失效/后端不可用 | 重新登录或检查后端 `/health`；真实模式显示错误/旧数据 STALE，不会静默回退 Mock |
| 环境页节点无数据 | 用户无节点权限/后端未返回节点/节点离线 | 检查 `/api/sensor-nodes` 与节点最后上报时间；新账号节点 ID 以 `env-`/`pir-`/`smoke-` 开头且未被占用；离线保留旧数据并标记 STALE |
| 如何进入离线演示 | 后端未启动时用于查看界面样例 | 登录页点击「离线演示模式（MOCK，只读）」，顶部明确显示 MOCK；不要当作真实硬件数据 |
| 前端历史无数据 | 所选时间范围无遥测 | 切换设备/时间范围或确认节点持续上报；空状态不会伪造数据 |
| `docker compose` 报找不到配置 | 在仓库根执行且未带 `-f` | 使用 `-f deploy/docker-compose.yml` 或进入 `deploy/` |
| 视频无画面/404 | MediaMTX 未启动、未推流或 `hlsAlwaysRemux` 未开启 | 按第 2 节检查 MediaMTX 与 HLS 地址 |

## 7. 相关文档

| 文档 | 内容 |
|---|---|
| `README.md` | 项目总览、三节点、快速启动、测试与限制 |
| `docs/frontend-guide.md` | 当前 Console 管理端登录/注册、页面/接口说明、接入与边界 |
| `docs/test_report_2026-12-29.md` | 当前 main 回归记录（PR #51/#52 合入后） |
| `docs/contracts/mqtt_topics.md` | MQTT Topic、遥测字段与 N5/N6 三节点约定 |
| `docs/contracts/api.md` | 认证、节点、遥测、告警、设备、ROI 等 REST/WebSocket 契约 |
| `firmware/bearpi-hm-nano2/README.md` | 固件接线、构建、烧录、板级验证与蜂鸣器限制 |
| `simulator/README.md`、`simulator/tests/test_plan.md` | 模拟器与测试计划 |
| `docs/experiments/n6-g-integration-report.md` | N6-G 主分支集成、冲突处理与最终回归 |
