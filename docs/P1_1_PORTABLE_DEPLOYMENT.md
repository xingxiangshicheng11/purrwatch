# PurrWatch P1.1 跨设备便携部署与运维指南

本指南面向 Windows 部署端（Docker + 桌面 PyTorch AI）与树莓派端（既有虚拟环境 + NCNN 模型 + 摄像头/RTSP/心跳/LCD 可选），不引入 P1.3 异步 RTSP 实验改动，不修改组员 Backend/Frontend/Simulator 核心业务逻辑，保持行为 A、MQTT/ROI/称重融合契约及个体身份识别默认关闭。

> **文档状态说明（2026-12-29 同步 `team/main@c895cd9` 后）**：本分支已通过普通 merge 合入团队主干 #50/#51/#52/#54/#55/#56，完整保留组员新增功能与测试，同时保留 P1.1 跨设备部署能力。第 12、13 章中基于合并前 `b23fc2d` 的录像测试与限制属于历史记录（日期保持原样）；当前主干已实现连续自动录像、分段增量登记、当天录像回放与刷新、录像依赖检查，这些属于团队主干成果，不是本 P1.1 新开发。最新统一说明、Python/依赖/端口约定及组员快速部署指南见第 14 节。

## 1. 系统架构与设备分工

```text
┌───────────────────────── Windows 电脑 ─────────────────────────┐
│ 一键脚本 deploy/portable/windows/                               │
│  ├─ Docker Compose（复用 deploy/docker-compose.yml）            │
│  │   ├─ Mosquitto (1883)                                       │
│  │   ├─ Backend FastAPI (8001，便携默认) + SQLite(data/) + storage/       │
│  │   ├─ Frontend Nginx (8080)                                  │
│  │   └─ MediaMTX RTSP 8554 / HLS 8888                          │
│  └─ 桌面 PyTorch AI（复用既有 Python 环境 + YOLO26n 权重）       │
│       └─ app.main -> MQTT pet/ai/<camera>/tracking|zone|event   │
└─────────────────────────────────────────────────────────────────┘
             ▲ MQTT / RTSP 推流 / 心跳 HTTP            │ 浏览器 HLS/WS
             │                                          ▼
┌────────────┴──────────── 树莓派（或同网段设备） ──────┐   ┌──────────────┐
│ deploy/portable/pi/purrwatch-ctl.sh                  │   │ 手机/电脑浏览器 │
│   ├─ 摄像头采集 -> FFmpeg RTSP 推流（Progress 双指标） │   └──────────────┘
│   ├─ scripts/portable/pi_worker.py（PiDetector/VideoSource/│
│   │   FramebufferDisplay 可选/pipeline.run，行为 A）   │
│   ├─ 摄像头心跳（后端未启动时等待/重试）                │
│   └─ 复用 ~/purrwatch_pi_runtime/.venv + NCNN 640 模型  │
└───────────────────────────────────────────────────────┘
```

- **Windows**：运行 Mosquitto/Backend/Frontend/MediaMTX（Docker Compose）、可选桌面 PyTorch AI、诊断与启停脚本。
- **树莓派**：复用已验证 OV5647 采集/NCNN/ByteTrack/Python 运行时/模型；便携 launcher 只新增独立部署目录/服务名，不重装依赖、不改驱动/系统配置、不覆盖旧 launcher 与旧用户级 `purrwatch-visual.service`。
- **模型**：桌面 PyTorch `best.pt` 与树莓派 NCNN FP16 640 目录均通过清单 SHA256 校验，权重不入库、不重复下载。
- **LCD**：可选；有屏用 `/dev/fb0`（480×320 RGB565，先用 `cat /proc/fb` 确认），无屏用 `--display off`/`PURRWATCH_PI_DISPLAY=off`。

## 2. 配置优先级与模板

统一优先级（高 → 低）：

1. **CLI 参数**（如 `-BackendPort`、`--rtsp-url`、`--display`）；
2. **进程环境变量**（已有 `PURRWATCH_*`，如 `PURRWATCH_MQTT_HOST`、`PURRWATCH_API_BASE`、`PURRWATCH_AI_PYTHON`、`PURRWATCH_PI_*`）；
3. **树莓派已有 `local.json`**（默认只读复用 `~/purrwatch-launcher/local.json` 或隔离副本 `deploy/portable/pi/local.json`；也兼容 `PURRWATCH_PI_LOCAL_JSON`）；
4. **仓库根 `.env`**（已有本地配置，已在 `.gitignore` 忽略）；
5. **已有 YAML 配置**（`ai-service/configs/*.yaml`、`deploy/portable/pi/pi_cam_bowls.yaml` 模板）；
6. **模板默认值**。

- 模板文件：
  - `deploy/portable/deploy.env.example`：部署变量模板（复用现有 `PURRWATCH_*`，不新建冲突体系）
  - `deploy/portable/pi/local.example.json`：树莓派连接参数模板（示例 IP 仅为占位，需替换）
  - `deploy/portable/pi/pi_cam_bowls.yaml`：行为 A/身份关闭的 AI 配置模板
  - `deploy/portable/model_manifest.json`：模型清单与真实 SHA256
- 不要把真实 `.env`、`local.json`、密码、Token、本地 YAML、`storage/portable/` 提交 Git（已在 `.gitignore` 忽略）。
- 服务端既有变量 `PURRWATCH_DB_PATH`、`PURRWATCH_STORAGE_DIR`、`PURRWATCH_MQTT_*`、`PURRWATCH_MEDIA_HLS_BASE`、`PURRWATCH_SECRET_KEY` 等完全沿用 `backend/app/config.py` 与 `.env.example`。

## 3. Windows 首次安装

在仓库根目录（脚本自动定位，也可设置 `PURRWATCH_ROOT`）：

```powershell
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1
# 如需要安装/验证桌面 PyTorch AI 依赖（PyTorch 较大，仅在缺少 AI 环境时使用）：
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithAI
# 可选：检查/安装录像测试依赖（FFmpeg、ffprobe、httpx；不会启动录像）：
# 请在普通（非管理员）PowerShell 中运行，FFmpeg 使用 winget 用户范围安装
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithRecording
# 已有 AI 环境（如 Conda）时优先复用，不重复安装：
$env:PURRWATCH_AI_PYTHON = "C:\path\to\existing\python.exe"
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1
```

`install.ps1` 行为：
- 查找 Python（`-PythonExe` > `PURRWATCH_PYTHON` > `.venv` > PATH），优先复用已装 `backend/requirements.txt` 的环境；缺失时才创建 `.venv` 并安装；
- 检查 Node/npm；已有 `frontend/node_modules` 时跳过 `npm ci/install`；
- 检查 Docker Desktop、Docker Compose 与 Docker daemon 是否就绪（不强制结束其他进程）；
- 检测/复用已有桌面 AI 环境（`-AiPython`/`PURRWATCH_AI_PYTHON`/当前环境），默认不重复安装 PyTorch，`-WithAI` 才安装 `requirements-heavy.txt`；
- **可选录像依赖（不默认安装、不启动录像）**：
  - 始终检查并复用已有 `ffmpeg`、`ffprobe`（PATH 或 WinGet 用户包目录）和实际执行 `scripts\media_pipeline.py` 的 Python 环境中的 `httpx`；已存在时不重复安装；
  - 基础部署（不带 `-WithRecording`）缺少上述依赖时仅输出警告，不影响基础部署退出码；
  - `-WithRecording` 时：缺少 FFmpeg/ffprobe 才通过 `winget install --id Gyan.FFmpeg -e --scope user` 安装；若当前 PowerShell 是管理员上下文，会拒绝执行 `--scope user` 并提示改用普通（非管理员）PowerShell 或手工安装，避免管理员上下文冲突；
  - FFmpeg 安装完成后会明确提示 **PATH 刷新要求**：关闭并重新打开 PowerShell（或注销/重新登录）后再运行 `install.ps1` / `diagnose.ps1` / `scripts\media_pipeline.py`；
  - 缺少 `httpx` 且带 `-WithRecording` 时，按 `scripts/requirements.txt`（主干 #56 统一声明 `httpx>=0.27`）将 `httpx` 安装到实际执行录像脚本的 Python 环境；`install.ps1` 与 `diagnose.ps1` 共用 `_common.ps1` 的 `Resolve-PurrWatchRecordingPython`（`-RecordingPython` > `PURRWATCH_RECORDING_PYTHON` > 普通终端 PATH 的 `python` > `PURRWATCH_PYTHON` > 仓库 Python 解析器），并打印该解释器路径；后续手动录像请使用该解释器或将其加入 PATH/激活对应 `.venv`；
- 调用 `scripts/portable_cli.py models verify` 校验模型 SHA256，缺失/不一致给出明确提示。
- **“不默认启动录像”范围**：仅指 P1.1 便携 `deploy/portable/windows/start.ps1` 不启动录像；不限制团队 `deploy/demo.ps1`（主干 #54/#56 后默认自动录像，可用 `-SkipRecord` 关闭）。

## 4. 模型部署与校验

模型清单：`deploy/portable/model_manifest.json`（真实文件计算）：

| 逻辑名 | 文件 | 大小 | SHA256 |
|---|---|---|---|
| `desktop_yolo26n_cat_pt` | 桌面 PyTorch 权重（如 `best.pt` / `yolo26n_cat.pt`） | 5,451,909 | `86c02f106be86ed2eb5f153d257c0efa214fbe3935eda1af655da6b6e34bdf56` |
| `pi_yolo26n_cat_ncnn_fp16_640` | `metadata.yaml` | 448 | `26479c15874ff872b652c86a0f89892ebe4359f09e8bcc9dda84085af9d08621` |
| 同上 | `model.ncnn.param` | 26,392 | `a95fa2e5a90332645b2dcb1a7fa1b2782fe890b73a761e5cbff59e5f9ce5b3ff` |
| 同上 | `model.ncnn.bin` | 4,897,748 | `eefa86fa54a1fd2a2b2d55983d0d0893e0729521eebd564ed1677d1a67da9f4c` |

放置与复用规则（避免重复下载，不提交 Git）：
- 通过环境变量指定：`PURRWATCH_DESKTOP_WEIGHTS`/`PURRWATCH_AI_WEIGHTS`、`PURRWATCH_PI_MODEL_DIR`/`PURRWATCH_NCNN_MODEL_DIR`；
- 或放置到仓库/上级工作区常见候选位置（脚本自动搜索，不依赖个人绝对路径）：
  - 桌面权重：`ai-service/weights/yolo26n_cat.pt`、`ai-service/weights/best.pt`、上级工作区 `runs/cat_detection/yolo26n_coco/weights/best.pt`、`weights/yolo26n_cat.pt` 等；
  - Pi NCNN：`~/purrwatch_pi_runtime/models/yolo26n_cat_ncnn_fp16_640`、上级工作区 `deployment/raspberry_pi_runtime/models/...`、`deployment/raspberry_pi_lightweight_pipeline/models/...` 等。
- 校验命令：

```powershell
python scripts\portable_cli.py models list
python scripts\portable_cli.py models verify
python scripts\portable_cli.py models verify --json storage\test\models.json
```

- 缺少模型/大小或 SHA256 不一致时退出码非 0，并显示期望/实际值；不会自动下载或修改模型文件。修改模型元数据会改变 SHA256，不在部署阶段改写模型。

## 5. 树莓派首次配置

### 5.1 只读检查（先执行，不覆盖旧程序/配置/模型/虚拟环境）

```bash
cat /proc/fb
systemctl --user status purrwatch-visual.service --no-pager
systemctl --user cat purrwatch-visual.service
ls -la ~/purrwatch-launcher
sed -n '1,260p' ~/purrwatch-launcher/purrwatch_service.py
grep -n -E 'Progress|out_time_us|frame' ~/purrwatch-launcher/purrwatch_service.py || true
ls -la ~/purrwatch_pi_runtime/.venv/bin/python
find ~/purrwatch_pi_runtime ~/purrwatch_pi_lightweight_pipeline_eval -maxdepth 4 \
  \( -name metadata.yaml -o -name model.ncnn.bin \) -print
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / "purrwatch-launcher/local.json"
print("local.json exists:", p.exists())
if p.exists():
    d = json.loads(p.read_text(encoding="utf-8"))
    def redact(o, k=""):
        if isinstance(o, dict):
            return {kk: redact(v, kk) for kk, v in o.items()}
        if isinstance(o, list):
            return [redact(v, k) for v in o]
        if any(s in k.lower() for s in ("pass", "token", "secret", "pwd", "key")):
            return "***"
        return o
    print(json.dumps(redact(d), ensure_ascii=False, indent=2))
PY
```

### 5.1.1 已确认的树莓派实机环境（2026-12-29 用户提供）

- IP `10.205.254.4`，用户 `jizhi`，Debian 13 aarch64，可用内存约 1.5 GiB，CPU 温度 61.3°C，`throttled=0x0`；
- LCD `/dev/fb0` (`fb_ili9486`)；`Linger=yes`；旧用户级 `purrwatch-visual.service` 为 `inactive`、`disabled`；当前无 `rpicam-vid`/`ffmpeg`/Python AI 运行进程；
- 已有虚拟环境中 `cv2`、`ncnn`、`picamera2`、`yaml`、`paho.mqtt.client` 均可正常导入；
- 实机 NCNN 640 模型 3 个文件 SHA256 与 `deploy/portable/model_manifest.json` **完全一致**：
  - `model.ncnn.bin` `eefa86fa54a1fd2a2b2d55983d0d0893e0729521eebd564ed1677d1a67da9f4c`
  - `model.ncnn.param` `a95fa2e5a90332645b2dcb1a7fa1b2782fe890b73a761e5cbff59e5f9ce5b3ff`
  - `metadata.yaml` `26479c15874ff872b652c86a0f89892ebe4359f09e8bcc9dda84085af9d08621`

> 说明：开发机当前 `ssh -o BatchMode=yes jizhi@10.205.254.4` 返回 `Permission denied (publickey,password)`，需要交互式密码；未尝试绕过认证，也未向树莓派写入任何文件。请先手动执行下文只读命令/SCP 获取旧 launcher 源码与配置结构，再由开发侧完成旧/新 launcher 对比与最终隔离部署。本项目提供的 `scripts/portable/pi_launcher.py`/`pi_worker.py` 是按已确认接口（`PiDetector/VideoSource/FramebufferDisplay/pipeline.run`、`local.json`、`Progress.update` 同时检查 `frame` 与 `out_time_us`）实现的便携版本，**待实机验收后再切换**，不替代旧版回滚基线。

#### 手动只读获取旧 launcher（交互式密码，不复制凭据/状态/日志）

```powershell
# 1) 先只读列出 ~/purrwatch-launcher 中文件（排除凭据/日志/状态；输入 SSH 密码）
ssh jizhi@10.205.254.4 "find ~/purrwatch-launcher -maxdepth 3 -type f ! -name 'local.json' ! -name '*.log' ! -name '*.pid' ! -name '*.state' ! -name '*.db' ! -name '*.sqlite*' ! -name '.env*' ! -name '*token*' ! -name '*secret*' -printf '%P\n' | sort"

# 2) 仅从上面列表中挑选明确需要的 Python / Shell / 测试 / systemd 模板 / 文档文件，逐个复制到本地暂存目录
$stage = "C:\Users\31384\AppData\Local\Temp\opencode\pi_launcher_readonly"
New-Item -ItemType Directory -Force -Path $stage | Out-Null
scp jizhi@10.205.254.4:~/purrwatch-launcher/purrwatch_service.py "$stage\"
# 例：实机有 start_purrwatch.sh / stop_purrwatch.sh / status_purrwatch.sh / README.md / *.service 时逐个 scp：
# scp jizhi@10.205.254.4:~/purrwatch-launcher/<脚本名>.sh "$stage\"
# scp jizhi@10.205.254.4:~/purrwatch-launcher/<文档或模板名> "$stage\"
# 禁止复制：local.json（完整）、任何密码/Token 文件、*.log、*.pid、*.state、*.db、.env*
```

路径核实只读命令（一并返回结果）：

```bash
readlink -f ~/purrwatch_pi_runtime/.venv/bin/python
find ~/purrwatch_pi_runtime ~/purrwatch_pi_lightweight_pipeline_eval -maxdepth 5 \
  \( -name tracker_standalone.py -o -name metadata.yaml -o -name model.ncnn.bin -o -name 'local*.yaml' \) -print
systemctl --user cat purrwatch-visual.service
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / "purrwatch-launcher/local.json"
if p.exists():
    d = json.loads(p.read_text(encoding="utf-8"))
    def redact(o, k=""):
        if isinstance(o, dict):
            return {kk: redact(v, kk) for kk, v in o.items()}
        if isinstance(o, list):
            return [redact(v, k) for v in o]
        if any(s in k.lower() for s in ("pass", "token", "secret", "pwd", "key")):
            return "***"
        return o
    def shape(o):
        if isinstance(o, dict):
            return {k: shape(v) for k, v in o.items()}
        if isinstance(o, list):
            return [shape(v) for v in o]
        return type(o).__name__
    print("keys:", json.dumps(shape(d), ensure_ascii=False))
    print("redacted:", json.dumps(redact(d), ensure_ascii=False))
PY
```

### 5.2 部署与启动（不重装依赖/不覆盖旧目录）

建议将本仓库复制/解压到树莓派**独立目录**（例如 `~/purrwatch_p1_1_deployment`，不要覆盖 `~/purrwatch_p1_scope_edge`、`~/purrwatch-launcher`、`~/purrwatch_pi_runtime`、`~/purrwatch_pi_lightweight_pipeline_eval`）。复用已有依赖与模型：

```bash
# 在独立仓库目录执行；复用 ~/purrwatch_pi_runtime/.venv 与已有 NCNN 640 模型
bash deploy/portable/pi/purrwatch-ctl.sh show-config
bash deploy/portable/pi/purrwatch-ctl.sh run      # 前台运行/调试（等价 systemd 使用方式）
# 或后台运行（SSH 断开后继续）：
bash deploy/portable/pi/purrwatch-ctl.sh start
bash deploy/portable/pi/purrwatch-ctl.sh status
bash deploy/portable/pi/purrwatch-ctl.sh stop
```

常用覆盖方式（命令行 > 环境变量 > `~/purrwatch-launcher/local.json` > 根 `.env` > YAML）：
- 连接参数：复用现有 `~/purrwatch-launcher/local.json`（脚本按常见字段读取 `camera_id/api_base/mqtt/rtsp/display/heartbeat`）；也可用环境变量 `PURRWATCH_API_BASE`、`PURRWATCH_MQTT_HOST/PORT/USERNAME/PASSWORD`、`PURRWATCH_PI_RTSP_URL`；
- 运行时：`PURRWATCH_PI_RUNTIME_SRC=~/purrwatch_pi_runtime`（或含 `pi_runtime/tracker_standalone.py` 的目录）；
- 模型：`PURRWATCH_PI_MODEL_DIR=~/purrwatch_pi_runtime/models/yolo26n_cat_ncnn_fp16_640`（或由模型清单自动定位/校验）；
- 显示：`--display auto|on|off`（`PURRWATCH_PI_DISPLAY`），`--framebuffer /dev/fb0`（`PURRWATCH_PI_FRAMEBUFFER`）；默认 `/dev/fb0`；
- 采集/推流命令：默认自动查找 `rpicam-vid`/`libcamera-vid` + `ffmpeg -progress pipe:1`；如实机已验证命令不同，用 `PURRWATCH_PI_CAMERA_CMD` / `PURRWATCH_PI_FFMPEG_CMD`（支持 `{rtsp_url}` 占位）或 `local.json` 的 `camera_command`/`ffmpeg_command` 覆盖；
- 认证/心跳：`PURRWATCH_TOKEN` 或 `PURRWATCH_USERNAME`/`PURRWATCH_PASSWORD`（不写入日志）；Windows Backend 未启动时心跳循环等待并自动重试；MQTT/RTSP 客户端重连；FFmpeg/相机进程退出或 `frame`+`out_time_us` 无进度时自动重启（有退避）。

### 5.3 防止新旧版本冲突

`start`/`run` 会先做只读冲突检查：若用户级 `purrwatch-visual.service` 仍在运行，或检测到旧 `purrwatch-launcher/purrwatch_service.py`/`purrwatch_p1_scope_edge` 进程，将拒绝启动。新版本验收前**不替换旧 `purrwatch-visual.service`**、不修改旧目录；旧 launcher 完整保留作为回滚基线。`stop` 只按 pidfile 且验证 `/proc/<pid>/cmdline` 属于本 `pi_launcher.py` 才发送信号，不会误杀无关进程。

### 5.4 开机自动启动与关闭自启（需先获得用户确认）

独立**用户级**服务名 `purrwatch-portable.service`（不碰旧 `purrwatch-visual.service`、不装系统级服务）：

```bash
# 仅当确认后执行：路径替换为本仓库独立部署路径
mkdir -p ~/.config/systemd/user
sed "s|__REPO_ROOT__|$PWD|g" deploy/portable/pi/purrwatch-portable.service.in \
  > ~/.config/systemd/user/purrwatch-portable.service
systemctl --user daemon-reload
systemctl --user start purrwatch-portable.service      # 手动启动
systemctl --user status purrwatch-portable.service --no-pager
# 开机自启（需要用户确认）：
systemctl --user enable purrwatch-portable.service
loginctl enable-linger "$USER"    # 用户未登录也保持用户级服务（系统配置变更，先确认）
# 关闭自启与停止：
systemctl --user disable --now purrwatch-portable.service
```

诊断脚本的 `systemd 服务状态` 检查会区分未安装（不适用）、运行中（通过）与异常（失败）；当前未在实机安装/启用。

## 6. 一键启动与停止（Windows）

```powershell
# 启动：复用团队 deploy/docker-compose.yml，使用独立项目名/容器前缀，不删除数据
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start.ps1
# 正式联调默认端口（与树莓派旧 local.json 对齐）：MQTT 1883 / Backend 8001 / Frontend 8080 / RTSP 8554 / HLS 8888
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start.ps1
# 如需自定义 IP/端口（仅在确认端口空闲后；不要与正式端口同时占用）：
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start.ps1 `
  -HostAddress 10.205.254.104 -MqttPort 1883 -BackendPort 8001 -FrontendPort 8080 -RtspPort 8554 -HlsPort 8888
# 停止：只停止本项目容器与便携启动的桌面 AI，不执行 down -v，不删除容器/数据卷/data/storage
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1 -StopAIOnly
# 状态查询 / 一键诊断
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\status.ps1
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1 -JsonPath storage\test\diag.json
```

- 启动前检查 Docker Desktop/Compose/daemon；端口占用时给出占用服务/端口/处理建议并退出，不强制结束其他程序；只操作独立 Compose 项目与容器前缀，不影响其他 Docker 项目。
- 远端 IP 配置：`-HostAddress`、`-PublicHost` 或根 `.env` 的 `PURRWATCH_HOST`/`PURRWATCH_PUBLIC_HOST`；`PURRWATCH_MEDIA_HLS_BASE` 为浏览器访问 HLS 的基址。
- 桌面 PyTorch AI 单独启动/停止：

```powershell
# 复用已有 AI Python 环境（不设置时自动探测含 torch/ultralytics/cv2 的环境）
$env:PURRWATCH_AI_PYTHON = "C:\path\to\ai\python.exe"
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start-ai.ps1 `
  -Source "rtsp://127.0.0.1:8554/cam_bowls" -Device cpu
# 离线 dry-run（不连 MQTT，输出 JSONL）：
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start-ai.ps1 `
  -Source "path\to\video.mp4" -Device cpu -DryRun -MaxFrames 100 -Jsonl storage\test\ai.jsonl -Foreground
```

`start-ai.ps1` 通过 `scripts/portable_cli.py ai-config` 从现有模板/本地 YAML 生成 `storage/portable/windows/ai_config.yaml`（不修改模板、本地运行文件不入库），写入校验通过的模型绝对路径，保留行为 A/身份关闭配置；日志和 pidfile 写入 `storage/portable/windows/`。

## 7. 一键诊断（Windows 与树莓派）

```powershell
# Windows 基础部署诊断（缺少录像依赖仅警告）
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1 -JsonPath storage\test\windows_diag.json
# Windows 录像模式诊断（FFmpeg/ffprobe/httpx 缺失或录像存储目录不可写判为失败）
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1 -WithRecording -JsonPath storage\test\windows_diag.json
# 等价的 Python CLI 参数：--require-recording（兼容别名 --with-recording）
# python scripts\portable_cli.py diagnose --platform windows --require-recording
# 树莓派（含 API 查询时设置 PURRWATCH_TOKEN 或账号/密码环境变量；不打印凭据）
bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://<windows-ip>:8001 --json storage/test/pi_diag.json
```

诊断项包括：Python 版本/依赖、模型文件与 SHA256、YAML/local.json 配置有效性（行为 A/身份关闭检查）、IP 解析/网络连接、MQTT Broker（真实 MQTT CONNECT/CONNACK）、RTSP 服务（真实 RTSP OPTIONS）、HLS 播放列表、Backend `/health`、Frontend、端口监听、摄像头/AI/心跳（登录态 API，未提供 Token 时标为不适用）、systemd 用户服务、LCD（无屏/无 `/proc/fb` 标为不适用）、树莓派温度/内存/`vcgencmd get_throttled`。每项输出 `通过/警告/失败/不适用`，不会仅凭进程存在判定服务正常；输出前统一脱敏 URL 凭据、密码、Token。
- **Windows 录像依赖检查（可选）**：`录像依赖 FFmpeg/ffprobe`、`录像登记依赖 httpx`（检查当前执行诊断的 Python 环境并显示解释器路径）、`录像存储目录可写性`（`PURRWATCH_STORAGE_DIR` 或仓库 `storage/recordings`，用临时探针文件验证可写后删除）。
- 基础部署模式（不带 `-WithRecording`/`--require-recording`）缺少上述录像依赖或目录不可写时仅标记 **警告**，不阻断基础部署；启用录像模式时上述任一项不满足标记 **失败**，诊断退出码非 0。
- 录像依赖声明统一为 `scripts/requirements.txt`（`httpx>=0.27`）；`diagnose.ps1` 会把 `Resolve-PurrWatchRecordingPython` 解析的实际录像 Python 通过 `--recording-python` 传给 Python 诊断，检查该解释器中的 `httpx`（与 `install.ps1 -WithRecording` 及 `python scripts\media_pipeline.py`/`deploy/demo.ps1` 默认解释器一致）。

## 8. 更换组员电脑时的配置流程

1. 克隆/检出本分支到任意路径；脚本自动通过 `PURRWATCH_ROOT` 或向上查找 `deploy/docker-compose.yml`+`backend/requirements.txt` 定位项目根目录，无需修改写死路径。
2. 运行 `install.ps1` 检查并复用已有 Python/`.venv`/Node/Docker/AI 环境；
3. 通过以下任一方式复用已有配置（按优先级）：
   - 复制模板：`Copy-Item deploy\portable\deploy.env.example .env` 并填写机器相关 IP/端口/模型/AI Python 路径（`.env` 不入库）；或
   - 命令行参数覆盖端口/IP；或
   - 已有 YAML 配置：`PURRWATCH_AI_CONFIG=ai-service/configs/<本地配置>.yaml`（或 `start-ai.ps1 -BaseConfig ...`）；
   - 树莓派侧复用现有 `~/purrwatch-launcher/local.json`（或复制/修改 `deploy/portable/pi/local.example.json` 为未跟踪的 `deploy/portable/pi/local.json`）。
4. 模型优先复用已有文件：用环境变量指向原路径或放到清单候选位置；运行 `python scripts\portable_cli.py models verify` 确认 SHA256。
5. 运行 `diagnose.ps1`/`purrwatch-ctl.sh diagnose` 根据通过/警告/失败/不适用逐项排查；确认端口冲突后调整 `-MqttPort` 等参数（不要杀无关进程）。
6. 若从旧机器复制数据，只复制未入库的本地配置（`.env`、`local.json`、本地 YAML）与 `data/`/`storage/`（注意这是运行数据，按需迁移），不要复制 `.venv`/`node_modules`；新机器重新用 `install.ps1` 复用/安装依赖。

## 9. 有 LCD 与无 LCD 运行方式

- **有 LCD（实机 480×320 RGB565，确认 `/proc/fb` 为 fb0）**：
  `bash deploy/portable/pi/purrwatch-ctl.sh run --display on --framebuffer /dev/fb0`
  或环境变量 `PURRWATCH_PI_DISPLAY=on PURRWATCH_PI_FRAMEBUFFER=/dev/fb0`；诊断检查设备存在与尺寸色深，显示失败返回明确错误。
- **无 LCD（无屏模式）**：`--display off` 或 `PURRWATCH_PI_DISPLAY=off`，worker 不打开 framebuffer，其余采集/推流/AI/MQTT/心跳正常运行。
- **自动模式（默认 `auto`）**：`/dev/fb0` 存在且当前用户可写时启用显示，否则记录警告并使用无屏模式；不修改 LCD 驱动或系统配置。

## 10. 常见故障排查

| 现象 | 排查/处理 |
|---|---|
| PowerShell 执行脚本被禁止 | 使用 `powershell -ExecutionPolicy Bypass -File ...`；脚本为 UTF-8 BOM，兼容 Windows PowerShell 5.1 |
| Docker daemon 未就绪 | 启动 Docker Desktop，等待就绪后重试；脚本不会强制结束其他进程 |
| 端口被占用 | `diagnose.ps1`/`start.ps1` 会列出占用端口；修改 `-MqttPort/-BackendPort/-FrontendPort/-RtspPort/-HlsPort` 或 `.env`，不要杀无关进程 |
| 模型缺失/SHA256 不一致 | 设置 `PURRWATCH_DESKTOP_WEIGHTS`/`PURRWATCH_PI_MODEL_DIR` 指向真实模型，或放到候选目录；`models verify` 查看期望/实际 SHA256 |
| 桌面 AI 找不到 torch/ultralytics | 复用已有 Conda/venv 并设置 `PURRWATCH_AI_PYTHON`，或 `install.ps1 -WithAI`；`diagnose.ps1` 查看桌面 AI 依赖项 |
| Windows 缺少 FFmpeg/ffprobe 导致录像失败 | 在普通（非管理员）PowerShell 运行 `install.ps1 -WithRecording`（复用已有安装，不重复装；winget 用户范围安装）；安装后按提示关闭并重开 PowerShell 刷新 PATH，再跑 `diagnose.ps1 -WithRecording` |
| 录像自动登记失败提示 No module named httpx | 运行 `install.ps1 -WithRecording` 将 `httpx` 安装到实际执行录像脚本的 Python 环境（脚本会打印解释器路径），或执行 `"<该 python>" -m pip install httpx`；不要装到无关环境；诊断用 `diagnose.ps1 -WithRecording` |
| 录像存储目录不可写 | 检查部署根目录 `storage/` 与 Docker Backend 的 `../storage:/app/storage` 挂载是否为同一目录及当前用户权限；设置 `PURRWATCH_STORAGE_DIR` 时需与 Backend 一致 |
| Frontend 401/500/无法访问 | 检查 `http://<host>:<FrontendPort>/` 与 Backend `/health`；检查 CORS/HLS 基址环境变量 |
| HLS 404/无画面 | MediaMTX 正常但暂无推流：启动树莓派摄像头/FFmpeg 推流或使用测试流；检查 `PURRWATCH_MEDIA_HLS_BASE`/HLS 端口 |
| MQTT 连接失败 | 检查 Mosquitto 容器/端口、`PURRWATCH_MQTT_HOST/PORT/USERNAME/PASSWORD`；诊断使用真实 MQTT CONNECT 校验 |
| 树莓派摄像头/推流失败 | 查看 `storage/portable/pi/logs/camera.log` 与 `ffmpeg.log`；确认 `rpicam-vid`/`libcamera-vid`、RTSP URL、本地 `local.json`；可通过 `PURRWATCH_PI_CAMERA_CMD`/`PURRWATCH_PI_FFMPEG_CMD` 复用已验证命令 |
| 树莓派无进度/频繁重启 | 健康检查同时看 `frame` 与 `out_time_us`；检查 FFmpeg 日志、网络、摄像头和 `PURRWATCH_PI_PROGRESS_TIMEOUT`；保留已验证的 Progress 修复 |
| 心跳离线/后端未启动 | 心跳线程会在 Windows Backend 不可用时等待并自动重试；确认 `api_base`、账号或 `PURRWATCH_TOKEN`、`camera_id` 与后台一致（Token/密码不打印） |
| 旧版与新版本冲突 | 启动时冲突检查拒绝同时运行；先停止旧用户级 `purrwatch-visual.service`/旧 launcher，再启动便携版；验收前保留旧版 |
| LCD 无显示/花屏 | `cat /proc/fb` 确认 fb0；检查 `/sys/class/graphics/fb0/virtual_size` 与 `bits_per_pixel`；无屏环境使用 `--display off` |
| 树莓派温度/内存/降频 | `diagnose` 查看温度/内存/`vcgencmd get_throttled`；检查散热与电源适配器 |
| PowerShell 中文乱码 | `_common.ps1` 已设置控制台 UTF-8 与 `PYTHONIOENCODING`；如仍乱码可在终端执行 `chcp 65001` |
| 旧 `~/.purrwatch` 配置修改 | 便携启动只写 `storage/portable/`（已忽略），不改模板 YAML、不改旧 launcher/旧 local.json；确认 `.gitignore` 生效 |

## 11. 安全说明与回滚方法

### 11.1 安全

- 密码、Token、MQTT 凭据、本地 `.env`、`local.json`、本地 YAML、模型权重、视频、数据库与 `storage/portable/` 均不入库；模板只含占位/示例值。
- 诊断与日志统一脱敏 URL 中用户名/密码、`password/token/secret/Bearer`；本地运行时 YAML 含连接凭据时权限设为 600（POSIX）并位于已忽略的 `storage/portable/`。
- 不改动组员 Backend/Frontend/Simulator 核心逻辑、不修改 MQTT/ROI/称重融合/身份契约、不修改摄像头/LCD 驱动/系统配置；不修改云端/远端分支。
- 新树莓派便携服务使用独立名称 `purrwatch-portable.service` 与独立冲突检查；不覆盖旧 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、`~/purrwatch_pi_runtime`、模型和旧用户级服务。

### 11.2 回滚

- **Windows**：
  ```powershell
  powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1       # 停止容器（保留容器与 data/storage）
  powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1 -StopAIOnly
  # 删除便携测试容器（仅指定项目，不加 -v 不删数据卷；非必须）：
  docker compose -p purrwatch-portable -f deploy/docker-compose.yml down
  ```
  停止/回滚不会删除 `data/`、`storage/`、已有数据库或其他 Docker 项目；本地生成的 `storage/portable/` 可按需手动保留/清理，模板配置未被修改。
- **树莓派**：
  ```bash
  bash deploy/portable/pi/purrwatch-ctl.sh stop
  systemctl --user disable --now purrwatch-portable.service 2>/dev/null || true
  # 旧版本保持原样，直接用原有方式启动/确认：
  systemctl --user start purrwatch-visual.service 2>/dev/null || ~/purrwatch-launcher/start_purrwatch.sh
  ```
  便携版运行在独立目录/独立服务名；回滚只需停止便携服务并恢复旧版启动，不删除旧文件、不覆盖旧配置/模型/虚拟环境。若使用了独立仓库副本，可整体停用/移走该目录（保留证据）。
- **Git**：本分支改动未 push；如需放弃开发可在本地移除分支/worktree（需用户确认），不影响 P1.2/P1.3/原始 `purrwatch` 工作区。


## 12. 树莓派旧版 launcher 兼容性对比与正式部署步骤（P1.1 实机准备）

### 12.1 旧版 launcher 源码审计（只读暂存 9 个文件）

已读取只读暂存的旧版 launcher：`purrwatch_service.py`、`camera_heartbeat.py`、`purrwatch.sh`、`start_purrwatch.sh`、`status_purrwatch.sh`、`stop_purrwatch.sh`、`purrwatch-visual.service`、`README.md`、`test_launcher.py`。未读取/复制完整 `local.json`、密码、Token、日志或状态文件。

| 检查项 | 旧版实机 launcher（已核对源码） | P1.1 便携 launcher（修复后） | 兼容性结论 |
|---|---|---|---|
| 运行时/源码路径 | `~/purrwatch_pi_lightweight_pipeline_eval/src`（pi_runtime）、模型 `.../models/yolo26n_cat_ncnn_fp16_640`、旧 AI `~/purrwatch_p1_scope_edge`、venv `~/purrwatch_pi_runtime/.venv/bin/python` | 复用 `~/purrwatch_pi_runtime/.venv/bin/python`（保持虚拟环境路径，**不替换为 readlink 后的 `/usr/bin/python3.13`**）；runtime/model 自动搜索或环境变量指定；新 AI 代码来自 `~/purrwatch_p1_1_deployment/ai-service`；旧 edge 配置只读复用 | 已对齐（不覆盖旧目录/环境/模型） |
| 配置字段/迁移 | `local.json` 字段：`host/username/password/api_port/mqtt_port/rtsp_port/camera_id/framebuffer`；0600；API 8001、MQTT 1883、RTSP 8554、`/dev/fb0` | 自动只读复用 `~/purrwatch-launcher/local.json`，完整映射上述 8 字段并派生 `api_base=http://host:api_port`、`rtsp_url=rtsp://host:rtsp_port/camera_id`、`mqtt_host=host`；`show-config` 脱敏，不打印/复制密码；POSIX 下权限过宽拒绝/告警 | 已对齐，无需重新输入配置 |
| AI 配置文件 | `~/purrwatch_p1_scope_edge/configs/p1_cam_bowls.yaml`（只读加载后覆盖运行参数，校验 camera_id 一致） | 默认优先只读复用同一旧 edge YAML（存在时），否则使用内置便携模板；解析输出写入新目录 `storage/portable/pi/pi_runtime_config.yaml`（0600），不改旧配置；校验 camera_id 一致 | 已对齐 |
| AI 运行参数 | 覆盖 source=RTSP、rtsp_transport=tcp、device=cpu、infer_fps=2.0、identity=false、mqtt enabled/host/port、feeding=false、全部 anomalies=false（实机临时测试口径）、output=null；PiDetector 4 线程；FramebufferDisplay | 默认 `infer_fps=2.0`、`device=cpu`、TCP、`identity.enabled=false`、MQTT enabled/host/port、`feeding.enabled=false`、`output=null`；**正式默认 `event_profile=behavior_a`**（feeding/zone_intrusion 关闭，保留 YAML 中 prolonged_stay/cat_conflict/abnormal_activity 等正式纯视觉异常）；`legacy_test`（全部 AI anomalies 关闭）仅作为显式调试模式通过 `--event-profile legacy_test` 选择；`config` 沿用 YAML；线程默认 4 | 已按正式行为 A 默认对齐 |
| 摄像头采集参数 | `rpicam-vid -t 0 --width 640 --height 480 --framerate 30 --codec h264 --inline --nopreview -o -` | 默认命令参数与旧版完全一致；无 `rpicam-vid` 时回退 `libcamera-vid`；支持 `PURRWATCH_PI_CAMERA_CMD` 覆盖 | 已完全对齐 |
| FFmpeg 推流参数 | `ffmpeg -nostdin -hide_banner -loglevel warning -nostats -progress pipe:1 -stats_period 1 -f h264 -r 30 -i pipe:0 -c:v copy -f rtsp -rtsp_transport tcp <rtsp_url>` | 默认参数与旧版完全一致（含 `-nostdin/-stats_period 1/-r 30/pipe:0/-c:v copy`），stdout 管道解析 progress，stderr 写日志文件；支持 `PURRWATCH_PI_FFMPEG_CMD` 覆盖 | 已完全对齐 |
| Progress 健康检查 | `Progress.update` 同时跟踪 `frame` 与 `out_time_us`，仅严格递增计为进展；`stream_healthy=camera/ffmpeg 存活 && progress.age()<8s`；启动 25s 后仍无进展重启推流；UI/心跳/AI 仅在 stream_healthy 时工作 | `ffmpeg_progress.Progress` 复刻上述语义（含字符串行输入、`frame/out_time_us` 双指标、8s 超时、`age()=inf` 初始未就绪）；`PublisherProcess` 实现 25s 启动宽限、存活+进展判断与 5s 重试 | 已完全对齐并保留既有修复 |
| 心跳机制 | 登录 `POST /api/auth/login`，仅当推流健康时调用既有 `camera_heartbeat.py --once`；token 通过环境变量传递，不写命令行；失败清 token；间隔 10s；推流不健康不发送，后端 30s 超时判离线 | 直接等价 HTTP 心跳（相同登录与 `/api/cameras/<id>/heartbeat` payload/Authorization），仅当推流健康时发送；token 存内存不写日志/命令行；失败按凭据情况清 token；间隔默认 10s；后端不可用时等待重试；仍保留团队 `scripts/camera_heartbeat.py` 在包内 | 行为对齐（不依赖子进程传 token） |
| 断线恢复 | 推流进程退出/无进展 5s 后重启（同时停 AI 再重启）；AI 退出 5s 后重启；AI 写 `ai_progress.json`（pid/frames/monotonic，每 2s），超过 60s 新帧则重启 AI | 推流失败/无进展停止并 5s 后重启，同时停止 AI 并在推流健康后重启；AI 退出 5s 后重启；`pi_worker.py` 以 0600 原子写 `ai_progress.json`（pid/frames/monotonic，每 2s，独立于 LCD 模式），AI 超过 60s 无新帧重启；状态文件包含旧字段 | 已完全对齐 |
| LCD 显示 | 旧版强制 `FramebufferDisplay(c["framebuffer"])`，preflight 要求 `/dev/fb0` 可写 | 默认 `auto`（实机 `/dev/fb0` 可写则启用显示）；`--display on` 强制并校验可写，`off` 无屏运行；`framebuffer` 复用 `local.json` 的 `/dev/fb0` | 兼容有屏 + 新增无屏能力 |
| 行为 A/事件 | 实机关闭 Re-ID、feeding 与全部 anomalies（临时测试口径），仍发布 tracking/zone 并接收后台 ROI；后端融合仍生成事件，无 AI 重复 event | **正式默认 `behavior_a`**：`identity.enabled=false`、`feeding.enabled=false`、`anomalies.zone_intrusion.enabled=false`，保留配置中的 prolonged_stay/cat_conflict/abnormal_activity 独立视觉异常；仍发 tracking/zone 并接收 ROI；`legacy_test` 仅显式调试选择；不修改 Backend/MQTT/ROI/称重融合 | 已对齐正式行为 A 契约 |
| 进程退出/资源释放 | `stop_process`：terminate 后 wait 5s，超时 kill 再 wait；`stop_stream` 依次停 AI/ffmpeg/camera；systemd `KillMode=control-group`、`UMask=0077`、`Restart=on-failure`、`RestartSec=5` | `_stop_process` 相同 terminate→5s→kill；停止顺序 AI→ffmpeg/camera；PID/进度文件清理；独立用户级 `purrwatch-portable.service` 模板含 `KillMode=control-group`、`UMask=0077`、`Restart=on-failure`、`RestartSec=5`、`StartLimitIntervalSec=0`；只识别本 launcher PID/命令行，不杀无关进程 | 已对齐（新服务独立命名） |
| 旧服务/目录保护 | 旧 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、旧 `purrwatch-visual.service` 为回滚基线 | 新代码只部署到 `~/purrwatch_p1_1_deployment`；不写旧目录/旧 local.json/旧服务；启动冲突检查识别旧服务 active、旧 `purrwatch_service.py` 进程、旧 cwd、LCD `/dev/fb0` 占用，冲突拒绝启动 | 满足隔离要求 |

### 12.2 配置迁移（不重复输入，不泄露账号密码）

- 新 launcher 默认只读使用已有 `~/purrwatch-launcher/local.json`（或 `PURRWATCH_PI_LOCAL_JSON` 指定）；无需再执行 `setup` 输入账号密码，也不复制/输出/提交该文件。
- 旧字段自动映射：
  - `host` → API/MQTT/RTSP 共用主机（除非显式设置 `PURRWATCH_MQTT_HOST` / `--api-base` / `--rtsp-url`）；
  - `api_port` → `http://host:api_port`（旧实机 8001）；
  - `rtsp_port` + `camera_id` → `rtsp://host:rtsp_port/camera_id`；
  - `mqtt_port` → MQTT 端口；
  - `framebuffer` → LCD 设备（旧 `/dev/fb0`）；
  - `username`/`password` → 仅用于后端登录/心跳，内存使用，不写入浏览器/日志/命令行，也不写入运行时 YAML（运行时 YAML 仅 MQTT 凭据如存在，0600，位于已忽略 `storage/portable/`）。
- **正式行为 A 默认**：不传 `--event-profile` 时默认 `behavior_a`；`legacy_test` 必须在调试时显式传 `--event-profile legacy_test`（或设置 `PURRWATCH_PI_EVENT_PROFILE=legacy_test`），不会作为默认；一键脚本/systemd 模板/配置模板均遵循默认 `behavior_a`。
- **AI 代码来源保证**：`pi_worker.py` 只导入新部署目录内 `ai-service/app`，启动时校验 `app.__file__` 位于 `~/purrwatch_p1_1_deployment/ai-service/app` 下，不会误用旧 `~/purrwatch_p1_scope_edge` 的 app 源码；旧 edge 仅只读复用 YAML 配置，模型/venv/运行时也只读复用。
- **Windows 正式端口匹配**：便携 Compose 默认 Backend **8001**（与树莓派旧 local.json `api_port=8001` 一致）、MQTT 1883、Frontend 8080、RTSP 8554、HLS 8888；团队 `deploy/docker-compose.yml` 在环境变量未设置时仍保持原默认 8000，不影响既有用法。
- 验证命令（只读脱敏；确认 `api_base`、`rtsp_url`、`mqtt_host`、`framebuffer`、`password=***`）：

```bash
cd ~/purrwatch_p1_1_deployment
bash deploy/portable/pi/purrwatch-ctl.sh show-config
```

### 12.3 独立部署包上传、解压与验收命令（等待用户确认后执行）

已生成独立部署包（本地默认位于 `storage/portable/dist/`，不入库）：

- 文件：`purrwatch_p1_1_deployment_20261229.tar.gz`
- 校验：`purrwatch_p1_1_deployment_20261229.tar.gz.sha256`（真实文件 SHA256 见 `docs/P1_1_PORTABLE_DEPLOYMENT_REPORT.md` 第 10 节）
- 包内容仅包含 `ai-service/app`、`ai-service/configs` 模板、`scripts/portable*`、`scripts/camera_heartbeat.py`、`deploy/portable/pi` 与 `deploy/portable/model_manifest.json`、部署指南；**不包含**模型权重、视频、数据库、`.env`、`local.json`、日志/状态、虚拟环境、node_modules。

Windows PowerShell 上传（会提示输入 jizhi 密码）：

```powershell
$dist = "E:\English file\pet visual model\team_integration\purrwatch_p1_1_deployment\storage\portable\dist"
$pkg  = "purrwatch_p1_1_deployment_20261229.tar.gz"
Get-FileHash -Algorithm SHA256 (Join-Path $dist $pkg)
scp (Join-Path $dist $pkg) jizhi@10.205.254.4:~/
scp (Join-Path $dist "$pkg.sha256") jizhi@10.205.254.4:~/
```

树莓派解压/校验/配置（**不覆盖 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、原有模型与虚拟环境**）：

```bash
cd ~
# 校验失败必须停止（不继续解压/启动）
if ! sha256sum -c purrwatch_p1_1_deployment_20261229.tar.gz.sha256; then
  echo "SHA256 校验失败，已停止"; exit 1
fi
# 目标目录已存在必须停止（不覆盖旧目录）
if [ -e ~/purrwatch_p1_1_deployment ]; then
  echo "目标目录已存在，已停止（不覆盖旧目录）"; exit 1
fi
mkdir -p ~/purrwatch_p1_1_deployment
tar -xzf purrwatch_p1_1_deployment_20261229.tar.gz -C ~/purrwatch_p1_1_deployment
cd ~/purrwatch_p1_1_deployment

# 只读查看配置解析（复用 ~/purrwatch-launcher/local.json；确认 password 为 ***）
bash deploy/portable/pi/purrwatch-ctl.sh show-config

# 只读诊断（确认虚拟环境/模型 SHA256/runtime/旧 edge 配置/LCD；有登录态查询时可设 PURRWATCH_TOKEN）
bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://10.205.254.104:8001
```

启动/停止/状态/日志/验收：

```bash
# 后台启动（SSH 断开后继续；默认复用旧 venv 路径、旧 local.json、旧 edge 配置、NCNN 模型、/dev/fb0）
bash deploy/portable/pi/purrwatch-ctl.sh start
sleep 15
bash deploy/portable/pi/purrwatch-ctl.sh status
tail -n 80 storage/portable/pi/logs/camera.log storage/portable/pi/logs/ffmpeg.log storage/portable/pi/logs/worker.log

# 验收：Windows 侧观察 Backend /api/cameras/cam_bowls/tracking、HLS 播放、前端检测框、LCD；
# 确认 status 中 stream_healthy=true、camera_pid/ffmpeg_pid/ai_pid 存活、ai_frames_since_restart 增长、ai_frame_age_s 较小；
# SSH 退出后重连确认帧计数持续增长；无屏模式单独验证：
bash deploy/portable/pi/purrwatch-ctl.sh stop
bash deploy/portable/pi/purrwatch-ctl.sh start --display off
bash deploy/portable/pi/purrwatch-ctl.sh status
bash deploy/portable/pi/purrwatch-ctl.sh stop
# 恢复有屏自动模式
bash deploy/portable/pi/purrwatch-ctl.sh start
```

- 退出/回滚：`bash deploy/portable/pi/purrwatch-ctl.sh stop` 停止新服务拥有的 camera/ffmpeg/AI 子进程并清理 pid/进度文件；旧 `~/purrwatch-launcher` 与旧 `purrwatch-visual.service` 未被修改，旧服务保持 inactive/disabled，可按原方式回滚启动；如需回滚旧版：先停新 launcher，再按旧方式 `~/purrwatch-launcher/start_purrwatch.sh`（旧服务当前未启用自启，需手动启动）。
- systemd 独立用户级服务（**本轮不安装/不启用，需再次确认**）：按第 5.4 节复制模板到 `~/.config/systemd/user/purrwatch-portable.service`，将 `__REPO_ROOT__` 替换为 `/home/jizhi/purrwatch_p1_1_deployment`；`Linger=yes` 已满足 SSH 退出后运行；启用开机自启 `systemctl --user enable purrwatch-portable.service` 需用户另行确认。


## 13. Windows 手动录像测试流程（使用现有 scripts/media_pipeline.py）

> **历史基线说明（`b23fc2d`）**：本章 13.1–13.4 记录的是合并 `team/main@c895cd9` 之前、基于 `b23fc2d` 的手动录像测试流程与当时状态；其中“仅手动运行、录制结束才登记、不支持自动连续录像、前端仅回放昨天及更早”等是当时的历史缺口，不属于当前主干能力。合并后团队主干已实现连续自动录像、分段增量登记、当天回放与刷新（见第 14 节与 `deploy/README.md`，属团队主干成果）。P1.1 便携 `start.ps1` 仍**不默认启动录像**，该限制只针对 P1.1 便携脚本，不限制团队 `deploy/demo.ps1`（#54/#56 后默认自动录像，可用 `-SkipRecord` 关闭）。

### 13.1 前置依赖与诊断

1. 安装/复用录像依赖（普通非管理员 PowerShell；已安装的 FFmpeg/ffprobe/httpx 会复用，不重复安装）：

```powershell
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithRecording
# 若本次新安装了 FFmpeg：按脚本提示关闭并重新打开 PowerShell 刷新 PATH 后再继续
```

2. 录像模式诊断（缺少 FFmpeg/ffprobe/httpx 或录像目录不可写会判失败）：

```powershell
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1 -WithRecording
```

基础部署诊断 `diagnose.ps1`（不带 `-WithRecording`）在缺少录像依赖时只输出警告，不影响 P1.1 基础部署。`install.ps1` 会打印实际执行录像脚本的 Python 路径，后续命令请使用该解释器（或把该环境加入 PATH/激活对应 `.venv`）。

### 13.2 实际 Backend 端口（由 P1.1 配置解析，当前默认 8001）

- P1.1 便携 Compose 默认 Backend 端口为 **8001**（与树莓派旧 `local.json` 的 `api_port=8001` 对齐）；若通过 `-BackendPort`、`PURRWATCH_BACKEND_PORT` 或 `.env` 修改，以实际解析结果为准。
- 查看当前解析端口（只读）：

```powershell
python scripts\portable_cli.py compose --root . --json storage\test\compose.json
Get-Content storage\test\compose.json
# 或直接查看 start.ps1 / diagnose.ps1 输出的 Backend 端口
```

- 下方的 `--api-base http://127.0.0.1:8001` 需替换为实际解析到的 Backend 端口；不要使用团队 Compose 未覆盖时的 8000 替代端口。

### 13.3 手动录像测试命令（真实树莓派摄像头推流链路）

前提：P1.1 Windows 部署已运行（MediaMTX RTSP 8554、Backend 实际端口、本地 `storage/` 已挂载到 Backend），树莓派摄像头已推流到 MediaMTX 的 `cam_bowls` 路径。

```powershell
# 1) 取登录 Token（用现有账号；不要回显/提交真实 Token 或密码）
$login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/api/auth/login" `
  -ContentType 'application/json' -Body (@{ username = '<用户名>'; password = '<密码>' } | ConvertTo-Json)
$env:PURRWATCH_TOKEN = $login.access_token

# 2) 历史流程：手动录制 120 秒（2 个 60 秒分段），结束后才登记；当前主干已支持 --register-interval 增量登记（见第 14 节）
python scripts\media_pipeline.py record `
  --source rtsp://127.0.0.1:8554/cam_bowls `
  --camera-id cam_bowls `
  --segment 60 `
  --duration 120 `
  --register `
  --api-base http://127.0.0.1:8001
```

- **历史行为（b23fc2d）**：录制结束（FFmpeg 退出）后脚本才将临时分段改名到 `storage/recordings/cam_bowls/<YYYY-MM-DD>/cam_bowls_<YYYYMMDD_HHMMSS>.mp4`，写入当天 `segments.csv`，并通过 `--register` 调 `POST /api/recordings`；当时不提供自动重连/常驻守护。当前主干 #56 已支持 `--register-interval` 增量登记与 `--auto-restart` 持续录像，见第 14 节。
- 若使用非 PATH 中的录像 Python 解释器，请将命令中的 `python` 替换为 `install.ps1` 打印的完整路径（或改用 `-RecordingPython` 指定）。
- Token 仅通过环境变量 `PURRWATCH_TOKEN` 传入，脚本不打印 Token；不要把真实 Token、密码、数据库或录像提交 Git。

验收（只读）：

```powershell
$h = @{ Authorization = "Bearer $env:PURRWATCH_TOKEN" }
$today = (Get-Date).ToString('yyyy-MM-dd')
Invoke-RestMethod -Headers $h "http://127.0.0.1:8001/api/recordings?camera_id=cam_bowls&date=$today"
# 期望分段 available=true、play_url=/api/recordings/{id}/file；再用浏览器/HTTP 验证文件为 video/mp4
```

- **历史说明（b23fc2d）**：当时前端回放仅展示昨天及更早，当天分段先用 API 验证；当前团队主干 #50/#54/#55 已实现当天录像回放与刷新（见第 14 节）。

### 13.4 真实摄像头录像测试结果记录（2026-12-29，实机复测通过）

测试视频源：真实树莓派 **OV5647 摄像头** RTSP 流（经 MediaMTX `cam_bowls`）。

| 检查项 | 实测结果 |
|---|---|
| 首次录制 120 秒 | 生成 **2 段 MP4**；当时录像 Python 环境缺少 `httpx`，脚本自动登记失败；安装 `httpx` 后通过现有 `POST /api/recordings` API **手动补登记成功** |
| 第二次录制 30 秒 | 生成 **1 段 MP4**；现有 `scripts/media_pipeline.py` 自动登记成功，输出 `recordings 入库 1/1 段` |
| `GET /api/recordings?camera_id=cam_bowls` | 返回 **3 条记录**，全部 `status=ready`、`available=true` |
| 合计 | 总录像时长 **150 秒**，总大小 **29.79 MB** |
| Windows 录像依赖安装与诊断 | 已通过相关检查（`install.ps1 -WithRecording` / `diagnose.ps1 -WithRecording`） |
| 网络断联与自动恢复 | 网络断联后 launcher PID 保持 **6707**，摄像头、FFmpeg、AI 及心跳均自动恢复；观察到 publisher 重启计数达到 **96**，后续考虑长时间断网重试退避优化（本轮未修改 launcher） |
| 连续自动录像 | **历史状态（b23fc2d）**：当时待组员完善；合并 `team/main@c895cd9` 后已由团队主干 #56 实现，见第 14 节（团队验证与 P1.1 新环境实机复验分开记录） |
| 当天前端回放 | **历史状态（b23fc2d）**：当时未执行/待组员完善；合并后已由团队主干 #50/#54/#55 实现，P1.1 新环境实机复验仍待做，不虚构已验收 |

- 本轮文档更新只记录用户实机验收结果，未提交任何真实录像 MP4、数据库、日志、密码或 Token；验收证据汇总见 `docs/evidence/2026-12-29/p1_1_real_camera_recording_acceptance.md`。
- 以上实测事实与日期（2026-12-29）来自合并前 `b23fc2d` 基线，原样保留；与合并 `team/main@c895cd9` 后的团队验证结果、P1.1 新环境实机复验分开记录（见第 14.2 节及 `docs/test_report_2026-12-29.md`）。


## 14. 同步 team/main@c895cd9 后的当前状态与组员快速部署指南（2026-12-29）

### 14.1 同步结果与功能归属

- 本分支通过**普通 merge** 合入 `team/main@c895cd9`（合并提交 `eb9c206`，保留已有提交历史，不使用 rebase/force push），完整保留团队主干 PR #50/#51/#52/#54/#55/#56 的功能与测试，同时保留 P1.1 已实现的跨设备部署能力。
- 历史基线说明：第 12、13 章及历史验收记录基于合并前 `b23fc2d`；其中 2026-12-29 的真实摄像头 120 秒 + 30 秒（3 段 MP4 / 150 秒 / 29.79 MB）等实测事实与日期保持原样。当时发现的“仅录制结束才登记、无连续自动录像、无当天回放”属于 `b23fc2d` 历史状态，不是当前缺口。
- 当前主干已有能力（**属团队主干成果，不作为本 P1.1 个人新开发功能**）：

| 能力 | 团队主干来源/位置 | 说明 |
|---|---|---|
| 连续自动录像 | #56；`scripts/media_pipeline.py record --duration 0 --auto-restart --restart-delay 3` | 断流/进程退出后自动重启；P1.1 不重复开发 |
| 分段增量登记 | #56；`--register --register-interval 2`、`scripts/requirements.txt`（`httpx>=0.27`） | 录制运行中每完成一段即 `POST /api/recordings` |
| 当天录像回放与刷新、跨午夜/相邻边界 | #50/#54/#55；`frontend/src/prototype/console.js` | 监控页“今天/回放”、“看今天回放”入口、刷新录像、跨午夜裁剪、相邻分段边界修复 |
| 录像依赖检查 | #56（`scripts/requirements.txt`、`media_pipeline.py` 明确 httpx 提示、`deploy/demo.ps1` 预检 ffmpeg/ffprobe/httpx）；P1.1 补充 `install.ps1 -WithRecording` / `diagnose.ps1 -WithRecording` | 统一依赖声明，不重复安装、不新建重复录像服务 |

- P1.1 保留/补充的能力：项目路径与配置自动定位、Windows 一键安装/启动/停止/诊断、树莓派独立 launcher、LCD 可选模式、用户级 systemd 模板（未在实机启用/开机自启）、模型 SHA256 校验、可选录像依赖安装与诊断、中文部署文档与脱敏验收证据。
- 本次未引入 P1.3 异步 RTSP 实验内容与 B2.0 研究代码；未修改 `main` 或其他组员分支。

### 14.2 团队验证与 P1.1 新环境实机验证的区分

- **团队主干验证（来自 `docs/test_report_2026-12-29.md`，不等同于 P1.1 新环境实机验收）**：
  - 后端 111 passed；前端 18 passed；lint / format:check / build 通过；
  - Playwright 使用真实 MP4 验证当天回放、刷新录像、跨午夜分段、相邻分段边界；
  - `media_pipeline.py` 用测试视频验证分段增量登记与 `--auto-restart` 持续录像。
- **P1.1 已记录实机结果（日期 2026-12-29 保留；录像部分基于 `b23fc2d` 基线）**：真实树莓派 OV5647 RTSP 流录制 150 秒生成 3 段 MP4、共 29.79 MB；首次手动补登记与第二次脚本自动登记成功，3 条记录 `status=ready`、`available=true`；Windows 录像依赖安装与诊断通过；网络断联后 launcher PID 保持 6707，摄像头/FFmpeg/AI/心跳自动恢复（记录 publisher 重启计数 96）。详情见 13.4 节与 `docs/evidence/2026-12-29/p1_1_real_camera_recording_acceptance.md`。
- **尚待 P1.1 新环境实机复验事项（不能直接标记全部实机通过）**：
  1. 组员电脑真实跨设备部署；
  2. 无 LCD 模式实机测试；
  3. 开机自动启动实机测试；
  4. 旧版本回滚验证；
  5. ROI 同步实机确认；
  6. 持续运行稳定性；
  7. 同步后的团队主干连续自动录像、增量登记、当天前端回放在 P1.1 Windows + 树莓派新环境的实机复验（团队主干已有独立验证记录）。

### 14.3 依赖、Python 解释器与端口统一约定

- **录像依赖统一声明**：`scripts/requirements.txt`（当前 `httpx>=0.27`）；FFmpeg 与 ffprobe 需同时存在。
- **两种使用方式（按需选择，不重复安装已有依赖）**：
  1. P1.1 推荐：`powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithRecording`（检查并复用 ffmpeg/ffprobe/httpx；缺失才安装；管理员上下文不执行 `winget --scope user`；安装 FFmpeg 后重开终端刷新 PATH）；
  2. 直接在运行录像脚本的 Python 中执行：`python -m pip install -r scripts\requirements.txt`（适合已自备 Python 环境的组员）。
- **Python 解释器统一**：`install.ps1` 与 `diagnose.ps1` 共用 `deploy/portable/windows/_common.ps1` 的 `Resolve-PurrWatchRecordingPython`，优先级为 `-RecordingPython` > `PURRWATCH_RECORDING_PYTHON` > PATH 中的 `python`（与 `python scripts\media_pipeline.py`、`deploy/demo.ps1` 默认执行环境一致）> `PURRWATCH_PYTHON` > 仓库 Python 解析器（`.venv`/PATH）。`diagnose.ps1 -WithRecording` 通过 `--recording-python` 将同一解释器传给 Python 诊断，检查该解释器中的 `httpx`；请使用 `install.ps1` 打印的解释器路径执行手动录像。
- **端口兼容（保持不变）**：团队 `deploy/docker-compose.yml` 未设置环境变量时 Backend 默认 **8000**（`deploy/demo.ps1` 默认 8000）；P1.1 便携 Compose 默认 Backend **8001**（`-BackendPort`/`PURRWATCH_BACKEND_PORT`/`.env` 可覆盖）。录像登记与诊断的 `--api-base` 使用当前实际端口（P1.1 默认 `http://127.0.0.1:8001`）。
- **“不默认启动录像”的准确范围**：仅指 P1.1 便携 `deploy/portable/windows/start.ps1` 不启动录像；不限制团队 `deploy/demo.ps1`（#54/#56 后默认自动录像，可用 `-SkipRecord` 关闭），不修改组员代码。
- **已知遗留（仅记录、未擅自修改组员代码）**：`deploy/demo.ps1` 的 `Find-Ffprobe` 保留可选兜底路径 `C:\ffmpeg\bin\ffprobe.exe`（仅在命令行/环境变量/ffmpeg 同目录/PATH/WinGet 均未找到时尝试，不阻碍运行）；后续由组员决定是否清理。

### 14.4 组员快速部署指南

#### 1) 如何获取 P1.1 分支

```powershell
git fetch team --prune
git checkout -b feat/ai-portable-deployment team/feat/ai-portable-deployment
# 或创建独立 worktree，避免影响其他工作区：
git worktree add ..\purrwatch_p1_1_deployment team/feat/ai-portable-deployment
# 已在本地该分支时：
# git checkout feat/ai-portable-deployment
# git pull --ff-only team feat/ai-portable-deployment
```

（分支推送后远端分支名为 `team/feat/ai-portable-deployment`；若已通过 PR 合入 `team/main`，直接从最新 `team/main` 拉取即可。）

#### 2) 如何运行 Windows 一键安装脚本

```powershell
cd <仓库根目录>
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1
```

#### 3) 如何选择 `-WithRecording` 和 `-WithAI`

| 参数 | 作用 | 说明 |
|---|---|---|
| 无参数 | 基础部署依赖 | 检查/复用 Python、`.venv`、Node/npm、Docker，校验模型清单；不安装录像/AI 重依赖 |
| `-WithAI` | 桌面 PyTorch AI 依赖 | 仅在缺少 torch/ultralytics/cv2 等时安装 `ai-service/requirements-heavy.txt`；已有 AI 环境通过 `-AiPython`/`PURRWATCH_AI_PYTHON` 复用，不重复安装 |
| `-WithRecording` | 可选录像依赖 | 检查/复用 FFmpeg、ffprobe、httpx（`scripts/requirements.txt`）；缺失才安装到实际录像 Python；不启动录像；请在普通（非管理员）PowerShell 中运行，FFmpeg 安装后重开终端刷新 PATH |
| `-WithAI -WithRecording` | 同时启用两组依赖 | 各自按“已有则复用、缺失才安装”处理 |

```powershell
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithAI
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithRecording
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithAI -WithRecording
# 已有 AI 环境时：
$env:PURRWATCH_AI_PYTHON = "C:\path\to\existing\python.exe"
```

#### 4) 如何启动、停止项目及进行故障诊断

```powershell
# 启动 Docker 服务（Mosquitto / Backend / Frontend / MediaMTX；P1.1 start.ps1 不启动录像）
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start.ps1
# 可选：启动桌面 PyTorch AI（复用已有环境与模型）
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start-ai.ps1
# 状态与诊断
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\status.ps1
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\diagnose.ps1 -WithRecording
# 停止（保留容器与数据；兼容只停便携 AI）
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1
powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1 -StopAIOnly
```

#### 5) 如何配置组员电脑 IP 与树莓派连接

- Windows 主机：从 `deploy/portable/deploy.env.example` 复制为未跟踪 `.env`，或在命令行/环境变量设置 `PURRWATCH_HOST`/`PURRWATCH_PUBLIC_HOST` 为组员电脑局域网 IPv4（如 `10.x.x.x`）；按需放行 TCP 1883/8554/8888/8001/8080；默认端口保持团队 8000 / P1.1 便携 8001 的区分，录像命令使用实际端口。
- 树莓派：默认只读复用已有 `~/purrwatch-launcher/local.json`（不覆盖、不输出密码）；或复制 `deploy/portable/pi/local.example.json` 为未跟踪的 `deploy/portable/pi/local.json`，将 `host` 改为 Windows 电脑 IP，设置 `api_port=8001`、`mqtt_port=1883`、`rtsp_port=8554`、`camera_id=cam_bowls`、`framebuffer=/dev/fb0`；可用 `PURRWATCH_PI_LOCAL_JSON`/环境变量覆盖。
- 只读确认配置（密码脱敏）与启动：

```bash
cd ~/purrwatch_p1_1_deployment
bash deploy/portable/pi/purrwatch-ctl.sh show-config
bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://<windows-ip>:8001
bash deploy/portable/pi/purrwatch-ctl.sh start
```

- 树莓派完整上传/校验/解压/回滚步骤见第 12.3 节；旧 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、旧模型/虚拟环境/旧 `purrwatch-visual.service` 保持不变。

#### 6) 如何复用或获取模型权重并做 SHA256 校验

- 清单与期望 SHA256：`deploy/portable/model_manifest.json`（真实值，详见第 4 节）；模型权重不入 Git、不自动下载、不修改模型文件。
- 优先复用已有文件：桌面 PyTorch 用 `PURRWATCH_DESKTOP_WEIGHTS`/`PURRWATCH_AI_WEIGHTS` 指向已有权重，或放到 `ai-service/weights/` 等候选目录；树莓派用 `PURRWATCH_PI_MODEL_DIR`/`PURRWATCH_NCNN_MODEL_DIR` 指向已有 `yolo26n_cat_ncnn_fp16_640`，或复用 `~/purrwatch_pi_runtime/models/...`。缺失时向模型/资产负责人获取原文件，勿用来源不明副本。
- 校验命令（缺文件或 SHA256 不一致返回非 0）：

```powershell
python scripts\portable_cli.py models list
python scripts\portable_cli.py models verify
python scripts\portable_cli.py models verify --json storage\test\models.json
```

#### 7) 如何完成跨设备实际验收

1. Windows：`start.ps1` 成功，`diagnose.ps1` 基础服务通过；录像场景加跑 `install.ps1 -WithRecording` 与 `diagnose.ps1 -WithRecording`。
2. 树莓派：`purrwatch-ctl.sh show-config` 脱敏配置正确，`diagnose` 通过，`start` 后 `status` 显示 `stream_healthy=true`、camera/ffmpeg/AI 存活且帧计数增长；前端实时 HLS/检测框、LCD（如有）、MQTT 与摄像头心跳正常；SSH 断开后持续运行；网络断联后自动恢复（关注 publisher 重启计数，长时间断网退避优化待后续）。
3. 录像与回放（团队主干已有能力；P1.1 新环境实机复验待做，不应直接宣称全部实机通过）：
   - 手动有限时长验证（端口使用实际解析值）：`python scripts\media_pipeline.py record --source rtsp://127.0.0.1:8554/cam_bowls --camera-id cam_bowls --segment 60 --duration 120 --register --register-interval 2 --api-base http://127.0.0.1:8001`；
   - 持续录像参照主干 `deploy/README.md` 的 `--duration 0 --auto-restart --restart-delay 3 --register --register-interval 2` 命令（显式手动启动；P1.1 `start.ps1` 不默认启动录像）；
   - 验证 `GET /api/recordings?camera_id=cam_bowls` 分段 `ready/available`，并在主干前端监控页用当天回放/“刷新录像”验证；团队验证记录见 `docs/test_report_2026-12-29.md`。
4. 待实机复验项见 14.2 节（组员电脑跨设备部署、无 LCD 模式、开机自启、旧版回滚、ROI 同步、持续运行稳定性及主干新能力在 P1.1 新环境复验）。

### 14.5 保护范围与回滚

- 本次同步仅在 Windows 独立 Git 工作区进行；未自动重新构建正在运行的 Docker 服务，未替换树莓派已验证部署包，未修改旧 launcher、旧 systemd 服务、模型或虚拟环境。
- 未引入 P1.3 异步 RTSP 实验与 B2.0 研究内容；未新建重复录像服务；未改变 MQTT、ROI、行为 A 及称重融合契约。
- 如最新主干需要重新打包或重新部署树莓派，先列出必要性及回归计划并等待确认后再执行。
