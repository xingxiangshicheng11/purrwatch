# PurrWatch 部署说明

两条路线：**本机裸跑（已验证，推荐用于答辩演示）** 和 **Docker（可选，国内镜像受限）**。
本文以 Windows + PowerShell 为准，命令均在仓库根目录 `D:\cat\purrwatch` 下执行。

## 0. 组件与端口

| 组件 | 作用 | 端口 | 必需性 |
|---|---|---|---|
| Mosquitto | MQTT Broker，设备和后台的通道 | 1883 | 必需 |
| backend（FastAPI） | 订阅 MQTT、入库、对外 HTTP 接口 | 8000 | 必需 |
| frontend（Vite/Vue3） | 页面 | 5173（dev）/ 8080（Docker nginx） | 演示必需 |
| sensor_sim / virtual_devices / ai_event_sim | 无硬件时的数据源 | —— | 演示必需 |
| MediaMTX | RTSP/HLS 推流，接摄像头 | 8554/8888 | 可选，无摄像头时可不起 |
| ai-service | 图像推理 | 内部调用 | 可选，答辩阶段可用 `ai_event_sim.py` 替代 |

## 1. 本机裸跑（推荐）

### 1.1 环境要求

| 项 | 版本（本机实测） | 检查命令 |
|---|---|---|
| Python | 3.13.16 | `python -V` |
| Node.js / npm | 22.23.2 / 10.9.8 | `node -v` / `npm -v` |
| Mosquitto | 2.1.x，装在 `D:\Mosquitto` | `Get-Service mosquitto` |

Python 依赖：

```powershell
python -m pip install -r backend\requirements.txt
```

前端依赖：

```powershell
cd frontend
npm install
cd ..
```

### 1.2 Mosquitto

服务方式运行（安装时已注册成 Windows 服务，服务名 `mosquitto`）：

```powershell
Get-Service mosquitto          # 应显示 Running
net start mosquitto            # 没起来时启动
```

本机实测：默认配置下 **回环地址允许匿名连接**，模拟器直接连 `127.0.0.1:1883` 即可。
如果换到别的机器或改成监听 `0.0.0.0` 后连不上，在 `D:\Mosquitto\mosquitto.conf` 末尾加：

```conf
listener 1883 0.0.0.0
allow_anonymous true
```

然后 `Restart-Service mosquitto`。

> `mosquitto_sub.exe` / `mosquitto_pub.exe` 没进 PATH，一律用完整路径 `D:\Mosquitto\mosquitto_sub.exe`。

### 1.3 启动顺序

**终端 1：后台**

```powershell
$env:PURRWATCH_MQTT_ENABLED="true"
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

首次启动会自动建表并写种子数据（4 台设备、2 个摄像头、猫档案、样例告警），库在 `data/purrwatch.db`。
删库重来就删这个文件再启动。

**终端 2：前端**

```powershell
cd frontend
npm run dev
```

打开 http://127.0.0.1:5173（也可 `npm run dev -- --port 5174`）。前端统一走同源相对地址 `/api`、`/ws`，由 Vite 代理到 `http://127.0.0.1:8000`，不用改配置；手机连同一热点后用 `http://<笔记本IP>:5174/login` 打开即可，HLS 地址里的 `127.0.0.1` 会自动换成页面访问的主机名。

**终端 3、4…：数据源（没有硬件时）**

```powershell
# 传感器节点：食盆/水盆重量、温湿度
python simulator\sensor_sim.py --node-id bowls-01 --count 0

# 烟感节点：先登录并创建 smoke-01 节点后，模拟 MQ-2 电压或报警
python simulator\sensor_sim.py --node-id smoke-01 --smoke-mv 1800 --smoke-only --count 0

# 智能设备：空调/风扇/加湿器/出粮器，接收指令并回 ack
python simulator\virtual_devices.py

# AI 事件：进食、饮水、禁区、多猫、异常
python simulator\ai_event_sim.py --scenario feed
```

烟感节点创建示例（先登录获取 `access_token`，接口需带 `Authorization: Bearer <token>`）：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/sensor-nodes `
  -Headers @{ Authorization = "Bearer <token>" } -ContentType "application/json" `
  -Body '{"node_id":"smoke-01","name":"客厅烟感","location":"客厅"}'
```

`smoke_mv` 超过用户设置 `smoke_mv_threshold`（默认 1500 mV）或 `smoke_alarm=true` 时，后台生成 critical“烟雾异常”告警，并在当前用户第一路摄像头回放时间轴生成 `anomaly_smoke` 自动标记。

### 1.4 验证部署成功

| 检查 | 方法 | 期望 |
|---|---|---|
| 后台存活 | `Invoke-RestMethod http://127.0.0.1:8000/health` | `{"status":"ok"}` |
| 后台连上 MQTT | 终端 1 无 `ConnectionRefusedError`；发数据后 `/api/telemetry/latest` 有值 | 遥测落库 |
| 数据链路 | `python -m pytest simulator\tests\test_e2e_mqtt.py -q` | 12 passed |
| 页面 | 浏览器打开 5173 | 首页有数据，事件/设备页可操作 |

### 1.5 停止

各终端 `Ctrl + C`；后台进程如果在后台起过，用：

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*uvicorn*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

### 1.6 媒体与传感器验收自检（录像 / 片段 / 探针）

媒体链路的四条命令，按顺序跑一遍就能出验收证据（token 用 `/api/auth/login` 拿）：

```powershell
# 1) 从实时流分段录像并直接入库（--source 也可以给本地文件，文件源加 --realtime 才与墙钟对齐）
python scripts\media_pipeline.py record --source rtsp://127.0.0.1:8554/cam_bowls --camera-id cam_bowls --segment 60 --duration 180 --register --token <token>

# 2) 按事件时间截片段（跨段自动拼接，落 storage/clips/{event_id}.mp4）
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id <event_id> --start-ts-ms <事件start_ts_ms> --duration 60

# 3) 码率 / 连续性 / 占用检查
python scripts\media_pipeline.py check --camera-id cam_bowls --json storage\test\recording_check.json

# 4) 7 天清理演练（不加 --apply 不删；clips/、snapshots/ 永远不动）
python scripts\media_pipeline.py cleanup --days 7
```

前端侧：回放页点时间轴上的事件圆点会跳到那一刻并起播对应分段；事件详情和「此刻」卡片里的
`▶ evt-xxx.mp4` 是**事件片段播放入口**，走 `/api/events/{id}/clip/file`（带 token 查询参数）。

传感器侧（板子到手前先用模拟器把契约跑通）：

```powershell
# 模拟器默认只发温湿度/盆重；光照与 PIR 是契约里的可选扩展字段，要给值才发
python simulator\sensor_sim.py --node-id env-01 --interval 1 --illuminance 320 --pir-motion 1

# 探针：看上报频率、时间戳回退、缺失字段；判定通过退出码 0
python scripts\sensor_probe.py --node env-01 --duration 20 --expect illuminance,pir_motion --json storage\test\probe_env01.json
```

真板联调时把 `--node` 换成板上固件实际用的 `node_id`，其余不用改；节点要先在
`POST /api/sensor-nodes` 注册，否则后台不落库（返回 404 `no telemetry readings`）。

## 2. MediaMTX：摄像头 HLS 实时画面

摄像头还没到货，先用测试视频把 RTSP → HLS 这条链路跑通。装法：从
<https://github.com/bluenviron/mediamtx/releases> 下 `mediamtx_v1.23.0_windows_amd64.zip`，
解压到任意目录（本机放在 `D:\cat\tools\mediamtx\`）。

**启动（配置文件是位置参数，不要写成 `-config`）**

```powershell
D:\cat\tools\mediamtx\mediamtx.exe deploy\mediamtx\mediamtx.yml
```

日志里要有这两行才算起来：

```
INF [RTSP] started with listeners on :8554 (TCP/RTSP)
INF [HLS] started with listener on :8888 (TCP/HTTP)
```

**推一路测试流冒充摄像头（另开终端）**

```powershell
ffmpeg -re -stream_loop -1 -i storage\test\pattern.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/cam_bowls
```

**验证**

| 检查 | 命令 | 实测结果 |
|---|---|---|
| 主播放列表 | `http://127.0.0.1:8888/cam_bowls/index.m3u8` | 200，指向 `main_stream.m3u8?session=...` |
| 变体播放列表 | 上一步返回的那个地址 | 200，7 个 10 秒分片 |
| 分片本身 | 取最后一个 `*_main_segN.ts?session=...` | 939,060 字节，`ffprobe` 认出 mpegts / h264 / 640x360 / 10.0s / 751 kbps |

网页播放地址就是 `http://127.0.0.1:8888/cam_bowls/index.m3u8`，VLC 或 `hls.js` 都能直接吃。

摄像头到货后只改 `deploy\mediamtx\mediamtx.yml` 里 `cam_bowls` 的 `source`：

```yaml
cam_bowls:
  source: rtsp://admin:密码@192.168.1.64:554/Streaming/Channels/101
```

**两个坑**

1. `hlsAlwaysRemux` 必须是 `yes`。默认只有人打开网页才生成 HLS，后台去取 m3u8 会 404。
2. PowerShell 的 `Invoke-WebRequest -UseBasicParsing` 在 PS7 下 `.Content` 是 `byte[]`，
   直接 `-split "`n"` 会得到一堆数字，得先 `[Text.Encoding]::UTF8.GetString($r.Content)` 再解析。

## 3. 网络与校时（让板子连进来）

板子走 WiFi 连本机 Broker，卡人的不是代码，是三样环境：监听地址、防火墙、时间偏差。

**先自检（不需要管理员）**

```powershell
python scripts\net_check.py                    # 退出码 0 全过 / 1 有不过 / 2 有项无法判定
python scripts\net_check.py --json storage\test\net_check.json
```

它查四件事：127.0.0.1 能不能连、监听地址是不是 `0.0.0.0`、用本机局域网 IP 连 1883 通不通、系统时间与 NTP 偏差（阈值默认 2 秒）。

本机 2026-12-25 改之前实测（原样摘录）：

```
端口 1883，监听地址 ['127.0.0.1', '[::1]']
  [OK] broker 存活（127.0.0.1）：connected
  [FAIL] Broker 对外开放（监听 0.0.0.0）
  [FAIL] 局域网 IP 连 1883（10.61.230.99）：WinError 10061 目标计算机积极拒绝
  [OK] 系统时间与 NTP 偏差（ntp.aliyun.com）：偏差 +1.763 秒
```

原因是 **Mosquitto 2.x 只要配置里没有 `listener` 行，就只监听 127.0.0.1**。仓库里 `deploy\mosquitto\mosquitto.conf`
已经写成 `listener 1883 0.0.0.0`，但装成 Windows 服务后用的是 `D:\Mosquitto\mosquitto.conf`，两份要同步。

**一键配置（要管理员）**

```powershell
# 右键 PowerShell → 以管理员身份运行
pwsh -ExecutionPolicy Bypass -File deploy\net-setup.ps1
```

它只做四件事：备份 `D:\Mosquitto\mosquitto.conf` 并补 `listener 1883 0.0.0.0`（已有 listener 就不动）、重启 mosquitto 服务、
加防火墙入站规则放通 TCP 1883、`w32tm /resync /force` 校时，最后跑一遍 `net_check.py` 复检。
不想动某一步可以加 `-SkipFirewall` / `-SkipTimeSync`。

**热点与地址**

1. Windows 设置 → 网络和 Internet → 移动热点：打开，频段选 2.4GHz（ESP32-C3 只支持 2.4G）。
2. 移动热点页面的"相关设置"里把 **Internet 连接共享** 关掉也行，但一定要确认 **没有开启"客户端隔离"**
   （有的路由/热点会隔离设备，板子 ping 不到本机就是它）。
3. 本机无线网卡建议设固定 IP，板子固件里的 broker 地址写死就不怕 DHCP 换地址：
   设置 → 网络 → WLAN → 属性 → IP 分配改成"手动"，例如 `192.168.137.1 / 255.255.255.0`。
4. `net_check.py` 打印的 `target_ip` 就是板子该填的地址，端口 1883。

**安全提醒**：`allow_anonymous true` 只适合课程演示的内网。要是接在校园网这种大网里，别人扫到 1883 就能往你的库里灌数据，
答辩前换成热点 + 固定 IP 更稳妥。

## 4. 演示脚本

`deploy\demo.ps1` 用一条命令把演示链路拉起来（后台 + 登录拿 token + 摄像头 HLS + 三类模拟数据 + 打印入口地址），
跑完自动收摊。

```powershell
# 默认演示 30 秒，跑完自动停
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -DemoSeconds 30

# 演示完保持后台不退出
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -KeepBackend

# 不动摄像头那一路，只跑数据
pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -SkipMedia
```

参数：

| 参数 | 默认 | 说明 |
|---|---|---|
| `-DemoSeconds` | 30 | 数据源运行时长 |
| `-KeepBackend` | 关 | 结束时不停后台 |
| `-SkipChecks` | 关 | 跳过 Mosquitto / 端口预检 |
| `-BackendPort` | 8000 | 后台端口 |
| `-SkipLogin` | 关 | 不登录、不取 token |
| `-Username` / `-Password` | demo / demo123456 | 演示账号，可覆盖 |
| `-SkipMedia` | 关 | 不启 MediaMTX、不推流 |
| `-MediaMtxExe` | 自动找 | 显式指定 mediamtx.exe |
| `-FfmpegExe` | 自动找 | 显式指定 ffmpeg.exe |
| `-MediaSource` | storage\test\pattern.mp4 | 推流用的视频源 |

脚本做四件事：预检（服务在不在、端口占没占）、登录取 token（写进 `PURRWATCH_TOKEN`，后面调接口和 `media_pipeline` 不用再手动带）、
起 MediaMTX + 一路 ffmpeg 推流并自检 m3u8 能不能 200、起模拟数据源；结束时只停自己起的进程。它不碰数据库，不删文件。

`mediamtx.exe` 和 `ffmpeg.exe` 都是自动查找（环境变量 `MEDIAMTX_EXE` / `FFMPEG_EXE`、仓库 `tools/`、`D:\cat\tools\`、winget 安装目录），
找不到只告警、不中断演示。

## 5. Docker（可选）

`deploy\docker-compose.yml` 定义了 mosquitto / mediamtx / backend / frontend 四个服务。

```powershell
cd deploy
docker compose up -d          # 第一次要构建 backend、frontend 镜像
docker compose ps
docker compose down
```

**本机实测的限制**（必须知道，答辩别踩）：

1. `eclipse-mosquitto:2`、`bluenviron/mediamtx:latest` 从 Docker Hub 拉取超时，国内网络直连基本拉不动；
   配镜像加速也常常失效。→ 所以演示用第 1 节的本机裸跑，Docker 只作部署方案说明。
2. 镜像拉不到时 compose 会报 `No such image`，那不是镜像不存在，是网络没下下来。
3. backend 的 Dockerfile 构建需要能下基础镜像（python:3.x），同理受网络影响。

## 6. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `python` 报 `ModuleNotFoundError: paho` | 没装依赖 | `python -m pip install -r backend\requirements.txt` |
| 后台起不来，报端口占用 | 8000 被占（上次没退干净） | 见 1.5 的清理命令 |
| `/api/telemetry/latest` 404 | 后台没开 MQTT 或没数据 | 确认 `PURRWATCH_MQTT_ENABLED=true`，并让模拟器发几条 |
| 设备指令一直 `pending` | 虚拟设备没跑 / ack 没回 | 起 `virtual_devices.py`，或用 `--fail-ack` 测失败分支 |
| 前端页面空白 | `npm install` 没跑 / 后端 CORS | 先 `npm install`；确认后端在 8000 |
| `docker compose` 报 `no configuration file` | 在仓库根执行 | `cd deploy` 或用 `-f deploy\docker-compose.yml` |
| `Get-Service` 在 CMD 里报错 | 那是 PowerShell 命令 | 换 PowerShell 或用 `sc query mosquitto` |

## 7. 答辩演示建议顺序（约 5 分钟）

1. **环境**：`Get-Service mosquitto` Running，后台 `/health` ok，页面能打开 —— 20 秒
2. **实时数据**：`sensor_sim` 跑起来，`/api/telemetry/latest` 有数，页面环境页在变 —— 1 分钟
3. **AI 事件**：`ai_event_sim.py --scenario feed`，事件页出现“疑似进食”，点开看到重量变化与片段路径 —— 1 分钟
4. **设备控制闭环**：设备页点空调“开机/设定温度”，切到指令记录看到 `pending → success`，虚拟设备日志有 ack —— 1 分钟
5. **异常与告警**：`ai_event_sim.py --scenario forbidden` 出“进入禁区”；`virtual_devices.py --fail-ack` 出“智能设备控制失败” —— 1 分钟
6. **录像与片段**（可选，需要现场录 2 分钟）：`scripts\media_pipeline.py record --source ... --duration 120 --realtime`，中途发一条异常事件，录完 `clip` 出片段，事件页点开能播 —— 1 分钟
7. **测试证据**：跑 `pytest simulator\tests -q` 展示 54 passed；`pytest scripts\tests -q` 展示 16 passed —— 30 秒

> 讲的时候说清楚：数据来自模拟器，不是真实硬件。录像与片段这条链路已经实测打通（事件入库 → 截片段落盘 → `/api/events/{id}/clip/file` 返回 200 video/mp4），但录像文件并没有写进 `recordings` 表，那部分要等后台录制服务接。

## 8. 相关文档

| 文档 | 内容 |
|---|---|
| `docs/contracts/mqtt_topics.md`、`api.md`、`db_schema.md` | 协议与数据契约 |
| `simulator/README-simulator.md` | 模拟器本机运行、虚拟设备、AI 事件发生器、测试命令 |
| `simulator/tests/test_plan.md` | 测试计划与 9 类场景覆盖对照、前端验收清单 |
| `scripts/README-media.md` | 录像分段、事件片段截取、超期录像清理（FFmpeg） |
| `docs/test_report_template.md` | 测试报告模板（填数即用） |
| `docs/presentation-outline.md` | 答辩 PPT 页级框架 + 常见追问答案 |
