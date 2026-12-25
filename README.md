# PurrWatch

基于嵌入式 AI 的居家猫监测与远程管理系统。

当前仓库为项目可运行框架骨架，包含接口契约文档、FastAPI 后端、Vue3 前端、传感器/设备模拟器、AI 服务接口占位以及部署配置样例。当前阶段使用 Mock/演示数据，后续接入真实摄像头、ESP32-S3 传感器、YOLO 猫检测与录像回放服务时，只需在现有接口上替换实现。

- 代码仓库：<https://github.com/xingxiangshicheng11/purrwatch>
- 场景范围：仅猫；第一版只实现“检测并跟踪画面里的猫”，支持多只猫同时出现在画面并分别框出，但**不做多猫个体身份识别**，不显示每只猫的真实名字，事件和活动统一按“未知猫/身份不确定”记录；不包含双向语音互动
- 管理端形态：响应式 Web 页面
- 网络方案：手机 2.4GHz 热点；首台摄像头与笔记本网线直连
- 核心功能：多用户登录与数据隔离、猫检测与跟踪（前端显示“猫”或“猫 #跟踪ID”）、猫档案基础信息管理、活动监测、进食饮水联动、分体称重与环境监测、烟感电压/报警接入（“烟雾异常”critical 告警 + `anomaly_smoke` 回放自动标记）、异常提醒、监控查看、最近 7 天循环回放与进食/饮水/异常事件自动标记、智能设备授权控制
- 后续扩展：猫参考图上传/特征注册接口已预留但第一版返回 `deferred`；多猫个体身份识别、按猫归因和按猫趋势统计不在第一版验收范围内

## 目录结构

```text
.
├─ docs/contracts/        MQTT、REST、数据库、存储路径契约
├─ backend/               FastAPI + SQLite 后端骨架
├─ frontend/              Vue3 + Vite + Vant + ECharts + hls.js 前端骨架
├─ ai-service/            AI 视觉服务接口占位与 demo 事件输出
├─ simulator/             ESP32 遥测模拟器与虚拟智能设备
├─ firmware/              ESP32-S3 固件目录与接口约定占位
├─ deploy/                Mosquitto、MediaMTX、Docker Compose 样例
├─ storage/               录像、事件片段、快照运行目录
└─ 现有项目文档           项目立项书、功能说明、应用场景、实施计划等
```

## 环境要求

- Python 3.13 + uv
- Node.js 24 + npm
- 可选：Docker Desktop（用于 Mosquitto、MediaMTX、容器化服务）
- 可选：FFmpeg（后续接入录像分段与事件片段截取时需要）

## 快速启动

### 1. 安装 Python 依赖

在项目根目录执行：

```powershell
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt
```

### 2. 启动后端

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

- 健康检查：<http://127.0.0.1:8000/health>
- OpenAPI 文档：<http://127.0.0.1:8000/docs>
- 首次启动会自动创建 `data/purrwatch.db`，创建默认演示账号 `demo` / `demo123456` 并写入演示数据
- 多用户接口需先调用 `/api/auth/register` 或 `/api/auth/login` 获取 token，请求头使用 `Authorization: Bearer <token>`；WebSocket 和文件地址可用 `?token=<token>`

### 3. 启动前端

```powershell
cd frontend
npm install
npm run dev
```

- 页面地址：<http://127.0.0.1:5173>（换端口可加 `-- --port 5174`，手机通过局域网用 `http://<笔记本IP>:5174/login` 访问）
- 开发服务器会将 `/api` 与 `/ws` 代理到 `http://127.0.0.1:8000`；前端统一用同源相对地址，不再写死 `127.0.0.1:8000`，手机通过 Vite（或 Nginx）代理即可访问后端
- 后端未启动时可点登录页「后端未启动？进入离线演示（内置 Mock，只读）」查看内置 Mock 数据；真实功能全部走后端接口
- 页面操作说明见 [docs/frontend-guide.md](docs/frontend-guide.md)

### 4. 运行测试

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest
```

### 5. 运行模拟器与 AI demo

```powershell
.\.venv\Scripts\python.exe simulator\sensor_sim.py --dry-run --count 2
.\.venv\Scripts\python.exe simulator\sensor_sim.py --dry-run --count 1 --node-id smoke-01 --smoke-mv 1800 --smoke-only
.\.venv\Scripts\python.exe simulator\virtual_devices.py --dry-run
.\.venv\Scripts\python.exe ai-service\app\demo.py --camera cam_bowls
```

### 6. 本地 MQTT 联调（无需硬件）

先启动本地 Mosquitto，再运行具备完整协议行为的模拟节点（在线/LWT、心跳、`focus` 与 `normal` 采样切换）：

```powershell
docker compose -f deploy/docker-compose.yml up -d mosquitto
docker exec -i purrwatch-mosquitto mosquitto_sub -h 127.0.0.1 -t "pet/#" -v
.\.venv\Scripts\python.exe simulator\sensor_sim.py --node-id bowls-01 --count 0
```

另开终端模拟后台下发重点采样，并运行一键协议验证：

```powershell
docker exec -i purrwatch-mosquitto mosquitto_pub -h 127.0.0.1 -t "pet/sensor/bowls-01/cmd/sampling" -m '{"ts_ms":1797840000000,"mode":"focus","duration_s":5}'
.\.venv\Scripts\python.exe simulator\verify_mqtt.py
.\.venv\Scripts\python.exe -m pytest simulator\tests -q
```

模拟器说明见 `simulator/README.md`。后台已提供 MQTT 订阅与遥测入库：设置 `PURRWATCH_MQTT_ENABLED=true` 并启动后端后，可同时验证 Broker–节点链路和后台入库/接口查询。

### 7. 实际硬件节点（BearPi-HM Nano 2 + E53_IA1）

`firmware/bearpi-hm-nano2/` 是实际板端固件（节点 `env-01`）：读取 SHT30 温湿度，通过热点连接本地 Mosquitto，支持 1Hz 遥测、5Hz `focus`、SNTP 时间戳、在线心跳与 LWT 离线；因暂无称重硬件，`food_g`/`water_g` 为 `null`。接线、配置、构建、烧录步骤与板级测试记录见 `firmware/bearpi-hm-nano2/README.md`。

## 当前框架边界

- 后端: 已提供多用户认证与数据隔离、演示数据、基础 CRUD/查询、事件/告警/设备授权与指令记录接口、WebSocket 推送；第一版事件/活动/跟踪统一不归属具体猫身份（`cat_id=null`、`identity=uncertain`）；烟感遥测支持 `smoke_mv`/`smoke_alarm` 并自动生成 critical 告警与 `anomaly_smoke` 事件
- 前端: 已提供首页、实时监控、回放、事件告警、猫档案、环境曲线、设备控制与授权页面骨架；实时跟踪框第一版显示“猫”或“猫 #tracking_id”，不显示具体猫名
- 模拟器: 遥测模拟器已支持在线/LWT、心跳、`focus`/`normal` 采样切换；虚拟设备可生成状态与控制回执 JSON；可通过 `simulator/verify_mqtt.py` 一键验证本地 MQTT 协议行为
- AI 服务: 提供区域判断工具与事件 demo 输出；第一版接入 YOLO 猫检测 + 跟踪与区域/重量事件即可，个体识别（ReID/参考图比对）留作后续扩展
- 固件: `firmware/esp32-s3-sensor/` 仍是 ESP32-S3 骨架；实际硬件固件位于 `firmware/bearpi-hm-nano2/`，已在 BearPi-HM Nano 2 + E53_IA1 上完成 MQTT 与温湿度验证；其他扩展板、称重模块尚未实现
- 录像/回放: 已提供存储路径、接口与前端时间轴骨架，真实 FFmpeg/MediaMTX 接入留待后续

## 团队协作与自动检查

分支管理、Conventional Commits 提交规范、代码风格与 PR 流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

已配置以下自动检查：
- pre-commit：Ruff（Python lint/format）、ESLint + Prettier（前端）、提交信息校验、禁止直接提交 `main`
- GitHub Actions：后端 Ruff + pytest，前端 ESLint + Prettier 检查 + 生产构建

首次使用请按 `CONTRIBUTING.md` 安装开发依赖并执行 `pre-commit install --hook-type pre-commit --hook-type commit-msg`。
