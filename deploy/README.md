# PurrWatch 部署说明

本说明覆盖两种运行方式：**本机裸跑（推荐用于开发/答辩演示）** 与 **Docker Compose**。命令均在仓库根目录执行，路径以当前仓库为准，不再依赖特定个人机器的 `D:\cat\purrwatch`。

## 0. 组件与端口

| 组件 | 作用 | 端口 | 必需性 |
|---|---|---|---|
| Mosquitto | MQTT Broker，真实 BearPi 与后端/模拟器的消息通道 | 1883 | 必需 |
| backend（FastAPI） | 认证、MQTT 消费、遥测入库、告警/规则、REST API | 8000 | 必需 |
| frontend（Vite/Vue3） | 登录、三节点真实数据、历史曲线、事件/设备页面 | 5173（dev）/ 8080（Docker nginx） | 演示必需 |
| sensor_sim / virtual_devices / ai_event_sim | 无真实硬件/摄像头时的数据源 | — | 可选 |
| MediaMTX | RTSP/HLS 推流 | 8554 / 8888 | 可选（无摄像头可不起） |
| ai-service | 图像推理骨架/demo | 内部调用 | 可选 |

## 1. 本机裸跑（推荐）

### 1.1 环境要求

- Python 3.13（仓库通常使用 `.venv/`）
- Node.js 24 + npm（其他满足 Vite 6 的 Node 版本亦可）
- Docker Desktop（用于 Mosquitto/MediaMTX）或本机 Mosquitto 2.x
- 可选：FFmpeg（录像/事件片段脚本）

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend install
```

### 1.2 启动顺序

**终端 1：Mosquitto（Docker，最简单）**

```powershell
docker compose -f deploy/docker-compose.yml up -d mosquitto
```

或使用本机已安装的 Mosquitto 服务（默认需允许 `127.0.0.1:1883` 匿名连接；真实 BearPi 访问需监听局域网地址并放行 TCP 1883 入站）。Broker 配置样例：`deploy/mosquitto/mosquitto.conf`。

**终端 2：后端**

```powershell
$env:PURRWATCH_DB_PATH = "data/purrwatch.db"
$env:PURRWATCH_STORAGE_DIR = "storage"
$env:PURRWATCH_MQTT_ENABLED = "true"
$env:PURRWATCH_MQTT_HOST = "127.0.0.1"
$env:PURRWATCH_MQTT_PORT = "1883"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

- 首次启动自动创建 SQLite 数据库、演示账号 `demo / demo123456` 与演示事件/设备/告警。
- 共享/生产环境务必设置随机 `PURRWATCH_SECRET_KEY`；不要把真实 `.env`、数据库、日志或热点配置提交到 Git。
- 健康检查：<http://127.0.0.1:8000/health>；OpenAPI：<http://127.0.0.1:8000/docs>。
- 需要用户隔离的接口需先调用 `/api/auth/login` 或 `/api/auth/register`，请求头携带 `Authorization: Bearer <token>`。

**终端 3：前端**

```powershell
npm --prefix frontend run dev
```

- 打开 <http://127.0.0.1:5173>，使用演示账号登录。
- Vite 将 `/api` 与 `/ws` 代理到 `http://127.0.0.1:8000`；前端默认只使用真实 API 数据（`REAL`），后端不可达/401/500 时显示错误/旧数据标记并止步，不会静默回退 Mock。
- 首页三节点默认 5 秒 HTTP 轮询；历史页面按节点独立查询 `node_id` 与 `hours`（1/6/24/72 小时可选）。

**终端 4+：无硬件时的模拟数据（可选）**

```powershell
# 传感器节点：默认模拟 bowls-01（兼容旧协议，包含模拟称重）
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id bowls-01 --count 0

# 烟感模拟（模拟器可发 smoke_mv/smoke_alarm，注意真实 SF1 固件不发送 smoke_alarm）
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
5. 三节点 ID 与语义：`env-01`（温度℃/湿度%RH/光照lux）、`pir-01`（PIR 人体/热源活动，非猫识别）、`smoke-01`（MQ-2 原始 ADC mV，非 ppm/准确浓度）；`food_g/water_g` 为 null，称重为 `SIMULATED` 软件模拟。

固件接线、构建、烧录和限制见 `firmware/bearpi-hm-nano2/README.md`；N4/N5/N6 实板证据见 `docs/experiments/`。

### 1.4 验证与停止

| 检查 | 方法 | 期望 |
|---|---|---|
| 后端存活 | `Invoke-RestMethod http://127.0.0.1:8000/health` | `status=ok` |
| MQTT 消费 | 真实 BearPi/模拟器发数后查询 `/api/telemetry/latest?node_id=...` | 有遥测记录 |
| 三节点列表 | 登录后 `GET /api/sensor-nodes` | 返回当前用户节点与在线/最近上报 |
| 前端 | 浏览器打开 5173 并登录 | 三节点卡片/历史/事件正常 |
| 自动测试 | 见仓库根 `README.md` 的测试命令 | 后端/前端测试通过 |

停止：各终端 `Ctrl+C`；停止 Docker 服务用 `docker compose -f deploy/docker-compose.yml down`（不要删除数据卷/本地 `data/`）。

## 2. Docker Compose

`deploy/docker-compose.yml` 定义 `mosquitto`、`mediamtx`、`backend`、`frontend` 四个服务；数据目录挂载 `../data`，存储目录挂载 `../storage`。

```powershell
cd deploy
docker compose up -d
docker compose ps
```

- Mosquitto 端口 1883、后端 8000、前端 nginx 8080、MediaMTX 8554/8888。
- Docker 构建需可从镜像仓库获取基础镜像（`python:3.13-slim`、`node`、`nginx`、`eclipse-mosquitto:2` 等）；网络受限时可使用本机已有基础镜像或本机裸跑演示。
- 不修改运行数据库结构、不清空数据库；生产部署请通过环境变量设置 `PURRWATCH_SECRET_KEY` 等敏感配置。

## 3. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `No module named paho` | 未安装后端依赖 | 安装 `backend/requirements.txt` 到当前 Python |
| 后端无法连接 MQTT | MQTT 未启动或地址/开关错误 | 启动 Mosquitto，确认 `PURRWATCH_MQTT_ENABLED=true`、Host/Port 正确 |
| 真实节点无法连 Broker | 热点隔离、IP 变化、防火墙未放行 1883 | 关闭客户端隔离、核对电脑热点 IP 与固件配置、允许入站 |
| 前端 401/500 | 未登录/Token 失效/后端不可用 | 重新登录或检查后端 `/health`；页面不会回退 Mock |
| 前端无三节点卡片 | 用户无节点权限/后端未返回节点 | 登录 demo 账号或用 `/api/sensor-nodes` 确认归属与节点注册 |
| `docker compose` 报找不到配置 | 在仓库根执行且未带 `-f` | 使用 `-f deploy/docker-compose.yml` 或进入 `deploy/` |
| 前端历史无数据 | 所选时间窗口无遥测 | 切换时间范围或确认节点持续上报；空状态不会伪造数据 |

## 4. 相关文档

| 文档 | 内容 |
|---|---|
| `README.md` | 项目总览、三节点、快速启动、测试与限制 |
| `docs/contracts/mqtt_topics.md` | MQTT Topic、遥测字段与 N5/N6 三节点约定 |
| `docs/contracts/api.md` | 认证、节点、遥测、告警、设备等 REST/WebSocket 契约 |
| `firmware/bearpi-hm-nano2/README.md` | 固件接线、构建、烧录、板级验证与蜂鸣器限制 |
| `simulator/README.md`、`simulator/tests/test_plan.md` | 模拟器与测试计划 |
| `docs/experiments/n6-e-final-delivery-report.md` | N4–N6 最终回归、PR 范围与遗留问题 |
