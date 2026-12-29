# P1.1 跨设备部署与可移植性验证报告

- 日期：2026-12-29
- 独立工作区：`E:\English file\pet visual model\team_integration\purrwatch_p1_1_deployment`
- 开发分支：`feat/ai-portable-deployment`（从 `team/main@b23fc2d` 创建）
- 基线版本记录（开发前）：
  - `team/main`：`b23fc2d feat(frontend): 完成 P1 实时监控五项收口并接入本地素材回放实测 (#49)`（本轮 `git fetch team --prune` 无更新）
  - P1.2 稳定回滚基线：`team_integration/purrwatch_p1_2` @ `integration/p1.2-team-sync` `0bf0d6c`
  - P1.3 实验结果（保留、不合并入本分支、不修改）：`team_integration/purrwatch_p1_3` @ `feat/ai-rtsp-low-latency` `1ccc50e`
  - 原始 `purrwatch` 工作区：`feat/ai-vision` `613d80b`，保留 8 个未提交 B2.0 研究文件（未修改）
  - 其他 worktree：`purrwatch_p1_review@08f8a5d`、`purrwatch_p1_scope@8c4b818`（未修改）
- 本地环境记录（开发前，只读）：Python 3.12.8；Node v24.14.1 / npm 11.11.0；Docker Compose v5.3.0；`docker ps` 失败（Docker Desktop/Docker daemon 未启动）；树莓派 `ssh jizhi@10.205.254.4` 在 SSH banner 阶段超时，无法读取实机文件/服务状态；未对实机执行任何写操作。
- 安全边界：本次不引入 P1.3 异步 RTSP 实验改动；不修改组员 Backend/Frontend/Simulator 核心业务逻辑；遵循行为 A、MQTT、ROI、身份识别（默认关闭）、称重融合契约；未经确认不 push、不创建 PR、不修改远端分支、不覆盖树莓派旧程序/配置/模型/虚拟环境、不替换旧 systemd 服务、不启用开机自启。

## 1. 开发前审计

### 1.1 仓库结构与现有配置体系

| 对象 | 现状（main@b23fc2d） | 结论/处理 |
|---|---|---|
| `deploy/docker-compose.yml` | 定义 mosquitto / mediamtx / backend / frontend 四个服务；端口/容器名固定（1883/8554/8888/8000/8080；`purrwatch-*`）；挂载 `../data`、`../storage` | 复用团队 compose；将端口、容器名前缀、HLS 基址参数化为带原默认值的环境变量，保持原有用法兼容 |
| `deploy/mediamtx/mediamtx.yml`、`deploy/mosquitto/mosquitto.conf`、`deploy/nginx/nginx.conf` | 现有 RTSP/HLS/MQTT/反向代理配置；mosquitto `listener 1883 0.0.0.0`，匿名演示配置 | 保留为默认配置；清理注释中的个人绝对路径；由诊断脚本检查，不改组员业务逻辑 |
| `.env.example` / `backend/app/config.py` | `PURRWATCH_*` 环境变量体系已存在：DB/Storage、MQTT、CORS、HLS base、保留天数、Secret、身份模式 | 复用现有 `.env`/环境变量，不新建冲突的全局配置体系；部署脚本优先级统一为：CLI 参数 > 进程环境变量/根 `.env` > 已有 YAML/`local.json` > 模板默认值 |
| `ai-service/configs/*.yaml` | `cam_bowls.yaml`、`cam_living.yaml`、`p1_cam_bowls.yaml`、`tracking.yaml`；`p1_cam_bowls.yaml` 已遵循行为 A（`feeding.enabled=false`、`zone_intrusion.enabled=false`、`identity.enabled=false`）；`tracking.yaml` 写死个人 `E:/...` 路径 | 保留 YAML 配置体系；清理写死路径为相对路径/环境变量占位；提供本地配置模板说明，不提交本地配置 |
| `scripts/media_pipeline.py`、`scripts/camera_heartbeat.py`、`scripts/net_check.py` | 项目根自动定位（`Path(__file__).resolve().parents[1]`）；API/FFmpeg 默认本机地址与 PATH/winget 查找；`camera_heartbeat.py` 已支持环境变量与持续重试 | 复用其纯函数与行为；新增可移植部署公共模块，避免重复造轮子 |
| 树莓派原有部署（`~/purrwatch-launcher/purrwatch_service.py`、`local.json`、`~/purrwatch_pi_runtime/.venv`、NCNN 模型、用户级 systemd） | 实机 SSH 不可达，仓库内无其源码；已知信息：launcher 使用 `local.json`，worker 通过 Python API 调 `PiDetector/VideoSource/FramebufferDisplay/pipeline.run`；`Progress.update` 必须同时检查 `frame` 与 `out_time_us`；LCD 为 `/dev/fb0` 480×320 RGB565；依赖/模型复用，不重装 | **阻塞项**：需用户执行只读命令获取实际 launcher 源码/配置；本轮先提供便携部署实现与只读检查/导入方案，不伪造实机 launcher 已同步；不覆盖旧目录/旧服务 |

### 1.2 写死路径、用户名、IP 与环境目录审计结果

| 文件 | 发现 | 处理计划 |
|---|---|---|
| `deploy/demo.ps1` | `D:\cat\tools\mediamtx\mediamtx.exe`、`C:\ffmpeg\bin\ffmpeg.exe` 兜底路径 | 移除个人路径；改为 CLI > 环境变量 > 仓库 `tools/` > PATH / winget；统一使用 `$env:LOCALAPPDATA` |
| `deploy/net-setup.ps1` | 默认 `D:\Mosquitto\mosquitto.conf` | 改为参数/环境变量/PATH/常见安装目录自动发现，不默认写死个人路径 |
| `deploy/mediamtx/mediamtx.yml` | 注释 `D:\cat\tools\...` | 改为通用启动说明 |
| `ai-service/configs/tracking.yaml` | `model_path`/`source_video` 为 `E:/English file/...` 绝对路径 | 改为相对路径/占位模板；更新 `ai-service/tests/test_tracking_main.py` 与 README |
| `ai-service/README.md`、`ai-service/configs/README.md` | 多条 `E:\miniconda3\...` 及个人素材绝对路径 | 改为通用 `python`/相对路径与模板说明 |
| `ai-service/scripts/run_b19_*.py` | 研究脚本写死 `E:\...best.pt` | 评估改为环境变量/相对路径回退，保持研究行为；不引入 P1.3 |
| `scripts/README-media.md` | `C:\Users\er202\...`、`D:\cat\purrwatch\...`、示例 `192.168.1.20` | 改为通用 `ffmpeg`/仓库相对路径/RTSP 占位 |
| `simulator/tests/test_reconnect.py`、`simulator/README-simulator.md` | 默认 `D:\Mosquitto\mosquitto.exe` 与 `D:\cat\purrwatch` 说明 | 测试改为环境变量/`PATH` 自动发现（找不到跳过）；README 改通用路径（不改模拟器核心逻辑） |
| `README.md`、`deploy/README.md` | 测试示例 `C:\Temp\...`、个人示例路径 | 改为 `$env:TEMP`/通用路径；补充 P1.1 部署文档入口 |
| `frontend/public/media/README.md` | 复制命令 `D:\cat\frontend\...` | 仅改文档为仓库相对路径（不改前端生产逻辑） |
| `frontend/src/mock/data.js`、`backend/app/seed.py` | 演示/种子数据含 `192.168.1.64/65` 示例 RTSP 地址 | 属组员核心代码/种子数据，本轮不擅自修改；在风险与后续协作中记录，由对应组员确认是否改为可配置/占位 |
| `docs/P1_*`、`docs/experiments/**`、`docs/prototype/**` 历史记录 | 含历史个人路径/实验环境记录 | 历史实验证据不篡改；新文档统一通用路径；在报告中标注残留历史记录 |
| `.env` 本地文件 | 当前工作区无 `.env`；`.gitignore` 已忽略 `.env`/`.env.local` | 模板只提供示例值，不提交真实密码/Token；诊断输出脱敏 |

### 1.3 模型资产审计（真实文件 SHA256）

本机实际存在且用于 P1 验证的模型文件（不提交 Git，仅记录清单与 SHA256）：

| 逻辑名 | 本机真实文件（仅开发机定位参考） | 大小 | SHA256 |
|---|---|---|---|
| `desktop_yolo26n_cat_pt` | `runs/cat_detection/yolo26n_coco/weights/best.pt` | 5,451,909 | `86c02f106be86ed2eb5f153d257c0efa214fbe3935eda1af655da6b6e34bdf56` |
| `pi_yolo26n_cat_ncnn_fp16_640/metadata.yaml` | `deployment/raspberry_pi_runtime/models/yolo26n_cat_ncnn_fp16_640/metadata.yaml` | 448 | `26479c15874ff872b652c86a0f89892ebe4359f09e8bcc9dda84085af9d08621` |
| `pi_yolo26n_cat_ncnn_fp16_640/model.ncnn.param` | 同上目录 | 26,392 | `a95fa2e5a90332645b2dcb1a7fa1b2782fe890b73a761e5cbff59e5f9ce5b3ff` |
| `pi_yolo26n_cat_ncnn_fp16_640/model.ncnn.bin` | 同上目录 | 4,897,748 | `eefa86fa54a1fd2a2b2d55983d0d0893e0729521eebd564ed1677d1a67da9f4c` |

清单机制计划：在 `deploy/portable/model_manifest.json` 中保存逻辑模型、版本、候选相对路径/环境变量、文件 SHA256 与来源说明；定位优先级 CLI/环境变量 > 仓库/本地权重目录 > 上级工作区候选路径；缺模型或 SHA256 不一致时给出明确中文错误并以失败状态退出。NCNN `metadata.yaml` 写有历史训练描述路径，属模型元数据，不修改模型文件本身（避免改变 SHA256）。

### 1.4 树莓派实机现状与只读检查缺口

- 开发前尝试 SSH 读取实机，`ssh jizhi@10.205.254.4` 在 banner 阶段超时；因此无法取得：
  - 最新 `~/purrwatch-launcher/purrwatch_service.py` 与 `local.json` 实际字段/格式；
  - 实际 systemd 用户级单元内容与当前服务状态；
  - 实际模型目录、虚拟环境内容、FFmpeg 推流参数与摄像头采集命令；
  - 当前 LCD `/proc/fb`、运行中进程/端口/温度/throttled 状态。
- 用户后续需执行的只读命令（不在本轮自动执行、不改任何文件）：
  ```bash
  cat /proc/fb; ls -l /dev/fb0
  systemctl --user status purrwatch-visual.service --no-pager
  systemctl --user cat purrwatch-visual.service
  ls -la ~/purrwatch-launcher
  sed -n '1,260p' ~/purrwatch-launcher/purrwatch_service.py
  ls -la ~/purrwatch_pi_runtime/.venv/bin/python
  find ~/purrwatch_pi_runtime ~/purrwatch_pi_lightweight_pipeline_eval -maxdepth 4 -name metadata.yaml -o -name model.ncnn.bin
  ```
  待用户确认或 SSH 恢复后，再导入实际 launcher 源码并做 diff/实机验收；本轮不能声称已完成实机 launcher 迁移。

### 1.5 风险清单

1. 无法读取树莓派最新 launcher 源码：只能先实现可移植新 launcher/worker 并标记旧 launcher 为回滚基线；正式切换前必须人工核对实机 diff，保留 `Progress.update` 的 `frame`+`out_time_us` 双指标检查。
2. Windows 当前 Docker Desktop daemon 未启动，无法在本机完成 Docker 端到端启动验收；脚本提供明确诊断/等待/错误提示，真实容器启动验收标记为待验证。
3. 组员机器环境差异（Python/Node/Docker 版本、已有模型位置、端口占用）需通过诊断脚本区分通过/警告/失败/不适用，不强制结束进程/不删除数据。
4. 修改配置模板/文档不得改变行为 A、MQTT 契约、ROI、身份默认关闭与称重融合语义；Backend/Frontend/Simulator 核心逻辑不修改。
5. 模型权重/视频/数据库/本地配置/密码/Token 不入库；SHA256 必须基于真实文件计算；诊断输出必须脱敏。
6. 实机 LCD/摄像头/驱动/系统配置不修改；新服务与旧服务不能同时占用摄像头、LCD、推流地址；旧版保留回滚；systemd 自启与正式切换必须等待用户确认。
7. P1.3 worktree 及实验结果保留，不引入其异步 RTSP 实验代码；P1.2 保留为稳定回滚基线。

## 2. 实施计划（开发前记录）

1. **公共可移植模块**（`scripts/portable/`，含 `__init__.py`）：
   - 项目根自动定位（`PURRWATCH_ROOT` 环境变量 > 从脚本/当前目录向上查找 `deploy/docker-compose.yml`/`.git`）；
   - 配置优先级解析（CLI > env > 根 `.env` / 已有 `local.json`/YAML > 默认值），仅复用现有 `PURRWATCH_*` 变量与现有 YAML/`local.json`，不提交本地配置；
   - 模型定位与 SHA256 校验（读取 `deploy/portable/model_manifest.json`，支持桌面 PT 与 Pi NCNN 目录）；
   - 诊断引擎（Python 可实现项：配置校验、模型/SHA256、端口、TCP/MQTT、HTTP health、HLS/RTSP、进程/服务/LCD/温度内存 throttled；每项返回 `pass/warn/fail/na` + 中文说明，自动脱敏）；
   - 脱敏工具（密码/Token/URL 凭据不输出）。
2. **配置模板与清单**：
   - `deploy/portable/model_manifest.json`（真实 SHA256）；
   - `deploy/portable/deploy.env.example`（部署专用变量并复用现有 `PURRWATCH_*`，仅模板）；
   - `deploy/portable/pi/local.example.json`（字段说明，不写死个人值）；
   - `.gitignore` 增加 `storage/portable/` 等本地运行/配置目录。
3. **Windows PowerShell 部署**（`deploy/portable/windows/`）：
   - `install.ps1`：检查/复用 Python、`.venv`、Node/npm、Docker Desktop/Compose、AI 依赖；按需安装缺失项不重复安装；
   - `start.ps1`：复用 `deploy/docker-compose.yml` 启动 Mosquitto/Backend/Frontend/MediaMTX，支持 IP/端口/容器前缀/项目名配置，等待就绪，检查端口占用不杀进程，不删数据；
   - `stop.ps1`：只停止本项目 Compose 服务（保留容器/数据卷/宿主数据），可停止便携启动的桌面 AI；
   - `status.ps1`、`diagnose.ps1`：调用公共诊断输出表格/JSON，区分通过/警告/失败/不适用；
   - `start-ai.ps1`：桌面 PyTorch AI 启动，自动解析模板/已有配置/模型路径，默认行为 A、身份关闭，生成运行时本地配置到 `storage/portable/`（不入库）。
4. **树莓派便携部署**（`deploy/portable/pi/` + `scripts/portable/`）：
   - 新 launcher/worker：复用现有 `~/purrwatch_pi_runtime/.venv` 与已验证 NCNN 模型/运行时（不重装依赖）；通过现有 YAML + `local.json` 读取配置；Python API 调用 `PiDetector`/`VideoSource`/`FramebufferDisplay`/`pipeline.run`（不使用 P1.3 异步 RTSP）；
   - FFmpeg/相机采集与 RTSP 推流健康检查实现 `Progress.update` 同时检查 `frame` 与 `out_time_us`（保留已验证修复语义）；
   - 自动协调摄像头采集、推流、AI 推理、MQTT 发布、摄像头心跳（后端不可用时等待/自动重连）；
   - 支持 start/stop/status/diagnose；LCD 可选（`auto/on/off`，`/dev/fb0` 可配置，无屏模式不打开 framebuffer）；SSH 断开持续运行；提供独立用户级 systemd 服务模板与安装/启停/关闭自启说明（不自动执行，不替换旧 `purrwatch-visual.service`）；
   - 提供只读实机检查与 launcher 源码导入核对脚本/步骤（待用户确认后实机验证）。
5. **清理写死路径**：按 1.2 清单修改部署脚本、AI 配置模板/测试/README、脚本文档与模拟器测试中的个人路径；历史实验文档与组员核心代码（mock/seed）不擅自改动，记录在报告。
6. **测试**：
   - 新增 `scripts/tests/test_portable_deploy.py`：项目根定位、配置优先级、脱敏、模型清单 SHA256（用真实/临时文件）、诊断状态分类、compose 参数/端口参数、launcher Progress.update 双指标解析、命令构造、不删数据/不杀进程的安全约束；
   - 新增 launcher/诊断脚本自动化测试（纯函数 + 假进程/假 HTTP/TCP 服务）；
   - 执行 AI、Backend、Frontend、MQTT、Scripts、Simulator 回归与 Ruff/pre-commit；
   - 实际端到端：本机 Docker Desktop 未启动，尝试启动/验证并如实标记；树莓派全部实机项标记待验证，提供逐项命令与检查表。
7. **中文文档**：
   - `docs/P1_1_PORTABLE_DEPLOYMENT.md`（架构/Windows 首次安装/模型部署校验/树莓派配置/启停/开机自启与关闭/换电脑流程/LCD 无屏/故障排查/安全与回滚）；
   - 本报告补全测试结果、修改文件清单、逐项验收（含待验证）、风险/剩余问题/回滚。

## 3. 实施结果与修改文件清单

### 3.1 新增/修改内容

- **公共便携模块（`scripts/portable/` + `scripts/portable_cli.py`）**
  - `paths.py`：项目根自动定位（`PURRWATCH_ROOT` > 向上查找仓库标记）、`.env` 解析、配置优先级（CLI > 进程环境 > `local.json` > 根 `.env` > 默认值）、URL 凭据/密码/Token 脱敏；
  - `models.py` + `deploy/portable/model_manifest.json`：桌面 PyTorch 与树莓派 NCNN 模型候选定位与真实文件 SHA256/大小校验，缺失或不一致时中文提示并返回失败；
  - `diagnostics.py`：通过/警告/失败/不适用四态诊断，含 Python/依赖、模型/SHA256、YAML 配置与行为 A/身份检查、local.json、IP/网络、真实 MQTT CONNECT/CONNACK、真实 RTSP OPTIONS、HTTP Backend `/health`、Frontend、HLS 播放列表、端口监听、登录态摄像头/AI/心跳查询（未提供 Token 标不适用）、systemd 用户服务、LCD（无屏/非 Linux 标不适用）、树莓派温度/内存/`vcgencmd get_throttled`；输出一律脱敏；
  - `compose.py`：复用团队 `deploy/docker-compose.yml` 的参数解析（默认值保持原值），端口占用只读检查；
  - `ai_config.py`：从现有 YAML 模板生成本地运行时配置到 `storage/portable/windows/ai_config.yaml`（不修改模板；校验模型；默认行为 A/身份关闭；POSIX 权限 600）；
  - `ffmpeg_progress.py`：FFmpeg `-progress pipe:1` 解析与**同时检查 `frame` 与 `out_time_us` 双指标**健康检查；
  - `pi_worker.py`：复用项目 Python API（`PiDetector`/`VideoSource`/`FramebufferDisplay` 可选/`pipeline.run`），不引入 P1.3 异步 RTSP；
  - `pi_launcher.py`：树莓派便携 launcher（配置优先级与 `local.json` 复用、摄像头采集→FFmpeg RTSP 推流、Progress 双指标监控与退避重启、AI worker 重启、摄像头心跳等待/重试、LCD `auto/on/off`、冲突检查、`start/stop/status/show-config`、pidfile 与进程命令行校验、不杀无关进程、不重启/替换旧服务）；
  - `scripts/portable_cli.py`：统一 CLI（`root/precedence/models/diagnose/compose/ai-config/pi`）。
- **Windows PowerShell（`deploy/portable/windows/`，UTF-8 BOM 兼容 Windows PowerShell 5.1）**
  - `_common.ps1`（根定位、Python 探测、依赖检测、CLI 代理、Docker 就绪检查、UTF-8 输出）；
  - `install.ps1`（检查/复用 Python/.venv/Node/npm/Docker/桌面 AI 环境，按需安装，模型校验）；
  - `start.ps1`（复用团队 Compose，独立项目名/容器前缀，参数化 IP/端口，等待核心服务真实就绪，端口占用提示且不杀进程，不删数据；`-WithAI` 可选启动桌面 AI）；
  - `stop.ps1`（仅停止本项目 Compose 容器与便携 pidfile 校验的桌面 AI，不 `down -v`、不删容器数据）；
  - `status.ps1`、`diagnose.ps1`、`start-ai.ps1`（桌面 PyTorch AI 启动，支持 `-DryRun/-MaxFrames/-Jsonl/-Foreground`）。
- **树莓派模板（`deploy/portable/pi/`）**
  - `purrwatch-ctl.sh` 包装脚本（默认复用 `~/purrwatch_pi_runtime/.venv/bin/python`，不重装系统/依赖）；
  - `pi_cam_bowls.yaml`（复用团队 YAML 字段，行为 A、`identity.enabled=false`、独立 `client_id` 后缀 `-portable`）；
  - `local.example.json`、`purrwatch-portable.service.in`（独立用户级 systemd 模板，不自动安装/不自动启用）；
- **配置/兼容性修正**
  - `deploy/docker-compose.yml`：端口、容器名前缀、`PURRWATCH_MEDIA_HLS_BASE` 改为带原默认值的环境变量（不设置时与原来完全一致）；
  - `.gitignore`：新增 `storage/portable/`、`deploy/portable/pi/local.json`、`deploy/portable/windows/local.env`；
  - 清理个人绝对路径/用户名/示例 IP：`deploy/demo.ps1`、`deploy/net-setup.ps1`（+ 兼容 PS5.1 的 UTF-8 BOM）、`deploy/mediamtx/mediamtx.yml`、`ai-service/configs/{tracking,cam_living}.yaml`、`ai-service/tests/test_tracking_main.py`、`ai-service/README.md`、`ai-service/configs/README.md`、`ai-service/scripts/run_b19*.py`（权重路径改环境变量/相对占位）、`ai-service/scripts/preannotate_occlusion_frames.py`（同步清理后的 `tracking.yaml` 官方哈希）、`ai-service/tests/test_occlusion_b1_3.py`（模型不入库时按环境变量/常见工作区定位，不存在则跳过该正例，不放宽其他校验）、`scripts/README-media.md`、`simulator/README-simulator.md`、`simulator/tests/test_plan.md`、`simulator/tests/test_reconnect.py`（Mosquitto 从环境变量/PATH 自动发现）、`frontend/public/media/README.md`（仅文档相对路径）、根 `README.md` 测试临时路径与部署文档入口、`deploy/README.md` 文档入口；
  - 新增 `docs/P1_1_PORTABLE_DEPLOYMENT.md`（中文部署指南）。
- **未修改/保留基线**
  - `frontend/` 生产代码、`backend/`、`simulator/` 核心逻辑、`docs/contracts/`、模型权重、P1.2/P1.3 工作区与提交、原始 `purrwatch` 及 8 个未提交 B2.0 文件均未改动；P1.3 异步 RTSP 未引入本分支。
  - 保留未改的组员演示/种子数据与历史记录：`frontend/src/mock/data.js`、`backend/app/seed.py` 中示例 RTSP IP，`frontend/src/prototype/console.js` 历史注释，`docs/experiments/**`、`docs/prototype/**`、`docs/P1_*` 历史个人路径记录（见剩余问题）。

## 4. 测试与验收结果（逐项）

测试环境：Windows 11、PowerShell 5.1.26100.10248、Python 3.12.8（临时 venv `/tmp` 对应 `C:\Users\31384\AppData\Local\Temp\opencode\p1_ci_venv` 复用后端依赖；AI 全量使用本机已有 `E:\miniconda3\envs\purrwatch\python.exe`，PyTorch 2.14.1+cu126 / Ultralytics 8.4.253）、Node v24.14.1 / npm 11.11.0、Docker Compose v5.3.0、Docker Engine 29.6.1；所有后端测试使用 `%TEMP%` 下独立临时 DB/storage。

| 项目 | 命令 | 实际结果 |
|---|---|---|
| 新增便携部署测试 | `pytest scripts/tests/test_portable_deploy.py -q` | **29 passed**（新增默认 behavior_a 回归、legacy_test 显式调试、旧 local.json 8 字段迁移、behavior_a/config 事件口径、venv Python 路径保留、旧摄像头/FFmpeg 参数完全一致、Progress 字符串行/严格递增/8s 超时、心跳仅在推流健康时发送、Publisher 25s 宽限/8s 健康判断、_stop_process 升级 kill、0600 私有进度文件、部署包排除凭据/校验 SHA256；并保留原有项目根/优先级/脱敏/模型/诊断/Compose/冲突检查/桌面 AI 配置/PS 解析测试） |
| Scripts 全量 | `pytest scripts/tests -q` | **58 passed**（原 29 + 新增 29） |
| AI 全量 | `cd ai-service && pytest tests -q` | **417 passed**（9.51s） |
| Backend 全量 | `pytest -c backend\pytest.ini backend\tests -q`（临时 DB/storage） | **111 passed, 1 warning**（10.20s） |
| Backend 真实 MQTT 兼容 | `pytest -c backend\pytest.ini backend\tests\test_p1_mqtt.py -q` | **1 passed**（4.36s，真实本地 amqtt Broker + AI EdgeAdapter 子进程） |
| Frontend lint/format/test/build | `npm --prefix frontend run lint` / `format:check` / `test` / `build` | **全部通过**（17 tests passed，build 5.27s，仅 chunk 大小提示） |
| Simulator | `pytest simulator/tests -q` | **46 passed, 13 skipped**（与 main 基线一致，需外部 Mosquitto/API 的用例按原条件跳过） |
| Ruff | `ruff check .` / `ruff format --check .` | **All checks passed / 155 files already formatted** |
| PowerShell 解析 | Windows PowerShell `Language.Parser.ParseFile` 全部 `deploy/portable/windows/*.ps1` | **全部 OK**（UTF-8 BOM） |
| 模型真实验证 | `python scripts/portable_cli.py models verify` | 桌面 `best.pt` 与 Pi NCNN 3 文件 **全部 pass**（SHA256 与真实文件一致） |
| `install.ps1` 复用检查 | 设置 `PURRWATCH_PYTHON`/`PURRWATCH_AI_PYTHON` 指向已有环境执行 `install.ps1 -SkipFrontend` | **退出 0**：复用已有 Python/后端依赖/Node/AI 环境，未重复安装，模型校验通过 |
| Windows Docker E2E | Docker Desktop 启动后 `start.ps1 -ProjectName purrwatch-portable-e2e -ContainerPrefix purrwatch-portable-e2e -MqttPort 18883 -BackendPort 18000 -FrontendPort 18080 -RtspPort 18554 -HlsPort 18888` | **退出 0**：4 容器（Mosquitto/Backend/Frontend/MediaMTX）启动；真实健康检查就绪 |
| Windows 诊断 E2E | 对上述栈执行 `diagnose.ps1`（自定义端口/URL） | **退出 0**：通过 19 / 警告 2（HLS 404 无流属预期警告、桌面 AI 依赖因使用后端测试 venv 报警；设置 `PURRWATCH_AI_PYTHON` 后该项为通过）/ 失败 0 / 不适用 5（未提供 Token 的登录态查询等） |
| Windows 停止 E2E | `stop.ps1 -ProjectName purrwatch-portable-e2e` | **退出 0**：4 个隔离容器全部停止（Exited 0），未删除容器/数据；原有 `purrwatch-scope-*` 等容器未被操作；验证后仅清理了本次新建的 `purrwatch-portable-e2e` 测试容器（`down` 不带 `-v`，未删除 data/storage） |
| 端口冲突保护 | Docker 就绪时使用默认端口运行 `start.ps1 -ProjectName purrwatch-portable-conflict -NoBuild` | **退出 4**：检测到 Backend 8000 被本机无关进程占用，提示修改端口/`.env`，未结束该进程、未创建容器 |
| 桌面 PyTorch AI E2E | `start-ai.ps1 -AiPython <已有AI环境> -Source <生成的1s测试mp4> -Device cpu -DryRun -MaxFrames 2 -Foreground` | **退出 0**：从模板生成运行时配置、定位真实权重，输出 2 帧 tracking，`cat_id=null`、`identity=uncertain`，行为 A 配置保留，模板未被修改 |
| `portable_cli.py compose/pi show-config/ai-config` | 本地执行 | 输出正常；默认 compose 参数与原值一致；`show-config` 脱敏密码；`ai-config` 生成本地配置并校验模型 |
| pre-commit | `pre-commit run --all-files` | **失败但非本次引入**：`end-of-file-fixer` 仍因 main #49 的 10 个 `docs/experiments/ai-video-check-2026-12-28/out/*.json` 缺少末尾换行失败，已恢复原样未改；trailing-whitespace、yaml、json、merge-conflict、large-files、no-commit-to-branch、ruff、ruff-format、frontend eslint、frontend prettier 全部通过；本次改动文件单独 `pre-commit run --files` 通过 |
| pre-commit（本次改动文件） | `pre-commit run --files <本次改动/新增文件>` | 全部通过 |

### 4.1 验收项状态（明确区分已验证/待验证）

| 验收项 | 状态 | 说明 |
|---|---|---|
| 模型清单/SHA256 真实计算 | ✅ 已验证 | 真实文件哈希写入 `model_manifest.json`，测试与 CLI 校验通过 |
| 路径/个人用户名清理（部署/配置/脚本/文档） | ✅ 已验证 | 见修改清单；残留历史文档/组员 mock/seed 见风险 |
| Windows 依赖检查/复用安装脚本 | ✅ 本地已验证（复用已有环境路径） | 全新电脑从零安装（创建 `.venv`/下载依赖）未在空白机验证，标记待验证 |
| Windows 一键启动/停止/状态/诊断 | ✅ 本地 Docker E2E 已验证（自定义端口避开本机 8000 占用） | 默认端口 8000 被本机其他程序占用，冲突保护已验证；真实默认端口 E2E 需清理占用或改端口 |
| 桌面 PyTorch AI 部署/启动 | ✅ 本地离线 dry-run E2E 已验证 | 真实 RTSP 摄像头 + GPU 推理链路未在本次重新联调 |
| 树莓派便携 launcher 单元测试（配置/命令/Progress/心跳/冲突） | ✅ 本地自动化测试通过 | 不依赖树莓派硬件 |
| 树莓派实机：推流/AI/心跳/LCD/无屏/SSH 断开/重连/开机自启 | ⏳ 待实机验证 | SSH banner 超时无法读取实机/部署；未修改实机任何文件/服务；未安装/启用 systemd；需用户执行第 5 节只读命令与实机验收 |
| 从实机获取最新 launcher 源码并纳入项目核对 | ⏳ 待验证/阻塞 | 当前无法 SSH；待用户提供只读输出或授权后 diff 核对；旧 launcher 保留回滚 |
| 组员电脑/我的树莓派最终真实联调 | ⏳ 待验证 | 尚未进行；需双方设备时间与确认 |

## 5. 树莓派只读检查与上机前待确认步骤

当前开发机 `ssh jizhi@10.205.254.4` 仍超时，**未对树莓派执行任何写操作**。上机前请先执行（只读）：

```bash
cat /proc/fb; ls -l /dev/fb0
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

上机计划（等待用户确认后才执行，先备份、独立目录、不覆盖旧版/旧服务）：
1. 备份 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、旧 `local.json`、旧用户级 unit 与状态；
2. 将本分支独立部署到新目录（不覆盖旧目录），复用 `~/purrwatch_pi_runtime/.venv` 与已有 NCNN 640 模型目录；
3. 运行 `purrwatch-ctl.sh show-config` 与 `diagnose --platform pi` 校准 `local.json`/环境变量（RTSP URL、MQTT/API 地址、camera_id、acquisition 命令）；
4. 先 `run` 前台/`start` 后台验证摄像头采集、FFmpeg 推流、AI、MQTT、心跳、LCD `/dev/fb0` 与 `--display off` 无屏模式、SSH 断开继续运行、断流/重启恢复；
5. 用户确认后才考虑创建独立用户级 `purrwatch-portable.service` 并启用自启；旧 `purrwatch-visual.service` 不替换，保留回滚；
6. 与组员电脑进行真实联调并记录结果。

## 6. 风险、剩余问题与后续协作

1. **树莓派实机未验证**：SSH 不可达；实际最新 launcher 源码未获取，便携 launcher 不是实机 launcher 的直接导入；需用户只读检查/提供源码或授权后 diff 核对，并在实机验证推流/AI/心跳/LCD/无屏/SSH 断联/重连/开机自启。
2. **相机采集命令默认值**：`pi_launcher` 默认假设 `rpicam-vid`/`libcamera-vid` H264 → FFmpeg `-f h264 -i - -c copy -f rtsp -progress pipe:1`；实机已验证命令可能不同，可用 `PURRWATCH_PI_CAMERA_CMD`/`PURRWATCH_PI_FFMPEG_CMD` 覆盖；上机前需对照实机 diff，避免改变已验证采集参数。
3. **LCD/Pi 驱动/系统配置**：未修改；默认 `/dev/fb0` 需上机 `cat /proc/fb` 确认；`--display off` 无屏模式已实现但未实机验证；温度/内存/throttled 诊断在非树莓派平台标不适用/未实机验证。
4. **Windows 新机从零安装**：本机复用了已有 Python/Node/AI/Docker 环境，未在空白机验证创建 `.venv`/`npm ci`/`-WithAI` 安装网络路径；默认端口 8000 当前被本机无关程序占用，端到端使用了替代端口。
5. **残留示例/历史个人路径**：未修改组员核心代码/历史产物中的示例 IP 或历史记录：`frontend/src/mock/data.js`、`backend/app/seed.py`（示例 RTSP 192.168.1.64/65）、`frontend/src/prototype/console.js` 历史注释、`docs/experiments/**`、`docs/prototype/**`、`docs/P1_*` 历史记录、`firmware/.../purrwatch_config.example.h` 示例热点 IP；新部署脚本/模板/配置均已清理，不依赖这些值。如需清理演示数据/历史文档，请由对应组员/负责人确认后单独处理。
6. **`tracking.yaml` 官方哈希更新**：清理个人绝对路径后同步更新了 `preannotate_occlusion_frames.OFFICIAL_CONFIG_SHA256`；`test_occlusion_b1_3` 在模型权重未部署的环境跳过正例（权重不入库），本机有真实权重时通过。
7. **旧用户级服务与开机自启**：未安装、未启用 `purrwatch-portable.service`；`loginctl enable-linger` 属系统配置变更，文档仅提供需确认的方法，未执行。
8. **Docker E2E 清理**：本次新建的 `purrwatch-portable-e2e` 测试容器在验证停止后已用不带 `-v` 的 `down` 清理容器/网络，保留宿主 `data/`、`storage/` 与所有既有容器；未删除任何已有容器/数据卷。
9. **Windows PowerShell**：脚本使用 UTF-8 BOM 兼容 Windows PowerShell 5.1（改说明见文件）；若终端代码页仍乱码可执行 `chcp 65001`；`demo.ps1`/`net-setup.ps1` 仅做了路径清理与 BOM 修正，未重构其原业务逻辑。
10. **行为 A/MQTT/ROI/身份/称重契约**：本次未改 Backend/Frontend/Simulator 核心逻辑与公共契约；`pi_worker` 复用现有 `EdgeAdapter`/`pipeline.run`，默认配置保持行为 A 与 `identity.enabled=false`，所有测试保持通过。

## 7. 安全回滚方法汇总

- **Windows**：
  - 停止：`deploy\portable\windows\stop.ps1`（只停止本项目容器，不 `down -v`）；`stop.ps1 -StopAIOnly` 只停止便携 pidfile 校验的桌面 AI；
  - 清理本次便携测试容器（可选，仅隔离项目）：`docker compose -p purrwatch-portable -f deploy/docker-compose.yml down`（不加 `-v`，不删宿主 `data/`/`storage/`）；
  - 现有 `purrwatch-scope-*` 等旧容器/数据库/卷未修改；`storage/portable/` 为本地生成文件（已忽略），可保留或手动清理；
  - 模板 `ai-service/configs/*.yaml` 未被运行时流程修改；模型/视频/数据库未入库。
- **树莓派**：
  - `./deploy/portable/pi/purrwatch-ctl.sh stop`；若曾手动安装独立服务：`systemctl --user disable --now purrwatch-portable.service`（未执行）；旧用户级 `purrwatch-visual.service` 与旧目录/旧 `local.json`/旧模型/旧虚拟环境保持原样，直接按原方式启动旧版即可；
  - 便携部署使用独立目录，可整体停用/移走，不影响旧版回滚；实机任何切换/启用自启前需再次向用户提供计划并等待确认。
- **Git**：本分支改动仅在本地 worktree，未 push、未创建 PR；如需放弃可本地移除分支/worktree（需用户确认），P1.2/P1.3/原始 `purrwatch` 与 B2.0 文件未修改。

## 8. 后续需要组员/用户协作的事项

1. **用户**：提供树莓派只读检查输出（或恢复 SSH 可达/上传实机最新 `purrwatch_service.py` 与 `local.json` 脱敏结构），确认实机 launcher 导入/diff 与采集命令；安排实机验收（推流/AI/心跳/LCD/无屏/SSH 断联/重连/开机自启）与组员电脑最终真实联调；切换 systemd/启用自启前再次确认。
2. **Frontend 组员**：确认是否清理 `frontend/src/mock/data.js` 示例 RTSP IP、`console.js` 历史路径注释；验证更换电脑后 HLS 基址/端口配置与实时监控页面；#49 JSON EOF 问题仍按既有记录处理。
3. **Backend/组长**：确认 `deploy/docker-compose.yml` 新增环境变量默认值保持团队用法兼容；确认示例种子 IP 是否调整；确认 P1.1 分支推送/PR 时机与实机切换审批流程。
4. **AI/树莓派**：确认实机已有 NCNN 模型 SHA256 与 `model_manifest.json` 一致、虚拟环境复用路径及 `Progress.update` 双指标修复在实机 launcher 中的实际代码；如实际采集命令不同，通过环境变量/隔离配置适配而不覆盖旧 launcher。


## 9. 实机部署准备阶段更新（2026-12-29）

### 9.1 实机环境与模型 SHA256 核对

用户提供的真实树莓派环境：IP `10.205.254.4`、用户 `jizhi`、Debian 13 aarch64、可用内存约 1.5 GiB、CPU 温度 61.3°C、`throttled=0x0`；LCD `/dev/fb0` (`fb_ili9486`)；`Linger=yes`；旧用户级 `purrwatch-visual.service` 为 `inactive`/`disabled`；当前无 `rpicam-vid`、`ffmpeg`、Python AI 运行进程；已有虚拟环境 `cv2`、`ncnn`、`picamera2`、`yaml`、`paho.mqtt.client` 均正常导入。

模型 SHA256 与 `deploy/portable/model_manifest.json` 比对结果（用户实机实测 vs 清单）：

| 文件 | 实机 SHA256（用户提供） | `model_manifest.json` | 结果 |
|---|---|---|---|
| `model.ncnn.bin` | `eefa86fa54a1fd2a2b2d55983d0d0893e0729521eebd564ed1677d1a67da9f4c` | `eefa86fa54a1fd2a2b2d55983d0d0893e0729521eebd564ed1677d1a67da9f4c` | ✅ 完全一致 |
| `model.ncnn.param` | `a95fa2e5a90332645b2dcb1a7fa1b2782fe890b73a761e5cbff59e5f9ce5b3ff` | `a95fa2e5a90332645b2dcb1a7fa1b2782fe890b73a761e5cbff59e5f9ce5b3ff` | ✅ 完全一致 |
| `metadata.yaml` | `26479c15874ff872b652c86a0f89892ebe4359f09e8bcc9dda84085af9d08621` | `26479c15874ff872b652c86a0f89892ebe4359f09e8bcc9dda84085af9d08621` | ✅ 完全一致 |

结论：P1.1 模型清单与实机 NCNN 640 模型一致，可在最终部署时复用实机模型，不需要重新下载/复制权重（直接 `PURRWATCH_PI_MODEL_DIR` 指向现目录或由清单自动搜索并通过 SHA256 校验）。

### 9.2 SSH 认证状态与只读 launcher 获取缺口

- 本轮实际执行 `ssh -o BatchMode=yes -o ConnectTimeout=10 jizhi@10.205.254.4 "echo OK; hostname; uname -a; ls -la ~/purrwatch-launcher"` 返回 `Permission denied (publickey,password)`：当前 OpenSSH 无免密公钥，需要交互式密码。按用户要求**未尝试绕过认证、未尝试密码猜测**。
- 因此尚未复制 `~/purrwatch-launcher/` 源码到本地，旧/新 launcher 逐项对比（摄像头采集参数、FFmpeg 推流参数、Progress 双指标修复、MQTT 连接配置、心跳机制、LCD、断线恢复、行为 A、进程退出资源释放）**保持待办**，不虚构已完成。
- 已提供手动执行的只读 SCP 指令（见 `docs/P1_1_PORTABLE_DEPLOYMENT.md` 5.1.1 节与本报告 9.5）：先 `ssh` 只读列出文件，再仅对列表中的 Python/Shell/测试/systemd 模板/文档逐个 `scp` 到本地暂存目录；明确排除完整 `local.json`、密码/Token 文件、`*.log`、`*.pid`、`*.state`、`*.db`、`.env*`。同时给出 `readlink`/`find`/`systemctl --user cat` 与脱敏 `local.json` 结构检查命令，用于核实运行时/模型/配置实际路径。
- 本轮未向树莓派写入任何文件，未安装/启用新版 systemd 服务，未修改旧启动程序与旧 `purrwatch-visual.service`。

### 9.3 本轮本地代码改进（基于已知实机环境）

1. **模型定位增强**：`models.py` 支持清单 `search_dir_name` + `search_dirs` 有界搜索（跳过 `.venv`/`node_modules`/缓存/输出目录，最多 3 层），Pi 模型清单新增 `~/purrwatch_pi_runtime`、`~/purrwatch_pi_lightweight_pipeline_eval`、`~/purrwatch_p1_scope_edge` 搜索目录；即使实机模型实际路径与默认候选不同，也可按真实路径自动发现并做 SHA256 校验；新增测试覆盖。
2. **旧进程/LCD 冲突检测增强**：`pi_launcher.detect_conflicts` 在原有旧服务/旧路径检查基础上，新增对裸 `purrwatch_service.py` 进程名、进程 cwd 位于 `purrwatch-launcher`、以及占用 `/dev/fb0` 的其他进程检测（排除本便携 `pi_launcher.py`/`pi_worker.py`/`portable_cli.py`）；拒绝新旧版本同时占用摄像头/LCD；新增测试覆盖。
3. **systemd 模板兼容**：用户级模板 `ExecStart` 改为 `/bin/bash __REPO_ROOT__/deploy/portable/pi/purrwatch-ctl.sh run`，避免 Windows 打包/文件权限导致脚本不可执行；文档命令统一使用 `bash deploy/portable/pi/purrwatch-ctl.sh ...`；结合实机 `Linger=yes` 记录用户级自启前提（仍不自动安装/启用）。
4. 更新部署指南中实机环境、模型 SHA256 比对、手动只读 SCP 指令及路径核实命令；后续补充旧 launcher 源码对比后测试更新为便携测试 29 passed、Scripts 全量 58 passed；Ruff check/format 通过。

### 9.4 独立部署方案（计划，尚未写入树莓派）

目标目录：`~/purrwatch_p1_1_deployment`（独立于旧 `~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge`、`~/purrwatch_pi_runtime`、`~/purrwatch_pi_lightweight_pipeline_eval`；不覆盖任何旧目录/文件；复用 `~/purrwatch_pi_runtime/.venv` 与实机 NCNN 模型；不重装依赖；暂不写文件/暂不安装 systemd，等待用户确认）。

待用户完成 9.2 只读 launcher 获取与关键路径核实、完成旧/新 launcher 对比及必要兼容修复后再执行以下计划（命令完整版见部署指南；以下仅列流程）：

```powershell
# Windows PowerShell：仅打包源码/配置模板/部署脚本（不含模型、视频、数据库、node_modules、.venv、.env、local.json、logs）
$wt = 'E:\English file\pet visual model	eam_integration\purrwatch_p1_1_deployment'
$pkg = Join-Path $env:TEMP 'purrwatch_p1_1_deploy.tgz'
tar --exclude=.git --exclude=.venv --exclude=node_modules --exclude=storage --exclude=data --exclude=frontend/dist --exclude=__pycache__ -czf $pkg -C $wt .
Get-FileHash $pkg -Algorithm SHA256
scp $pkg jizhi@10.205.254.4:~/
```

```bash
# 树莓派（等待用户确认后才执行）：解包到独立新目录（不覆盖旧目录）
test ! -e ~/purrwatch_p1_1_deployment
mkdir -p ~/purrwatch_p1_1_deployment
tar -xzf ~/purrwatch_p1_1_deploy.tgz -C ~/purrwatch_p1_1_deployment
cd ~/purrwatch_p1_1_deployment
# 只读配置解析（复用旧 local.json，但不在新目录写入旧配置）与诊断
PURRWATCH_PI_LOCAL_JSON="$HOME/purrwatch-launcher/local.json" PURRWATCH_PI_RUNTIME_SRC="$HOME/purrwatch_pi_runtime"   bash deploy/portable/pi/purrwatch-ctl.sh show-config
PURRWATCH_PI_LOCAL_JSON="$HOME/purrwatch-launcher/local.json" PURRWATCH_PI_RUNTIME_SRC="$HOME/purrwatch_pi_runtime"   bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://<windows-ip>:8000
# 启动/停止/状态（最终启动参数需与旧 launcher 审计对齐；LCD 有屏/无屏通过 --display on|off 验证）
PURRWATCH_PI_LOCAL_JSON="$HOME/purrwatch-launcher/local.json" PURRWATCH_PI_RUNTIME_SRC="$HOME/purrwatch_pi_runtime"   bash deploy/portable/pi/purrwatch-ctl.sh start
bash deploy/portable/pi/purrwatch-ctl.sh status
bash deploy/portable/pi/purrwatch-ctl.sh stop
```

验收要点（待执行）：推流/RTSP 与 MediaMTX 可播放、AI 推理/MQTT tracking 与 zone 发布（行为 A，无重复进食/饮水/禁区 event）、摄像头心跳与后端 offline/online 状态、LCD `/dev/fb0` 有屏显示、`--display off` 无屏运行、SSH 断开后继续运行、断流/重连恢复、旧 `purrwatch-visual.service` 仍 inactive/disabled 且可回滚启动；全部通过后再讨论是否安装/启用独立用户级 `purrwatch-portable.service`（需再次确认）。

### 9.5 需要用户手动执行的只读命令（摘要）

```powershell
# 交互式输入密码，只读列出旧 launcher 文件（排除凭据/日志/状态）
ssh jizhi@10.205.254.4 "find ~/purrwatch-launcher -maxdepth 3 -type f ! -name 'local.json' ! -name '*.log' ! -name '*.pid' ! -name '*.state' ! -name '*.db' ! -name '*.sqlite*' ! -name '.env*' ! -name '*token*' ! -name '*secret*' -printf '%P\n' | sort"
$stage = "C:\Users\31384\AppData\Local\Temp\opencode\pi_launcher_readonly"
New-Item -ItemType Directory -Force -Path $stage | Out-Null
# 根据实际列表逐个复制明确需要的文件，例如：
scp jizhi@10.205.254.4:~/purrwatch-launcher/purrwatch_service.py "$stage\"
# scp jizhi@10.205.254.4:~/purrwatch-launcher/<start/stop/status>.sh "$stage\"
# scp jizhi@10.205.254.4:~/purrwatch-launcher/<systemd模板或文档> "$stage\"
```

```bash
# 树莓派只读核实运行时/模型/配置路径与 redacted local.json 结构
readlink -f ~/purrwatch_pi_runtime/.venv/bin/python
find ~/purrwatch_pi_runtime ~/purrwatch_pi_lightweight_pipeline_eval -maxdepth 5 \
  \( -name tracker_standalone.py -o -name metadata.yaml -o -name model.ncnn.bin -o -name 'local*.yaml' \) -print
systemctl --user cat purrwatch-visual.service
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / "purrwatch-launcher/local.json"
if p.exists():
    d = json.loads(p.read_text(encoding="utf-8"))
    def shape(o):
        if isinstance(o, dict): return {k: shape(v) for k, v in o.items()}
        if isinstance(o, list): return [shape(v) for v in o]
        return type(o).__name__
    print(json.dumps(shape(d), ensure_ascii=False, indent=2))
PY
```

> 后续待用户提供上述只读输出/旧 launcher 源码后：逐项对比日志并在需要时修正 `scripts/portable/pi_launcher.py` 的采集/FFmpeg/配置映射；重新运行测试；再提交部署计划等待确认。仍不 push、不创建 PR、不修改远端分支。


## 10. 旧版 launcher 源码审计与最终兼容性修复（2026-12-29 更新）

### 10.1 只读获取的旧版源码与安全范围

已读取本地暂存 `$env:TEMP\opencode\pi_launcher_readonly` 中 9 个文件（`purrwatch_service.py`、`camera_heartbeat.py`、`purrwatch.sh`、`start_purrwatch.sh`、`status_purrwatch.sh`、`stop_purrwatch.sh`、`purrwatch-visual.service`、`README.md`、`test_launcher.py`），仅用于只读审计与兼容性修复；未复制/读取完整 `local.json`、密码、Token、日志或运行状态文件，未修改旧 launcher 或旧 systemd 服务，也未向树莓派写入任何文件。

### 10.2 新旧 launcher 全部兼容性对比结论

| 项目 | 旧版实机 launcher（源码事实） | P1.1 新版（本轮修复后） | 结果 |
|---|---|---|---|
| 虚拟环境路径 | `~/purrwatch_pi_runtime/.venv/bin/python`（`readlink -f` 为 `/usr/bin/python3.13`，但必须通过 venv 路径启动） | `purrwatch-ctl.sh` 默认使用 venv 路径；`PiSettings.python_executable` 固定保留 venv 路径（`PURRWATCH_PI_PYTHON` 可覆盖），worker 启动使用该路径而非 `sys.executable`/readlink 真实路径 | ✅ 已修复并测试 |
| 旧 `local.json` 8 字段迁移 | `host/username/password/api_port/mqtt_port/rtsp_port/camera_id/framebuffer`；API 8001、MQTT 1883、RTSP 8554、`/dev/fb0`；权限 0600 | 自动只读复用 `~/purrwatch-launcher/local.json`，完整映射 8 字段：`host` 作为 API/MQTT/RTSP 主机，派生 `api_base=http://host:api_port`、`rtsp_url=rtsp://host:rtsp_port/camera_id`；`show-config` 脱敏（`password=***`），POSIX 权限过宽拒绝/告警；无需重新输入配置 | ✅ 已修复并测试 |
| 旧边缘 YAML 配置复用 | `~/purrwatch_p1_scope_edge/configs/p1_cam_bowls.yaml`，校验 `camera_id` 一致 | 默认优先只读复用该旧 YAML（不改旧目录），解析结果写新目录 `storage/portable/pi/pi_runtime_config.yaml`（0600）；`camera_id` 不一致时明确报错 | ✅ 已对齐 |
| AI 运行参数 | `source=RTSP/TCP`、`device=cpu`、`infer_fps=2.0`、`identity=false`、MQTT enabled、`feeding=false`、全部 anomalies=false（实机临时测试口径）、output=null、PiDetector 4 线程 | 默认 `infer_fps=2.0`、`cpu`、TCP、`identity=false`、MQTT enabled/host/port、`feeding=false`、`output=null`；**正式默认 `event_profile=behavior_a`**（仅关 feeding/zone_intrusion，保留正式 YAML 的纯视觉异常），`legacy_test` 仅显式调试使用，`config` 沿用 YAML；线程默认 4 | ✅ 已对齐正式行为 A 默认 |
| 摄像头采集参数 | `rpicam-vid -t 0 --width 640 --height 480 --framerate 30 --codec h264 --inline --nopreview -o -` | 默认参数逐项一致；无 rpicam-vid 时回退 libcamera-vid；支持 `PURRWATCH_PI_CAMERA_CMD` 覆盖 | ✅ 已完全对齐 |
| FFmpeg 推流参数 | `ffmpeg -nostdin -hide_banner -loglevel warning -nostats -progress pipe:1 -stats_period 1 -f h264 -r 30 -i pipe:0 -c:v copy -f rtsp -rtsp_transport tcp <rtsp_url>` | 默认参数逐项一致（含 `-nostdin/-stats_period 1/-r 30/pipe:0/-c:v copy`）；progress stdout 解析，stderr 写 `ffmpeg.log`；支持 `PURRWATCH_PI_FFMPEG_CMD` 覆盖 | ✅ 已完全对齐 |
| Progress 健康检查修复 | `Progress.update` 同时跟踪 `frame` 与 `out_time_us`，仅严格递增计进展；`stream_healthy` 要求 camera/ffmpeg 存活且 `progress.age()<8s`；25s 启动后仍无进展重启推流；无进展时健康为 false | `Progress` 复刻字符串行/双指标/严格递增/8s/`age()` 初始 inf 语义；`PublisherProcess` 实现 25s 启动宽限、8s 健康判断、5s 重试 | ✅ 已完全对齐并保留修复 |
| 摄像头心跳 | 仅当推流健康（两进程存活+进度前进）时登录并调用 `camera_heartbeat.py --once`；token 通过环境变量传递；失败清 token；每 10s；推流不健康不发心跳 | `HeartbeatWorker` 增加 `stream_ok_fn` 门控，仅推流健康时登录/发送；`POST /api/auth/login` 与 `/api/cameras/<id>/heartbeat` payload/Authorization 与旧脚本一致；token 存内存不写命令行/日志；有凭据时失败清 token；每 10s；后端不可用时等待重试 | ✅ 已对齐 |
| LCD 显示 | 强制 `FramebufferDisplay(framebuffer)`，`/dev/fb0` 必须可写 | 默认 `auto`（实机 `/dev/fb0` 可写即启用）；`--display on` 校验可写、`off` 支持无屏；framebuffer 复用旧 `local.json` | ✅ 兼容有屏 + 新增无屏 |
| 断线恢复 | 推流失败/25s 无进展 → 停 AI/ffmpeg/camera，5s 后重启推流；AI 仅在推流健康后启动；AI 退出 5s 后重启；AI 写 `ai_progress.json` 每 2s，60s 无新帧重启 AI | 逐项复刻：推流失败/25s 无进展时先停 AI 再重启推流、5s 重试；AI 仅在 stream_healthy 后启动、退出 5s 后重启；`pi_worker` 无论有无 LCD 都以 0600 原子写 `ai_progress.json`（pid/frames/monotonic），60s 无新帧重启 AI；状态文件含 `state/stream_healthy/camera_pid/ffmpeg_pid/ai_pid/last_heartbeat_ok/ai_frames_since_restart/ai_frame_age_s` | ✅ 已对齐 |
| 行为 A/MQTT/ROI/称重/身份 | 实机临时配置关闭 Re-ID、AI feeding 与全部 anomalies，仍发 tracking/zone 并接收 ROI；后端融合唯一事件源 | **正式默认 `behavior_a`**：`identity.enabled=false` 强制、`feeding.enabled=false`、`zone_intrusion.enabled=false`，保留正式配置的 prolonged_stay/cat_conflict/abnormal_activity；`legacy_test` 仅显式调试；不改 MQTT/ROI/称重融合/Backend | ✅ 已对齐正式行为 A |
| 进程退出与资源释放 | `stop_process` terminate→wait 5s→kill→wait；先停 AI 再停 ffmpeg/camera；systemd `KillMode=control-group`、`UMask=0077`、`Restart=on-failure`、`RestartSec=5`、`StartLimitIntervalSec=0` | `_stop_process` 同样 terminate→5s→kill；停止顺序 AI→ffmpeg/camera；Publisher 启动异常自动清理子进程/log；`pi_worker` 关闭 LCD；新用户级模板已加入相同 KillMode/UMask/Restart/StartLimit 参数；只按 pidfile+/proc cmdline 停止本 launcher，不杀无关进程 | ✅ 已对齐 |
| 冲突互斥 | 启动检查旧用户级服务 active、已有 `rpicam-vid` 进程；同一 camera_id 不并发 AI/心跳 | 检测旧服务 active、旧 `purrwatch_service.py`（含裸文件名/cwd）、旧 edge 进程、已有 `rpicam-vid`/`libcamera-vid` 进程、LCD `/dev/fb0` 占用；冲突拒绝启动；不改/不杀其他进程 | ✅ 已对齐并增强 |

### 10.3 本轮本地修复与测试结果

修复：
- `scripts/portable/pi_launcher.py`：旧 `local.json` 8 字段映射/派生 URL/端口；旧 edge YAML 优先只读复用；`infer_fps=2.0`、正式默认 `event_profile=behavior_a`（`legacy_test` 仅显式调试）、`python_executable` 保留 venv 路径；旧精确摄像头/FFmpeg 参数；Progress 8s 严格双指标健康与 25s 启动宽限；心跳仅在推流健康时发送；AI 进度文件 0600 与 60s stall 看门狗；5s 重试；状态文件旧字段；`_stop_process` terminate/kill 语义；旧配置权限检查；冲突检测增加摄像头采集进程。
- `scripts/portable/pi_worker.py`：独立于 LCD 的进度回调与 0600 原子 `ai_progress.json`（每 2s），支持 `--progress-file`；显示 `auto/on/off`。
- `scripts/portable/ffmpeg_progress.py`：兼容旧 `update("key=value")`、严格递增、`frame`/`out_time_us` 双指标、`age()`/8s 超时语义。
- `deploy/portable/pi/purrwatch-portable.service.in`：对齐旧 `KillMode=control-group`/`UMask=0077`/`Restart`/`StartLimitIntervalSec=0`，独立服务名 `purrwatch-portable.service`，`ExecStart=/bin/bash … purrwatch-ctl.sh run`（不修改旧 `purrwatch-visual.service`）。
- `deploy/portable/model_manifest.json` + `models.py`：实机 SHA256 三项一致；有界模型目录搜索。
- 新增打包工具 `scripts/portable/package.py` + CLI `package`，以及旧配置迁移/参数/Progress/心跳门控/Publisher/资源释放/打包校验测试。

测试（本轮重新执行）：
- `pytest scripts/tests -q`：**58 passed**（其中 `test_portable_deploy.py` **29 passed**）
- `ruff check .`：**All checks passed**；`ruff format --check .`：**156 files already formatted**
- 旧 launcher `test_launcher.py` 的核心语义（Progress 双指标、无进展不健康、进度过期、推流不健康不发心跳、token 不进入命令行、失败清 token、0600 私有文件、terminate/kill、AI 看门狗忽略旧 pid 等）已在新测试中对应覆盖并通过。
- 现有 AI/Backend/Frontend/Simulator 代码与契约未改动；此前回归结果保持：AI 417 passed、Backend 111 passed、MQTT 1 passed、Frontend 17 passed/lint/format/build 通过、Simulator 46 passed/13 skipped。

### 10.4 独立部署包与 SHA256

本地已生成（`storage/portable/dist/`，已忽略不入 Git）：

- 压缩包：`purrwatch_p1_1_deployment_20261229.tar.gz`
- 大小：**106,796 bytes**；文件数：**48**
- SHA256：**`3e8361ead064169373c091171aae9561d1763eb13407cc7eb7a4561e0cf84d6a`**
- 校验文件：`purrwatch_p1_1_deployment_20261229.tar.gz.sha256`，内容为上述 SHA256 + 文件名（`sha256sum -c` 兼容）。
- 内容范围：`ai-service/app`、`ai-service/configs` 模板、`ai-service/requirements-*.txt`、`scripts/portable*`、`scripts/camera_heartbeat.py`、`deploy/portable/pi/*`、`deploy/portable/model_manifest.json`、`deploy/portable/deploy.env.example`、`docs/P1_1_PORTABLE_DEPLOYMENT.md`；**不含**模型权重/视频/数据库/`.env`/`local.json`/日志/状态/`storage`/虚拟环境/`node_modules`。

### 10.5 树莓派实机部署操作步骤（等待用户确认后执行，当前未写入树莓派）

Windows PowerShell（会提示输入 jizhi 密码；先上传压缩包与校验文件）：

```powershell
$dist = "E:\English file\pet visual model\team_integration\purrwatch_p1_1_deployment\storage\portable\dist"
$pkg  = "purrwatch_p1_1_deployment_20261229.tar.gz"
Get-FileHash -Algorithm SHA256 (Join-Path $dist $pkg)
scp (Join-Path $dist $pkg) jizhi@10.205.254.4:~/
scp (Join-Path $dist "$pkg.sha256") jizhi@10.205.254.4:~/
```

树莓派（校验 → 独立目录解压 → 只读配置/诊断；不覆盖旧 launcher/旧 AI 项目/模型/venv/旧 systemd）：

```bash
cd ~
sha256sum -c purrwatch_p1_1_deployment_20261229.tar.gz.sha256
test ! -e ~/purrwatch_p1_1_deployment
mkdir -p ~/purrwatch_p1_1_deployment
tar -xzf purrwatch_p1_1_deployment_20261229.tar.gz -C ~/purrwatch_p1_1_deployment
cd ~/purrwatch_p1_1_deployment

# 只读解析旧配置（自动复用 ~/purrwatch-launcher/local.json；password 应显示 ***）
bash deploy/portable/pi/purrwatch-ctl.sh show-config
# 只读诊断（不会写文件；验证 venv 路径/模型 SHA256/runtime/配置/LCD；如提供 PURRWATCH_TOKEN 可查登录态）
bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://10.205.254.104:8001
```

启动、状态、停止与验收：

```bash
bash deploy/portable/pi/purrwatch-ctl.sh start
sleep 15
bash deploy/portable/pi/purrwatch-ctl.sh status
tail -n 80 storage/portable/pi/logs/camera.log storage/portable/pi/logs/ffmpeg.log storage/portable/pi/logs/worker.log

# 验收：Windows Backend /api/cameras/cam_bowls/tracking、HLS 播放、前端检测框、LCD；
# status: stream_healthy=true、camera_pid/ffmpeg_pid/ai_pid 存活、ai_frames_since_restart 增长、ai_frame_age_s 较小；
# 推流断流恢复（停止/恢复 rpicam-vid 或网络）、SSH 断开重连后帧计数继续增长、心跳在线/离线切换。
bash deploy/portable/pi/purrwatch-ctl.sh stop

# 无屏模式验证
bash deploy/portable/pi/purrwatch-ctl.sh start --display off
bash deploy/portable/pi/purrwatch-ctl.sh status
bash deploy/portable/pi/purrwatch-ctl.sh stop
# 恢复默认有屏（/dev/fb0）
bash deploy/portable/pi/purrwatch-ctl.sh start
```

### 10.6 回滚方案（保持旧版可用，当前未执行任何写操作）

1. 停止新版：`cd ~/purrwatch_p1_1_deployment && bash deploy/portable/pi/purrwatch-ctl.sh stop`（只停止本 launcher 拥有的 camera/ffmpeg/AI 子进程，清理新目录下 pid/进度/状态文件；不杀旧服务/无关进程）。
2. 确认旧版未被修改：`~/purrwatch-launcher`、`~/purrwatch_p1_scope_edge` 无写入；旧 `systemctl --user status purrwatch-visual.service` 仍为 inactive/disabled（本轮未安装/启用旧服务或新服务）。
3. 恢复旧版（按需，等待确认）：`~/purrwatch-launcher/start_purrwatch.sh`（旧版仍使用原目录/原 local.json/原模型/原 venv）；或按原方法手动停止后直接保留旧版状态。
4. 新版目录可整体保留/移动到备份位置（`~/purrwatch_p1_1_deployment` 独立目录，不删除任何旧数据/模型/虚拟环境）；如后续安装过新的用户级 `purrwatch-portable.service`，执行 `systemctl --user disable --now purrwatch-portable.service`（本轮未安装/未启用）。
5. 未 push、未创建 PR、未修改远端分支；本地改动仅在 `feat/ai-portable-deployment` 分支。

> 当前等待用户确认后才执行上传/解压/启动/验收；未确认前不向树莓派写入、不安装/启用 systemd、不切换旧服务。


## 11. 正式部署默认行为 A 修正与最终打包确认（2026-12-29）

按用户要求完成以下最终修正（保留此前全部兼容性修复）：

1. **默认事件口径改为正式行为 A**：
   - `event_profile` 默认值由 `legacy_test` 改为 **`behavior_a`**（`pi_launcher.py` 解析默认、异常回退默认、CLI 帮助与文档均更新）；
   - 默认 `behavior_a`：`identity.enabled=false`、`feeding.enabled=false`、`anomalies.zone_intrusion.enabled=false`，保留正式 YAML 中 `prolonged_stay`/`cat_conflict`/`abnormal_activity` 等独立视觉异常；
   - 保留 `tracking`/`zone` 发布与后台 ROI 热更新；后台称重融合及相关事件唯一源不变；不重复生成进食/饮水/禁区 event；
   - `legacy_test` 仅作为显式调试模式：`--event-profile legacy_test` 或 `PURRWATCH_PI_EVENT_PROFILE=legacy_test`（或旧 `local.json` 显式 `event_profile` 字段），此时关闭全部 AI anomalies；`config` 完全沿用 YAML。
2. **默认行为一致性检查**：
   - `deploy/portable/pi/pi_cam_bowls.yaml`：feeding=false、zone_intrusion=false、identity=false、prolonged_stay/cat_conflict/abnormal_activity=true（与 behavior_a 一致），并补充默认口径注释；
   - `deploy/portable/pi/purrwatch-ctl.sh`：增加 `cd "$REPO_ROOT"`，确保从新部署目录运行并加载新包内 AI；
   - `deploy/portable/pi/purrwatch-portable.service.in`：默认 `run` 不带 `--event-profile legacy_test`，即运行正式 behavior_a；独立服务名/旧服务未改动；
   - `deploy/portable/deploy.env.example`：增加 `PURRWATCH_PI_EVENT_PROFILE=behavior_a` 示例注释；
   - `docs/P1_1_PORTABLE_DEPLOYMENT.md` 与本报告同步更新。
3. **确认使用新部署包内 AI 代码，而非旧 P1 scope app**：
   - `pi_worker.py` 计算 `ai_service_dir = <部署根>/ai-service`，导入顺序保证新包 `ai-service` 在 `sys.path` 最前；启动时调用 `_ensure_app_origin(app.__file__, ai_service_dir)` 强制校验 `app` 位于新部署目录 `ai-service/app` 下，否则报错退出，绝不回退到 `~/purrwatch_p1_scope_edge/app`；
   - `pi_launcher.py` 启动 worker 时设置 `cwd=<部署根>`；`purrwatch-ctl.sh` 也 `cd` 到新部署根；
   - 旧 `~/purrwatch_p1_scope_edge` 只读复用其 YAML 配置（不修改、不导入其 app 源码）；模型/运行时/venv 只读复用（venv 路径保留 `~/purrwatch_pi_runtime/.venv/bin/python`，不使用 readlink 后的系统 Python）。
4. **Windows 正式联调端口匹配树莓派已有配置**：
   - 便携 Compose 默认端口改为：Backend **8001**（与旧 `local.json api_port=8001` 对齐）、MQTT 1883、Frontend 8080、RTSP 8554、HLS 8888；`compose.py`、`diagnostics.py`、`portable_cli.py`、`diagnose.ps1`、`pi_launcher.py` 默认 API 端口同步为 8001；
   - 团队 `deploy/docker-compose.yml` 在环境变量未设置时仍保持原默认 8000（仅 P1.1 便携脚本显式设置 `PURRWATCH_BACKEND_PORT=8001`），不破坏团队既有用法；
   - 测试验证 Pi 默认 `api_port == Windows portable backend_port == 8001`、`mqtt_port 1883`、`rtsp_port 8554`；此前替代端口（18883/18000 等）仅为历史测试，不再作为正式默认。
5. **测试与打包**：
   - 新增 `test_default_event_profile_is_behavior_a_regression`（默认 behavior_a、legacy_test 仅显式 CLI/env、模板/systemd/ctl 一致性）与 `test_worker_guarantees_new_package_ai_app_origin`（新包 app 来源校验）；
   - `pytest scripts/tests -q`：**58 passed**（`test_portable_deploy.py` **29 passed**）；`ruff check .` 全部通过；`ruff format --check .` 156 files formatted；
   - 重新生成部署包：`storage/portable/dist/purrwatch_p1_1_deployment_20261229.tar.gz`（**106,796 bytes**，48 个文件）；
   - 新 SHA256：**`3e8361ead064169373c091171aae9561d1763eb13407cc7eb7a4561e0cf84d6a`**；`.sha256` 已生成并用 `portable_cli.py package --verify-only` 校验通过；压缩包列表确认含新 `ai-service/app`、`scripts/portable/pi_launcher.py`、`scripts/portable/package.py`、`deploy/portable/model_manifest.json`、`deploy/portable/pi/purrwatch-ctl.sh`，无 `local.json`/`.env`/权重/日志/数据库。

### 11.1 最终上传、校验、解压、启动命令（等待用户确认后执行）

```powershell
$dist = "E:\English file\pet visual model\team_integration\purrwatch_p1_1_deployment\storage\portable\dist"
$pkg  = "purrwatch_p1_1_deployment_20261229.tar.gz"
Get-FileHash -Algorithm SHA256 (Join-Path $dist $pkg)
# 期望 SHA256: 3e8361ead064169373c091171aae9561d1763eb13407cc7eb7a4561e0cf84d6a
scp (Join-Path $dist $pkg) jizhi@10.205.254.4:~/
scp (Join-Path $dist "$pkg.sha256") jizhi@10.205.254.4:~/
```

```bash
cd ~
# 校验失败必须停止：使用严格模式检查，失败则不继续
sha256sum -c purrwatch_p1_1_deployment_20261229.tar.gz.sha256 || { echo "SHA256 校验失败，已停止"; exit 1; }
# 目标目录已存在必须停止，不覆盖旧目录
if [ -e ~/purrwatch_p1_1_deployment ]; then echo "目标目录已存在，已停止（不覆盖）"; exit 1; fi
mkdir -p ~/purrwatch_p1_1_deployment
tar -xzf purrwatch_p1_1_deployment_20261229.tar.gz -C ~/purrwatch_p1_1_deployment
cd ~/purrwatch_p1_1_deployment

# 只读确认默认 behavior_a、旧配置迁移（password=***）、模型/venv/旧 edge 配置只读复用
bash deploy/portable/pi/purrwatch-ctl.sh show-config
bash deploy/portable/pi/purrwatch-ctl.sh diagnose --platform pi --api-base http://10.205.254.104:8001

# 正式手动启动验收（默认 behavior_a；不启用系统 systemd 自启）
bash deploy/portable/pi/purrwatch-ctl.sh start
sleep 15
bash deploy/portable/pi/purrwatch-ctl.sh status
tail -n 80 storage/portable/pi/logs/camera.log storage/portable/pi/logs/ffmpeg.log storage/portable/pi/logs/worker.log

# 无屏模式验证（可选）
bash deploy/portable/pi/purrwatch-ctl.sh stop
bash deploy/portable/pi/purrwatch-ctl.sh start --display off
bash deploy/portable/pi/purrwatch-ctl.sh status
bash deploy/portable/pi/purrwatch-ctl.sh stop
bash deploy/portable/pi/purrwatch-ctl.sh start

# 回滚/停止
bash deploy/portable/pi/purrwatch-ctl.sh stop
```

- 不启用开机自启；不安装/不修改旧 `purrwatch-visual.service`；不覆盖旧 launcher/旧 P1 scope 目录/模型/虚拟环境。
- 如目标目录已存在、SHA256 失败或任何预检失败，命令会停止，不覆盖。等待用户确认后再执行上传/解压/启动。


## 12. Windows 录像依赖补充（install/diagnose）与真实摄像头测试记录（2026-12-29）

> 历史基线说明：本章记录基于合并 `team/main@c895cd9` 前的 `b23fc2d`；其中 2026-12-29 的实测事实与日期保持原样。“连续自动录像/当天前端回放待组员完善、仅录制结束后登记”等属于当时历史状态，当前主干已实现（团队主干成果），见第 13 节。

### 12.1 本轮范围与边界

本轮仅针对真实树莓派录像测试暴露的 Windows 缺失依赖做小范围补充，**不修改** AI 识别核心代码、树莓派 launcher/部署包（`scripts/portable/pi_*`、`deploy/portable/pi/*`、`package.py` 与既有 `.tar.gz` 均未改动/未重打包）、Backend/Frontend 业务逻辑、MQTT/ROI/行为 A/称重融合契约；**不实现新的常驻录像服务**、**不默认启动录像**；不修改 MediaMTX 配置；未 push、未创建 PR。

### 12.2 修改文件与实现

| 文件 | 修改内容 |
|---|---|
| `deploy/portable/windows/install.ps1` | 新增 `-WithRecording`（可选开关）与可选 `-RecordingPython`/`PURRWATCH_RECORDING_PYTHON`；始终检查并复用已有 `ffmpeg`/`ffprobe`（PATH 或 WinGet 用户包目录）和实际执行录像脚本 Python 的 `httpx`，已存在时不重复安装；基础部署模式缺少录像依赖仅 `Write-Warn2` 警告、不计失败；`-WithRecording` 时缺失 FFmpeg/ffprobe 才执行 `winget install --id Gyan.FFmpeg -e --scope user ...`，若当前为管理员上下文则拒绝执行 `--scope user` 并提示改用普通（非管理员）PowerShell 或手动安装；安装后明确提示关闭并重新打开 PowerShell（或注销/重新登录）刷新 PATH；`httpx` 仅在其缺失时安装到实际执行录像脚本的 Python 环境并打印解释器路径；不启动录像 |
| `deploy/portable/windows/diagnose.ps1` | 新增 `-WithRecording` 开关，映射为 `portable_cli.py diagnose --require-recording` |
| `scripts/portable/diagnostics.py` | `DiagnosticContext` 新增 `require_recording`；新增 `find_ffmpeg_tool`、`check_recording_tools`、`check_recording_httpx`、`check_recording_storage`、`check_recording_dependencies`（类别 `recording`）：检查 FFmpeg/ffprobe（PATH + WinGet 目录兜底，并提示 PATH 刷新）、`httpx`（当前诊断/录像 Python 环境并显示解释器路径）、录像存储目录可写性（`PURRWATCH_STORAGE_DIR` 或 `storage/recordings`，临时探针写入后删除）；Windows 诊断默认缺依赖/目录不可写为 `warn`，`--require-recording` 时为 `fail`；Pi 侧该检查为 `na` |
| `scripts/portable_cli.py` | `diagnose` 新增 `--require-recording`（兼容别名 `--with-recording`），传入 `DiagnosticContext.require_recording` |
| `scripts/tests/test_portable_deploy.py` | 新增 `test_recording_dependency_diagnostics_optional_and_required`（ffmpeg/ffprobe 缺失 warn/fail、已有 pass、WinGet 目录兜底、httpx 缺失 warn/fail/存在 pass、存储目录可写/pass、路径被文件占用 warn/fail、环境变量目录解析、三项聚合）；新增 `test_windows_recording_dependency_scripts_are_opt_in`（PS 脚本可选开关/复用逻辑/管理员冲突提示/PATH 刷新提示/`--scope user`/`start.ps1` 不启动录像、CLI `--require-recording` 上下文） |
| `docs/P1_1_PORTABLE_DEPLOYMENT.md` | 第 3 节补充 `-WithRecording` 安装行为、复用与 PATH 刷新/管理员上下文说明；第 7 节补充录像依赖/存储可写性诊断及 warn/fail 口径；第 10 节补充故障排查项；新增第 13 节“Windows 手动录像测试流程”（实际 Backend 端口默认 8001、`media_pipeline.py` 命令、仅录制结束后登记、不声称自动连续录像）与真实摄像头测试记录 |

未修改文件/范围：`ai-service/app/*`、`scripts/portable/pi_launcher.py`、`scripts/portable/pi_worker.py`、`deploy/portable/pi/*`、`scripts/portable/package.py`、已有部署压缩包、`backend/app/*`、`frontend/src/*`、`deploy/mediamtx/mediamtx.yml`、行为 A/ROI/MQTT 模板与契约。

### 12.3 真实摄像头录像测试记录与自动登记复测（基于用户实机反馈，如实记录）

- 测试环境：Windows P1.1 部署主机 + 真实树莓派 **OV5647 摄像头** RTSP 流（经 MediaMTX `cam_bowls`）；时间 2026-12-29。
- 初始问题与第一次录制（120 秒）：
  - Windows 初始缺少 FFmpeg 和 ffprobe；录像 Python 环境缺少 `httpx`；
  - 安装 FFmpeg 后，现有 `scripts/media_pipeline.py` 成功录制 120 秒真实摄像头视频，生成 **2 段 MP4**；
  - 数据库自动登记因缺少 `httpx` 失败；安装 `httpx` 后通过现有 `POST /api/recordings` API **手动补登记成功**。
- Windows 录像依赖安装与诊断复测：`install.ps1 -WithRecording` / `diagnose.ps1 -WithRecording` 相关检查已通过。
- 第二次录制（30 秒）与自动登记复测：
  - 生成 **1 段 MP4**；
  - 现有 `scripts/media_pipeline.py --register` **自动登记成功**，输出 `recordings 入库 1/1 段`。
- 数据库查询结果：`GET /api/recordings?camera_id=cam_bowls` 返回 **3 条记录**，全部 `status=ready`、`available=true`；总录像时长 **150 秒**，总大小 **29.79 MB**。
- 网络断联与恢复（P1.1 树莓派 launcher 实机观察）：
  - 网络断联后 launcher **PID 保持 6707**；
  - 摄像头、FFmpeg、AI 及心跳均**自动恢复**；
  - 观察到 **publisher 重启计数 96**；后续考虑长时间断网重试退避优化（本轮不修改 launcher/部署包）。
- 仍未完成/不声称完成：
  - **连续自动录像**待组员完善（当前仅支持手动运行 `media_pipeline.py`，录制结束后登记）；
  - **当天前端回放**待组员完善/确认；本轮未执行前端回放验收，不虚构前端回放结果。
- 验收证据：`docs/evidence/2026-12-29/p1_1_real_camera_recording_acceptance.md`（仅脱敏文字记录，不含录像/数据库/Token）。

### 12.4 本轮本地验证结果

- `pytest scripts/tests/test_portable_deploy.py -q`：**31 passed**
- `pytest scripts/tests -q`：**60 passed**
- `ruff check .`：**All checks passed**；`ruff format --check .`：**156 files already formatted**
- PowerShell 脚本解析（`deploy/portable/windows/*.ps1`）：全部通过
- `portable_cli.py diagnose --help`：已出现 `--require-recording, --with-recording`
- 未运行真实摄像头/Docker 启动/视频写入/数据库写入；未提交任何录像、数据库、密码或 Token。

### 12.5 验收清单（2026-12-29 复测更新）

| 验收项 | 状态 | 证据/说明 |
|---|---|---|
| 基础部署模式缺少录像依赖仅提示警告 | 已通过（本地自动化） | `check_recording_tools`/`check_recording_httpx`/`check_recording_storage` 在 `require_recording=False` 下返回 `warn`，不阻断基础部署 |
| 启用录像模式缺少 FFmpeg/ffprobe/httpx 判定失败 | 已通过（本地自动化） | `require_recording=True` 下返回 `fail`；`diagnose.ps1 -WithRecording` 传 `--require-recording` |
| 检查并复用已有 FFmpeg、ffprobe、httpx，不重复安装 | 已通过（用户实机） | Windows 录像依赖安装及诊断已通过相关检查；脚本先检测 PATH/WinGet 目录与目标 Python 的 `httpx`，存在则复用 |
| FFmpeg 用户范围安装避免管理员上下文冲突 | 已实现并实机安装通过 | 管理员上下文拒绝 `winget --scope user` 并提示普通 PowerShell 或手动安装；用户实机已完成 FFmpeg 安装 |
| 安装后明确提示 PATH 刷新要求 | 已通过（脚本实现/实机检查） | `install.ps1` 提示关闭并重新打开 PowerShell 刷新 PATH；非 PATH 但 WinGet 目录命中时诊断也提示刷新 |
| httpx 安装到实际执行录像脚本的 Python 环境 | 已通过（用户实机） | 安装 `httpx` 后首次 120 秒录像通过 API 手动补登记成功，第二次 30 秒脚本自动登记成功 |
| 录像存储目录可写性检查 | 已通过（本地自动化/实机诊断） | 可写目录 `pass`、被文件占用路径在基础模式 `warn`/录像模式 `fail`，探针文件自动清理；实机诊断通过 |
| 默认不启动录像、不影响基础部署 | 已通过（静态/回归测试） | `start.ps1` 无 `media_pipeline`/录像启动逻辑；基础部署测试全部通过 |
| 首次真实摄像头 120 秒录像生成 2 段 MP4 | 已通过（用户实机） | 生成 2 段 MP4；安装 httpx 后通过现有 API 手动补登记成功 |
| 第二次真实摄像头 30 秒录像自动登记 | 已通过（用户实机） | 生成 1 段 MP4，脚本输出 `recordings 入库 1/1 段` |
| 3 条录像记录状态与总时长/大小 | 已通过（用户实机） | `GET /api/recordings?camera_id=cam_bowls` 返回 3 条，全部 `status=ready`、`available=true`；总时长 150 秒，总大小 29.79 MB；真实 OV5647 摄像头 RTSP 流 |
| 网络断联后自动恢复（launcher PID 保持） | 已通过（用户实机观察） | 断联后 launcher PID 保持 6707，摄像头、FFmpeg、AI、心跳自动恢复；记录 publisher 重启计数 96 供后续长时间断网退避优化 |
| 更新中文部署文档与验收清单 | 已完成 | `docs/P1_1_PORTABLE_DEPLOYMENT.md` 第 13.4 节、本报告第 12.3/12.5 节、验收证据文件 |
| 不修改 AI 核心/Pi launcher/部署包/Backend/Frontend/契约 | 已遵守 | 本轮仅更新文档与验收证据，未改代码、launcher、Backend/Frontend 或部署包 |
| 不提交录像/数据库/密码/Token，未 push/未建 PR | 已遵守 | 未新增二进制/数据/凭据文件；仅本地文档与证据变更 |
| 连续自动录像 | 待组员完善 | 当前仅手动运行脚本、录制结束后登记；不声称已支持正式自动连续录像 |
| 当天前端回放 | 待组员完善/确认 | 本轮未执行前端回放验收，不虚构前端回放结果 |

### 12.6 本次更新范围（仅文档与验收证据）

- 本次仅更新 `docs/P1_1_PORTABLE_DEPLOYMENT.md`、`docs/P1_1_PORTABLE_DEPLOYMENT_REPORT.md` 和新增 `docs/evidence/2026-12-29/p1_1_real_camera_recording_acceptance.md`。
- 未修改任何业务/launcher/安装/诊断代码，未提交真实录像 MP4、数据库、日志、密码或 Token；未 push、未创建 PR。


## 13. 同步 team/main@c895cd9 后的交付状态、验证区分与最终检查（2026-12-29）

### 13.1 同步结果与保护范围

- 以**普通 merge** 将 `team/main@c895cd9` 合入当前 `feat/ai-portable-deployment`（合并提交 `eb9c206`），保留已有提交历史，不使用 rebase 或 force push。
- 完整保留团队主干 PR #50/#51/#52/#54/#55/#56 的功能与测试，完整保留 P1.1 跨设备部署能力；未引入 P1.3 异步 RTSP 实验或 B2.0 研究内容。
- 未修改 `main` 或其他组员分支；未自动重新构建/重启正在运行的 Docker 服务，未替换树莓派已验证部署包，未修改旧 launcher、旧 systemd 服务、模型或虚拟环境。
- 历史基线说明：第 1–12 节（含 2026-12-29 的 120 秒 + 30 秒真实摄像头录像、3 段 MP4/150 秒/29.79 MB、PID 6707 等）基于 `b23fc2d`，事实与日期原样保留；当时“仅录制结束后登记、无连续自动录像、无当天回放、依赖检查缺口”等属于历史状态。

### 13.2 当前能力归属（团队主干成果与本 P1.1 贡献区分）

| 能力 | 归属/位置 | 当前状态 |
|---|---|---|
| 连续自动录像 | 团队主干 #56（`scripts/media_pipeline.py --duration 0 --auto-restart --restart-delay 3`） | 已由组员实现，不重新开发；`deploy/demo.ps1` 默认自动录像可 `-SkipRecord` 关闭；P1.1 `start.ps1` 不默认启动录像 |
| 分段增量登记 | 团队主干 #56（`--register --register-interval`、`scripts/requirements.txt`） | 已由组员实现；依赖统一为 `scripts/requirements.txt`（`httpx>=0.27`） |
| 当天录像回放、刷新、跨午夜/相邻边界修复 | 团队主干 #50/#54/#55（`frontend/src/prototype/console.js`） | 已由组员实现；团队验证见 `docs/test_report_2026-12-29.md` |
| 录像依赖检查 | 团队主干 #56（`scripts/requirements.txt`、`media_pipeline.py` httpx 提示、`deploy/demo.ps1` 预检）+ P1.1 `install.ps1 -WithRecording` / `diagnose.ps1 -WithRecording` | 统一复用已有依赖、不重复安装、不新建重复录像服务 |
| P1.1 跨设备部署 | `deploy/portable/`、`scripts/portable/`、`scripts/portable_cli.py` | 保留：路径/配置定位、Windows 启停/诊断、树莓派 launcher/LCD 可选/systemd 模板、模型 SHA256、脱敏文档/证据 |

### 13.3 本轮可移植性与诊断兼容调整

- `deploy/portable/windows/_common.ps1` 新增 `Resolve-PurrWatchRecordingPython`：统一 `install.ps1`、`diagnose.ps1` 与 `scripts/media_pipeline.py`/`deploy/demo.ps1` 默认 `python` 的录像解释器选择（`-RecordingPython` > `PURRWATCH_RECORDING_PYTHON` > PATH `python` > `PURRWATCH_PYTHON` > 仓库解析器）。
- `deploy/portable/windows/install.ps1`：`-WithRecording` 缺少 `httpx` 时改为按 `scripts/requirements.txt` 安装到同一录像 Python；其余复用/不重复安装逻辑保留；未新增录像服务。
- `deploy/portable/windows/diagnose.ps1`：把解析到的实际录像 Python 通过 `--recording-python` 传入诊断。
- `scripts/portable_cli.py` / `scripts/portable/diagnostics.py`：`diagnose` 新增 `--recording-python`；`check_recording_httpx` 在目标解释器与当前解释器不同时通过子进程检查目标解释器的 `httpx`；基础模式缺录像依赖仍仅警告，`-WithRecording`/`--require-recording` 时失败。
- 端口兼容保持：团队 Compose 默认 Backend `8000`，P1.1 便携部署默认 `8001`；`deploy/demo.ps1` 的 `C:\ffmpeg\bin\ffprobe.exe` 仅作为可选兜底路径记录，未擅自修改组员新增代码。
- `scripts/tests/test_portable_deploy.py` 同步更新共享解释器、`requirements.txt`、`--recording-python` 相关断言；未删除任何既有测试或组员测试。

### 13.4 本轮本地全量检查实际结果（合并 team/main@c895cd9 后）

| 检查 | 实际结果 |
|---|---|
| `pre-commit run --all-files` | **失败（组员历史遗留，未关闭/未删除检查）**：仅 `end-of-file-fixer` 对主干 #49 的 10 个 JSON（`docs/experiments/ai-video-check-2026-12-28/out/*.json`）缺少文件末尾换行报错并改写；已恢复这 10 个组员文件，未提交无关改动；其余 hooks（trailing-whitespace、check-yaml、check-json、merge-conflict、large-files、no-commit-to-branch、ruff、ruff-format、frontend eslint、frontend prettier）均通过 |
| `pre-commit run --files <本次改动文件>` | 通过（本分支实际改动文件全部通过） |
| `ruff check .` | All checks passed! |
| `ruff format --check .` | 156 files already formatted |
| Backend pytest（临时 DB/storage） | **111 passed, 1 warning**（Starlette deprecation warning） |
| 真实 MQTT 测试 `backend/tests/test_p1_mqtt.py -v` | **1 passed, 1 warning** |
| AI pytest（`ai-service/tests`） | **417 passed** |
| Frontend lint / format:check / test / build | lint 通过；format:check 通过；**18 passed**；build 通过（仅 Vite chunk > 500 kB 提示） |
| Scripts tests（`scripts/tests`） | **61 passed** |
| Simulator tests（`simulator/tests`） | **46 passed, 13 skipped** |
| PowerShell 脚本解析检查 | 全仓库 9 个 `.ps1` 文件全部解析通过 |
| 提交信息检查 | 分支全部提交符合 Conventional Commits（合并提交使用 `chore(deploy): ...`） |
| 敏感内容扫描 | 变更范围未包含模型权重、视频、数据库、密码、Token、私有配置、虚拟环境、node_modules 或本地临时部署包 |

> 说明：`pre-commit run --all-files` 的失败来自主干历史遗留 JSON 文件末尾换行问题（#49 产物），本报告与 PR 中如实列出；本轮未修改/提交这些组员研究产物，也没有关闭或放宽任何检查。

### 13.5 团队验证与 P1.1 实机验证区分及待复验事项

- **团队主干验证（不等同于 P1.1 新环境实机验收）**：`docs/test_report_2026-12-29.md` 记录后端 111 passed、前端 18 passed、lint/format/build 通过，以及 Playwright 真实 MP4 当天回放/刷新/跨午夜/相邻边界验证、`media_pipeline.py` 测试视频增量登记与 `--auto-restart` 验证。
- **P1.1 新环境已记录实机结果（用户提供，日期保留）**：Windows 录像依赖安装/诊断通过；真实 OV5647 RTSP 流 150 秒录制 3 段 MP4（29.79 MB），手动补登记与脚本自动登记成功，3 条记录 `ready/available`；网络断联后 launcher PID 6707 保持，摄像头/FFmpeg/AI/心跳自动恢复（publisher 重启计数 96）。以上录像实测基于合并前 `b23fc2d`。
- **尚待实机复验（不能标记为全部通过）**：
  1. 组员电脑真实跨设备部署；
  2. 无 LCD 模式实机测试；
  3. 开机自动启动实机测试；
  4. 旧版本回滚验证；
  5. ROI 同步实机确认；
  6. 持续运行稳定性；
  7. 合并后的团队主干连续自动录像、增量登记、当天回放与刷新在 P1.1 Windows + 树莓派新环境的实机复验。
- 已知问题：长时间网络断联时 publisher 重启次数较多（实机记录重启计数 96，后续考虑重试退避优化）；`deploy/demo.ps1` 保留 `C:\ffmpeg\bin\ffprobe.exe` 可选兜底路径仅记录未改；不声称已解决全部检测框延迟问题；不包含 P1.3 低延迟实验功能；不修改既有 Backend/Frontend 核心业务逻辑，不改变 MQTT、ROI、行为 A 及称重融合契约。
