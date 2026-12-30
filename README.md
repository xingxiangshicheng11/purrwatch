# PurrWatch

基于嵌入式 AI 的居家猫监测与远程管理系统。当前版本通过三块 BearPi-HM Nano 2 采集真实环境/活动/烟感数据，经 MQTT 进入 FastAPI 后端与 SQLite；AI 服务提供 YOLO 猫检测、ByteTrack 跟踪与 ROI 区域事件，前端使用 Vue 3 提供登录/注册、单路摄像头与 ROI 配置、传感器节点管理、实时/回放、事件告警、猫档案与设备管理能力。

> 第一版只检测并跟踪“猫”，不做多猫个体身份识别；猫档案参考图仅用于展示与后续扩展，特征注册接口固定返回 `deferred`。行为 A 下，进食/饮水/水盆倾倒/禁区事件由后端“zone + 重量”融合生成，AI 仅上报 tracking/zone 与后端未覆盖的纯视觉异常；PIR 只表示人体/热源活动，不代表猫识别。真实称重尚未接入，软件模拟重量不作为真实数据展示。

## 系统架构

```text
BearPi A/B/C（E53-IA1/IS1/SF1）
        │  Wi-Fi 2.4GHz + MQTT (pet/sensor/<node>/...)
        ▼
   Mosquitto Broker
        │  MQTT 订阅/消费
        ▼
 FastAPI 后端（认证/用户隔离/遥测入库/规则告警/设备控制）
        │  HTTP REST + WebSocket（跟踪/告警/设备状态）
        ▼
 SQLite（data/purrwatch.db） + Vue 3 管理端（Vite/nginx）

可选：摄像头/MediaMTX → AI 服务（YOLO + ByteTrack + ROI，桌面 PyTorch / 树莓派 NCNN）→ pet/ai/<camera>/...
```

## 硬件组成与三节点

| 主控/扩展板 | Node ID | 传感器与数据语义 |
|---|---|---|
| BearPi A + E53-IA1 | `env-01` | 温度（℃）、相对湿度（%RH）、光照（lux）；E53-IA1 SHT30/BH1750 |
| BearPi B + E53-IS1 | `pir-01` | PIR 人体/热源活动检测；仅输出 `pir_motion` 布尔状态，不代表猫识别或猫在场 |
| BearPi C + E53-SF1 | `smoke-01` | MQ-2 未经标定的原始 ADC 读数（mV），不代表 ppm 或准确烟雾浓度；固件不发送 `smoke_alarm` |

- 三节点 `food_g`、`water_g` 固定为 `null`；软件模拟称重（`SIMULATED`）不属于真实硬件数据，前端不展示为真实重量。
- SF1 蜂鸣器驱动默认 OFF；N5-H 已实板验证单次约 500ms 发声与自动关闭，但现有 SDK/驱动 PWM group 释放限制导致第一次 OFF 后第二次启动返回 `START_FAILED`，连续多次触发和发声期间主动 `BUZZER_OFF` 尚未通过实板验证；不得视为完整报警能力。
- 早期 ESP32-S3 遗留骨架已按最终决策移除；正式硬件平台为三块 BearPi-HM Nano2，固件位于 `firmware/bearpi-hm-nano2/`。

## 主要功能

- 多用户注册/登录与数据隔离（Bearer Token）；登录页支持登录/注册切换、演示账号（`demo / demo123456`）与只读离线 Mock。
- 三节点设备列表、在线/离线状态、最近上报时间、最新真实数据与历史曲线（按 `node_id` 独立查询）；支持在页面添加/编辑 `env-* / pir-* / smoke-*` 前缀节点。
- 前端登录页、认证守卫、401 失效处理；默认只展示真实 API 数据（`REAL`），禁止静默回退 Mock。
- 首页与环境页支持实时刷新；后端 WebSocket 推送 `telemetry` / `sensor_state` / 跟踪/告警/设备状态，断线时自动回退轮询兜底；API 失败保留旧数据并标注 `STALE`。
- 夜间热源检测：阈值/设置页可配置夜间时段（默认 22:00–07:00），`pir-01` 连续检测到热源活动时合并为活动区间，只推送一次告警；活动区间在回放时间轴显示红色底层区间，并持久化保存（PIR 仅表示人体/热源活动，不区分猫/人）。
- 环境监测（温度/湿度/光照）、PIR 活动、SF1 原始 ADC mV 及未标定声明；模拟称重隐藏并标注 `SIMULATED`。
- 初版每个账号只支持 1 路摄像头（后端 409 + 前端隐藏新增）；监控页支持摄像头管理、今日实时/回放与事件跳转；ROI 在「事件与告警」页配置并按摄像头隔离，保存后推送 `pet/ai/{camera}/config/roi`。
- 猫档案支持参考图上传、缩略显示与删除（不做个体身份识别）；事件/告警/设备授权与指令、自动规则、录像分段与事件片段、WebSocket 实时提示。新增摄像头仅完成平台登记，仍需按部署说明配置 MediaMTX、心跳脚本与 AI YAML。
- MQTT 遥测模拟器、虚拟设备、AI 事件模拟器和协议验证工具，支持无硬件开发演示。

## 技术栈

- 后端：Python 3.13、FastAPI、SQLAlchemy 2、SQLite、paho-mqtt、Pydantic。
- 前端：Vue 3、Vue Router 4、Vite 6、ECharts、hls.js、Vant（部分依赖待后续清理）。
- 固件：BearPi-HM Nano 2（WS63E）、OpenHarmony mini/LiteOS-M、C；自建非阻塞 MQTT 客户端与 Wi-Fi/SNTP 联网模块。
- 部署：Docker Compose（Mosquitto、MediaMTX、backend、frontend）、本机裸跑（推荐演示）、FFmpeg 录像脚本。

## 本地部署

> 跨设备便携部署（Windows 一键脚本、模型 SHA256 校验、树莓派便携 launcher、统一诊断与回滚）见 [docs/P1_1_PORTABLE_DEPLOYMENT.md](docs/P1_1_PORTABLE_DEPLOYMENT.md)。

### 1. 环境

- Python 3.13（仓库当前使用 `.venv/`）
- Node.js 24 与 npm（其他满足 Vite 6 的 Node 版本亦可）
- Docker Desktop（运行 Mosquitto/MediaMTX/可选服务）或本机 Mosquitto 2.x
- 可选：FFmpeg（需同时提供 `ffmpeg.exe` 与 `ffprobe.exe`，Windows 可 `winget install --id Gyan.FFmpeg -e`；也可用 `FFMPEG_EXE`/`FFPROBE_EXE` 或脚本参数指定）、真实 BearPi 三节点与摄像头
- 录像脚本依赖 Python `httpx`（`backend/requirements.txt` 已包含；若用系统 Python 直接运行 `scripts\media_pipeline.py`，先执行 `python -m pip install -r scripts\requirements.txt`）

安装后端和前端依赖（仓库根目录）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend install
```

### 2. 启动 Mosquitto 与后端

```powershell
docker compose -f deploy/docker-compose.yml up -d mosquitto
$env:PURRWATCH_DB_PATH = "data/purrwatch.db"
$env:PURRWATCH_STORAGE_DIR = "storage"
$env:PURRWATCH_MQTT_ENABLED = "true"
$env:PURRWATCH_MQTT_HOST = "127.0.0.1"
$env:PURRWATCH_MQTT_PORT = "1883"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

- 健康检查：<http://127.0.0.1:8000/health>；接口文档：<http://127.0.0.1:8000/docs>
- 首次启动自动创建 `data/purrwatch.db` 与演示账号 `demo / demo123456`。共享/生产环境必须通过 `PURRWATCH_SECRET_KEY` 设置随机密钥，不要提交真实 `.env`。
- 数据库结构由应用自动创建/补列；普通运行无需也不应清空数据库。

### 3. 启动前端

```powershell
npm --prefix frontend run dev
```

- 访问：<http://127.0.0.1:5173>（换端口可加 `-- --port 5174`；手机连同一热点后用 `http://<笔记本IP>:5174/login` 访问）。
- 前端使用 `Console.vue` + `prototype/console.js` 管理端架构，统一通过同源相对地址 `/api`、`/ws` 由 Vite/Nginx 代理到后端；页面操作说明见 [docs/frontend-guide.md](docs/frontend-guide.md)。
- 默认 `REAL` 真实数据模式：登录/注册后可配置自己的摄像头与传感器节点。当前左侧页面为首页、监控、事件与告警、猫档案、环境与盆重、设备与授权；监控页含“今天/回放”，阈值与 ROI 在「事件与告警」页；真实 API 失败时显示错误/旧数据（STALE），不会静默回退 Mock。
- 登录页支持「登录/注册」切换：注册成功后自动登录；也可使用演示账号或用户主动选择的离线演示模式（`MOCK`，只读内置样例），仅用于无后端演示，不冒充真实硬件数据。
- 生产静态构建可执行 `npm --prefix frontend run build`；Docker 部署使用 `frontend/Dockerfile` 与 `deploy/nginx/nginx.conf`。

### 4. 真实 BearPi 三节点联网

三块板需与电脑连接同一 2.4 GHz 手机热点，并准备本地 `firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.h`（模板见 `purrwatch_config.example.h`，已被 `.gitignore` 忽略，禁止提交热点密码）：

```c
#define PURRWATCH_WIFI_SSID "你的2.4GHz热点名"
#define PURRWATCH_WIFI_PASSWORD "热点密码"
#define PURRWATCH_MQTT_HOST "电脑在热点网段的IPv4"  // 不能写 127.0.0.1
#define PURRWATCH_MQTT_PORT 1883
#define PURRWATCH_NODE_ID "env-01"                 // 分别构建 IA1/IS1/SF1
```

- 手机热点关闭客户端隔离；Windows 防火墙允许 TCP 1883 入站；电脑热点 IP 变化后需重新配置并编译对应板型固件。
- 固件接线、GN 构建参数（`n4_board=IA1/IS1/SF1` + `n5_net=true`）、烧录与已知限制详见 `firmware/bearpi-hm-nano2/README.md`；实板证据见 `docs/experiments/n5-network-delivery.md` 与 `docs/experiments/n6-d-integration-recovery-report.md`。
- 本阶段不要求重新烧录；已有联网固件运行时，前端应直接显示三节点真实数据。

## 测试方式

```powershell
# 后端全量测试（使用隔离测试库，不污染 demo 数据；示例路径）
$env:PURRWATCH_DB_PATH = "$env:TEMP\purrwatch-test.db"
$env:PURRWATCH_STORAGE_DIR = "$env:TEMP\purrwatch-storage"
$env:PURRWATCH_MQTT_ENABLED = "false"
.\.venv\Scripts\python.exe -m pytest -q backend\tests

# 后端静态检查
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .

# 前端测试、检查与构建
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run format:check
npm --prefix frontend run build
```

- 固件主机 C 测试位于 `firmware/bearpi-hm-nano2/tests/`（不依赖板端 SDK；完整 SDK 构建见固件 README）。
- 模拟器与本地 MQTT 验证见 `simulator/README.md`；录像/片段脚本见 `scripts/README-media.md`；API 核心接口、三节点与异常恢复验收记录见 `docs/experiments/n6-b-*`、`n6-c-*`、`n6-d-*`。

## 目录结构

```text
backend/      FastAPI 后端、MQTT 消费、SQLite 模型、规则/告警、测试
frontend/     Vue3 管理端（Console/prototype 架构：登录/注册、监控、事件与告警（含阈值/ROI）、猫档案、环境与盆重、设备与授权）
firmware/     bearpi-hm-nano2 当前实际固件（ESP32-S3 遗留骨架已移除）
deploy/       Mosquitto/MediaMTX/Nginx/Compose 与演示脚本（使用说明见 deploy/README.md）
docs/         contracts/（契约）、experiments/（N5/N6 报告与截图）、hardware/、datasets/、prototype/
simulator/    MQTT 传感器/虚拟设备/AI 事件模拟器与测试
scripts/      提交/PR/数据集检查、FFmpeg 录像与事件片段脚本
ai-service/   AI 服务（YOLO 检测、ByteTrack 跟踪、ROI 同步、行为 A 事件规则、桌面/树莓派运行时与测试）
storage/      运行时录像/片段/快照/参考图目录（已忽略）
data/         运行时 SQLite 数据库目录（已忽略）
```

## 当前限制

- **实板语义**：PIR 不是猫识别/猫在场检测；SF1 仅为未标定的 MQ-2 原始 ADC mV，后端既有 1500 mV 阈值只是未标定启发式，不代表浓度/标定；禁止将普通 ADC 描述为准确烟雾浓度。
- **称重**：`food_g`/`water_g` 对三块 BearPi 固定为 null；仅有软件模拟称重（`SIMULATED`），不作为真实重量、不触发真实低重量告警。
- **蜂鸣器**：仅完成单次约 500ms 发声/自动关闭实板验证；PWM group 限制导致二次启动失败，重复触发与主动中途关闭未验证，不作为完整报警能力。
- **前端**：精简控制台页面为首页、监控（今天/回放）、事件与告警（告警列表 + 阈值/ROI）、猫档案、环境与盆重、设备与授权；支持 `ONLINE`/`OFFLINE`/`UNKNOWN`/`STALE`/`REAL`/`MOCK`/`SIMULATED` 区分；真实 API 失败不回退 Mock，离线演示需用户主动选择且只读；Token 存于浏览器 `pw_token`/`pw_user`/`pw_login`（兼容旧键迁移），存在 XSS 风险；生产需配置随机密钥；`frontend/src/mock/data.js` 仅用于明确标识的 `MOCK` 离线演示。
- **摄像头/ROI**：初版每账号只允许 1 路摄像头（后端 409；demo 种子保留 2 路历史摄像头兼容旧回放/测试）；平台只登记配置，MediaMTX 流、心跳脚本与 AI YAML 需按部署说明单独配置；没有单独的“摄像头休眠时间”开关，仅有 `offline_threshold_s` 设备/摄像头心跳离线判定。
- **传感器/称重**：传感器 `node_id` 全局唯一，新账号需使用未被占用的 `env-*` / `pir-*` / `smoke-*` 前缀 ID（如 `env-02`）；`bowls-01` 为系统预置的模拟称重节点，不作为真实硬件数据。
- **实时性/历史**：WebSocket 推送遥测/节点状态/告警/跟踪，断线自动退回 HTTP 轮询；历史查询支持小时范围（前端 1/6/24/72 小时及环境 24h/7d/30d），不提供任意时间范围/分页。
- **设备/分支状态**：固件构建依赖 BearPi SDK/VMware 环境；当前 `main` 已合入 PR #52（注册/单路摄像头/ROI/传感器接入闭环）与 PR #51（前端原型精简界面）；本轮回归见 `docs/test_report_2026-12-29.md`。
- **历史文档**：`docs/experiments/` 下 N5/N6 历史报告保留当时测试环境与数据口径；`docs/test_report_2026-12-25.md` 为历史基线，最新回归与当前 UI 说明以 `docs/frontend-guide.md`、`docs/test_report_2026-12-29.md` 为准。
