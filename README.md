# PurrWatch

基于嵌入式 AI 的多宠物居家智能监测与远程管理系统。

当前仓库为项目可运行框架骨架，包含接口契约文档、FastAPI 后端、Vue3 前端、传感器/设备模拟器、AI 服务接口占位以及部署配置样例。当前阶段使用 Mock/演示数据，后续接入真实摄像头、ESP32-S3 传感器、YOLO 猫检测与录像回放服务时，只需在现有接口上替换实现。

- 代码仓库：<https://github.com/xingxiangshicheng11/purrwatch>
- 场景范围：仅猫；不包含双向语音互动
- 管理端形态：响应式 Web 页面
- 网络方案：手机 2.4GHz 热点；首台摄像头与笔记本网线直连
- 核心功能：多猫档案与识别原型、活动监测、进食饮水联动、温湿度监测、异常提醒、监控查看、最近 7 天循环回放与进食/饮水/异常事件自动标记、智能设备授权控制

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
- 首次启动会自动创建 `data/purrwatch.db` 并写入演示数据

### 3. 启动前端

```powershell
cd frontend
npm install
npm run dev
```

- 页面地址：<http://127.0.0.1:5173>
- 开发服务器会将 `/api` 与 `/ws` 代理到 `http://127.0.0.1:8000`
- 后端未启动时页面会使用内置 Mock 数据展示

### 4. 运行测试

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest
```

### 5. 运行模拟器与 AI demo

```powershell
.\.venv\Scripts\python.exe simulator\sensor_sim.py --dry-run --count 2
.\.venv\Scripts\python.exe simulator\virtual_devices.py --dry-run
.\.venv\Scripts\python.exe ai-service\app\demo.py --camera cam_bowls
```

## 当前框架边界

- 后端: 已提供演示数据、基础 CRUD/查询、事件/告警/设备授权与指令记录接口、WebSocket 占位
- 前端: 已提供首页、实时监控、回放、事件告警、猫档案、环境曲线、设备控制与授权页面骨架
- 模拟器: 可生成符合 MQTT 契约的遥测、设备状态与控制回执 JSON
- AI 服务: 提供区域判断工具与事件 demo 输出；YOLO/OpenCV/Ultralytics 依赖与检测实现留待后续接入
- 固件: 仅保留目录与接口约定，不包含真实驱动实现
- 录像/回放: 已提供存储路径、接口与前端时间轴骨架，真实 FFmpeg/MediaMTX 接入留待后续

## 团队协作与自动检查

分支管理、Conventional Commits 提交规范、代码风格与 PR 流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

已配置以下自动检查：
- pre-commit：Ruff（Python lint/format）、ESLint + Prettier（前端）、提交信息校验、禁止直接提交 `main`
- GitHub Actions：后端 Ruff + pytest，前端 ESLint + Prettier 检查 + 生产构建

首次使用请按 `CONTRIBUTING.md` 安装开发依赖并执行 `pre-commit install --hook-type pre-commit --hook-type commit-msg`。
