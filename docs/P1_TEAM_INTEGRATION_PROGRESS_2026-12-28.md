# PurrWatch P1 阶段进展与联调记录（2026-12-28）

分支：`integration/p1-mqtt-dual-runtime`  
合并基线：`team/main@707262e`（2026-12-27）  
P1 代码提交：`7b86d7c`（`P1 unify desktop and Pi MQTT vision integration without identity or weighing`）  
文档提交：本次 `docs: record P1 Raspberry Pi integration progress and known issues`  
状态：**阶段性成果，供组长及 Backend / Frontend / IoT 审查；不是完整端到端验收，当前不具备正式生产部署条件。**

## 1. 阶段目标与范围

P1 目标是把桌面端和树莓派端的视觉检测、跟踪、区域规则与 MQTT 上报统一到同一套契约，打通“摄像头 → 推理/跟踪 → MQTT → 后台 API/入库 → 前端展示”的核心链路，并用树莓派实机验证 NCNN 运行时可以工作。

本阶段明确的边界：

- **第一版只识别“猫”这一类别，不做个体身份识别**。所有业务消息 `cat_id=null`、`identity=uncertain`；`track_id` 只是单个会话内的临时跟踪 ID，不是永久 Cat ID，不跨会话识别猫。
- **不依赖称重传感器**。进食/饮水规则移除称重依赖，只表示“猫在食盆/水盆 ROI 内停留”，属于视觉疑似判断，不能证明吞咽或摄入量；AI 不发送称重 `focus` 指令，后台不从重量生成进食/饮水或水盆倾倒事件；物品倾倒不在当前可识别范围。
- **保留历史兼容字段**：旧 API/DB 的可空字段（`cat_id`、`identity`、`weight_change_g` 等）保留，历史数据不清除，但不作为 P1 业务判断依据。
- **保留已有身份研究代码**：MeowID、轻量 Student / ORT Re-ID 等历史代码继续保留在仓库中，但 P1 主流程和树莓派入口不加载身份模型（Pi ORT 仅预留）。
- 不修改模型，不扩大 P1 实施范围；视频流仍由原项目媒体链路独立提供，MQTT 不发送图像或视频。

## 2. 已完成代码功能

P1 代码集中在提交 `7b86d7c`（27 个文件，+1009 / -697）；它建立在前序 AI 服务提交 `a091376`、`7fd5952`、`613d80b` 与隔离合并提交 `f79e08a` 之上。`feat/ai-vision` 之前尚未合入 `main`，因此本 PR 相对 `team/main@707262e` 共包含 5 个代码提交，合并基础为 `707262e`。

### 2.1 桌面 PyTorch 与树莓派 NCNN 双运行时

- **桌面运行时**（`ai-service/app/main.py`）：使用用户本地单类别 YOLO26n PyTorch 权重（`runs/cat_detection/yolo26n_coco/weights/best.pt`）+ Ultralytics ByteTrack，GPU/CPU 均可；权重不随仓库提交。
- **Pi 运行时**（`ai-service/app/pi_main.py`）：Picamera2 采集（OV5647 CSI，640×480）→ 复用已有 C.7 `pi_runtime` 的 NCNN YOLO26n FP16 静态 640 检测器 → Standalone ByteTrack → 共享 `EdgeAdapter`；入口不导入 Torch、ORT 或身份模型。
- 两个入口共用 `ai-service/app/pipeline.py` 的帧处理流程和 `EdgeAdapter`，输出同一套 MQTT / JSONL 消息结构；`p1` 单元测试验证了桌面与 Pi 注入同一帧/检测序列时消息（除会话后缀外）一致。
- Pi LCD（`FramebufferDisplay`，`/dev/fb1`，480×320 RGB565）显示已推理的帧、ROI、检测框和临时 `Cat #{track_id}`；它不是独立的 30 FPS 预览流。

### 2.2 统一 MQTT 适配层（`ai-service/app/edge_adapter.py`）

- 帧边界校验：清理非有限值、非法置信度、退化框；同一 `track_id` 保留高置信度框；bbox 归一化为 `[x, y, w, h]`，所有值在 0–1；空帧也发布 `detections: []`。
- 所有 `zone` / `event` 强制 `cat_id=null`、`identity=uncertain`，`event_id` 增加会话后缀，`zone` 携带 `session_id`。
- 同一区域多猫重叠访问时，等全部离开后合并为一条疑似事件，附带 `meta.shared=true`、`meta.track_ids`；活动记录仍逐 track。
- 区域状态机支持同一区域多个禁区矩形；`roi_changed` 时结束旧区域活动记录，但**不生成假进食/假入侵事件**；未收到后台 ROI 的在线模式只做 tracking 与无区域依赖的运动规则。
- 进食/饮水事件 `weight_change_g` 固定 `null`；后台 `ingest_ai_event` 同样强制 `cat_id=None`、`identity="uncertain"`、`weight_change_g=None`，不再做视觉/称重融合。

### 2.3 MQTT 主题与 QoS / retain

统一使用 4 个 MQTT 主题（详见 `docs/contracts/mqtt_topics.md`）：

| 方向 | 主题 | QoS | retain | 说明 |
|---|---|---|---|---|
| AI → Broker | `pet/ai/{camera_id}/tracking` | 0 | 否 | 归一化 xywh、Unix epoch 毫秒、`frame_width/frame_height`；空帧也发 `[]` |
| AI → Broker | `pet/ai/{camera_id}/zone` | 1 | 否 | `enter` / `leave`，`food` / `water` / `forbidden`，携带 `session_id` |
| AI → Broker | `pet/ai/{camera_id}/event` | 1 | 否 | 疑似进食/饮水、异常事件；`cat_id=null`、`identity=uncertain`、`weight_change_g=null` |
| Backend → AI | `pet/ai/{camera_id}/config/roi` | 1 | 是 | 后台 `PUT /api/settings/roi` 保存并发布；后台重连时重发数据库快照，AI 重连重新订阅并忽略旧版本 |

断线行为：tracking 不排队（离线即丢弃）；zone/event 使用上限 1000 条的有限内存队列、满时丢最旧消息，恢复连接后补发；退出时最多等待 2 秒确认。**不承诺**断电、队列溢出或长期离线时的可靠送达。

### 2.4 ROI 后台管理与校验

- 后台 `PUT /api/settings/roi`（`backend/app/routers/settings.py`）：只接受 `food` / `water` / `forbidden`；`food` / `water` 为单个归一化矩形 `[x, y, w, h]`，`forbidden` 为多个归一化矩形数组；校验类型、有限值、范围、宽高为正；同一摄像头 `updated_ts_ms` 严格递增；保存后通过 MQTT 发布 retained ROI。
- AI `RoiMailbox`（`ai-service/app/roi_sync.py`）：校验 `camera_id`、递增 `updated_ts_ms`、合法坐标与区域名；拒绝非法/过期/其他摄像头消息；只保留最新一条，由帧循环主线程取用，MQTT 回调不直接改规则状态。
- `backend/app/mqtt_client.py` 订阅 `pet/#`，AI 主题按 topic 中的 `camera_id` 校验并覆盖 payload 的 `camera_id`，防止跨摄像头串消息。

### 2.5 后台与前端配套调整

- 后台 `ingest_ai_tracking`：归一化并校验 bbox，强制 `cat_id=None`、`identity="uncertain"`；更新内存中的最新 tracking 快照并通过 WebSocket 推送（`stale` 由后台按超时判断）。
- 后台 `ingest_ai_zone`：按 track 记录活动；AI 重启复用临时 track ID 时结束旧记录；不依据重量生成事件。
- 后台 `ingest_ai_event`：事件入库、异常事件生成告警并广播；`cat_id`、`identity`、`weight_change_g` 强制清空/固定；`clip_path` 由后台按事件类型生成路径占位（实际片段生成/补齐不在本阶段验证范围内）。
- 前端 `frontend/src/prototype/console.js`：移除了称重相关指标、阈值、图表与“环境与盆重”展示，导航改为“环境监测”；历史记录与事件不再显示重量；保留现有页面结构与兼容字段的读取。
- 模拟器 `simulator/ai_event_sim.py`：`feed` / `drink` 场景改为视觉 zone + 事件（不再发送称重下降）；`forbidden` 场景增加视觉事件；对应 e2e 用例改为断言 `weight_change_g is None`。

## 3. 架构与通信流程

```
桌面：YOLO26n PyTorch + Ultralytics ByteTrack ─┐
                                                ├─ EdgeAdapter（无身份、无称重，共享规则/契约）
Pi：Picamera2 → NCNN YOLO26n FP16 640           │        │
    → Standalone ByteTrack → Framebuffer LCD ───┘        │
                                                         ├─ MQTT tracking / zone / event → Broker
                                                         └─ 订阅 config/roi ← Broker ← Backend
Backend：MQTT ingest → tracking 内存快照 + WebSocket / ActivityRecord / Event + Alert
Frontend：REST + WebSocket 展示 tracking 叠加、事件、活动、ROI 编辑
媒体：MediaMTX RTSP(8554) / HLS(8888) 独立链路；MQTT 不承载图像或视频
```

## 4. 树莓派实机验证（2026-12-28，功能连通性验证）

### 4.1 实机环境

- 硬件：树莓派 4（2 GB 内存）、OV5647 CSI 摄像头、480×320 SPI LCD。
- 系统/运行时：ARM64 OS、Python 3.13.5、OpenCV 4.10.0；复用 C.7 `pi_runtime` 与现有 `yolo26n_cat_ncnn_fp16_640` NCNN FP16 模型目录。
- 入口：`python -m app.pi_main --config ... --runtime-src ... --model-dir ... --max-frames 100 ...`。

### 4.2 实机已验证项

- OV5647 摄像头采集、NCNN YOLO26n FP16 640 推理、Standalone ByteTrack 跟踪正常；LCD 能绘制检测框与临时 `Cat #track_id`。
- MQTT 能发布 tracking / zone / event；后台 `/api/cameras/{camera_id}/tracking` 能收到实时检测结果且 `stale=false`。
- MediaMTX RTSP/HLS 推流可播放，前端可播放视频；RTSP 推流与 AI 推理可同时运行。
- 前端能接收后台推送的 tracking 并绘制检测框。
- **未通过对齐验收**：前端检测框与 4:3 摄像头画面存在偏移/裁剪不一致，HLS 画面与 MQTT 检测时间未同步，详见 Known Issues。

### 4.3 实机测试数据

| 场景 | 处理帧数 | 检测数 | zone 消息 | 疑似事件 | 耗时 | 平均处理速度 |
|---|---:|---:|---:|---|---:|---:|
| Pi 离线 dry-run（`--dry-run`） | 100 | 184 | 14 | 3 条疑似进食 | 49.14 s | 约 2.03 FPS |
| RTSP 推流 + AI 同时运行 | 100 | 244 | 2 | 1 条疑似饮水 | 54.56 s | 约 1.83 FPS |

说明：以上两组均为**功能性连通测试**，不是模型准确率评测，也不代表帧率/时延满足生产要求；使用的是示例 ROI，事件结果可能是 ROI 位置与实际画面不匹配导致的误触发，**不能作为真实进食/饮水行为的有效证据**。

## 5. 桌面端与本地联调验证

### 5.1 桌面验证（2026-12-27，详见 `docs/P1_DESKTOP_VALIDATION_2026-12-27.md`）

- 环境：Python 3.12.16、PyTorch 2.14.1+cu126（CUDA 可用，RTX 4060 Laptop GPU）、Ultralytics 8.4.253、OpenCV 5.1.0；本地单类别权重 `best.pt` 5,451,909 bytes，`task=detect`、`names={0: 'cat'}`。
- 真实视频 `test_videos/test_mini.mp4` 离线 dry-run 100 帧：**183 个检测、14 条 zone、2 条业务事件**（1 条 `suspected_eating`、1 条 `zone_intrusion`），耗时 9.0 s。
- JSONL 共 116 行：100 条 tracking（其中 13 条空帧也发布）、14 条 zone、2 条 event；核验所有时间戳为正整数 Unix 毫秒、bbox 为归一化 xywh 且在 0–1、检测 `cat_id=null` / `identity=uncertain`、事件 `weight_change_g=null`。
- 事件仅证明链路可运行，使用的仍是模板示例 ROI，不代表行为判断准确率。

### 5.2 本机自动化测试（2026-12-28 在独立工作区 `purrwatch_p1_review` 复跑）

| 检查 | 命令/范围 | 结果 |
|---|---|---|
| P1 适配层 + 正式权重保护 | `pytest -q tests/test_p1_adapter.py tests/test_occlusion_b1_3.py::test_verify_official_model_guards_conf_config_and_weight`（ai-service，conda `purrwatch` 环境） | **7 passed**（0.98 s） |
| AI 全量回归 | `pytest -q`（ai-service，conda `purrwatch` 环境） | **413 passed**（22.79 s） |
| 后端全量 | `pytest -q`（backend，`purrwatch/.venv` 3.12.8） | **105 passed, 1 skipped**（14.50 s）；跳过的是可选真实 Broker 测试 `tests/test_p1_mqtt.py`（本地未安装 `amqtt`） |
| 模拟器全量 | `pytest -q`（simulator，`purrwatch/.venv`） | **58 passed, 1 skipped**（48.77 s） |
| 前端单测 | `npm test`（frontend） | **17 passed** |
| 前端 Lint / 格式 / 构建 | `npm run lint`、`npm run format:check`、`npm run build` | 均通过；`vite build` 成功（6.49 s，仅有 chunk > 500 kB 警告） |
| Ruff（CI 同款，本分支） | `ruff check .`、`ruff format --check .` | **未通过**：`ruff check` 10 errors；`ruff format --check` 15 files would be reformatted（详见第 8 节） |

模拟器全量测试运行期间，本机 Docker Desktop 上由本分支 `deploy/` 配置启动的本地测试栈处于运行状态：`purrwatch-mosquitto`（1883）、`purrwatch-backend`（8000，使用 `data/p1_local_test.db`、`storage/p1_local_test`）、`purrwatch-frontend`（8080）、`purrwatch-mediamtx`（8554/8888）。因此其中 **12 条 MQTT e2e 用例实际执行并通过**，覆盖：传感器遥测入库、设备离线告警、指令 ACK、失败指令告警、**仅视觉的疑似进食事件（`weight_change_g is None`、带 `clip_path`）**、禁区入侵事件与告警、多猫同框 `identity=uncertain` 活动记录、异常事件告警、未认证请求拒绝、重复遥测幂等、烟雾告警、tracking 快照与超时 `stale=true`。唯一跳过的是 `test_reconnect.py`（依赖 `D:\Mosquitto\mosquitto.exe`，本机无该路径）。

上述本地栈是 Windows 本机 Docker 测试环境，不是组内真实 Broker/后端网络，也不包含真实 BearPi 三节点和真实摄像头；`GET /health` 返回 200、前端 `/login` 返回 200，仅证明本地测试栈可用。

## 6. 可供审查的代码与文档范围

- 分支：`integration/p1-mqtt-dual-runtime`；目标基线：`team/main@707262e`；合并基础：`707262e`（`git merge-tree` 检查与最新 `team/main` 无冲突）。
- 相对 `team/main` 的代码提交：
  - `a091376`、`7fd5952`、`613d80b`：AI 服务基础能力（YOLO 猫检测跟踪、ROI 规则与 MQTT 事件流水线、ByteTrack、多视频属性传播与 B1.9 验收脚本）；
  - `f79e08a`：将 `feat/ai-vision` 隔离合并到 `707262e`，唯一冲突 `ai-service/README.md` 已解决；
  - `7b86d7c`：P1 统一适配层、桌面/Pi 入口、MQTT/ROI 契约、后台 ingest 与前端去称重调整（**本次审查重点**）。
- 累计变更（`707262e..7b86d7c`）：89 个文件，+23369 / -603；其中 `7b86d7c`：27 个文件，+1009 / -697。
- 文档：
  - `docs/P1_INTEGRATION.md`（已在 `7b86d7c` 中）；
  - `docs/P1_DESKTOP_VALIDATION_2026-12-27.md`（桌面验证记录）；
  - 本文件 `docs/P1_TEAM_INTEGRATION_PROGRESS_2026-12-28.md`。
- 未提交/不应提交的内容：模型权重（`*.pt`、NCNN 模型目录）、测试视频与标注视频、`ai-service/outputs/`（本机 dry-run 输出）、`data/`（本地 SQLite）、`storage/`、`node_modules/`、`frontend/dist/`、`.venv`、本地配置 `p1_local.yaml`、任何账号密码/Token。`ai-service/configs/p1_cam_bowls.yaml` 仅含 `username: null`、`password: null` 占位。

审查建议重点：

1. Backend：`backend/app/services/ingest.py`（强制清空 `cat_id`/`identity`/`weight_change_g`、活动记录分组、事件入库）、`backend/app/mqtt_client.py`（主题分发、QoS/retain）、`backend/app/routers/settings.py`（ROI 校验与发布）。
2. Frontend：`frontend/src/prototype/console.js` 去称重后的页面/历史/事件显示，以及 tracking 叠加层的坐标映射。
3. IoT：不再依赖称重节点、无 `focus` 指令；Broker 账号/网络/保留消息策略与三节点环境传感器接口。
4. AI/Pi：`edge_adapter.py`、`pi_main.py`、`publisher.py`、`roi_sync.py` 与 `p1_cam_bowls.yaml` 模板；确认不加载身份模型、不修改历史研究代码。

## 7. 未完成事项

- 8 项 Known Issues 均未全部解决（见第 9 节），尚未完成组长/Backend/Frontend/IoT 共同签字的端到端验收。
- 树莓派实机只完成 100 帧级功能验证；未做长时间连续运行、断网/重连、队列溢出、重启恢复、多个摄像头并发等稳定性验证。
- 后台 `tests/test_p1_mqtt.py` 的真实 Broker 自动化用例在本地因缺少 `amqtt` 被跳过；虽然通过本地 Mosquitto + Docker 后台的模拟器 e2e 间接覆盖了主要链路，但这条测试本身尚未在本机跑通。
- 真实组内 Broker/后端/前端网络环境、真实三节点与真实摄像头同场景联合验收未执行；无最终验收签字记录。
- 前端 tracking 叠加与 4:3 视频画面的精确对齐未完成；MediaMTX 视频与 MQTT 事件时间同步未完成。
- CI 的 Ruff lint/format 检查在本分支当前未通过，见第 8 节。
- 未生成真实事件视频片段（`clip_path` 目前是后台生成的路径占位，实际片段补录/回填未验证）。

## 8. 验证缺口与 CI 风险（如实记录）

1. **CI `pr-title` 与当前标题不一致**：团队 CI 的 `pr-title` 使用 Conventional Commits 校验；本阶段按交付要求使用标题 `[Draft][P1] Dual-runtime AI MQTT integration and Raspberry Pi validation`，不满足 `<type>(<scope>): <summary>` 格式，CI 的 `pr-title` 检查可能失败。转为正式 PR 前需按团队规范调整标题（例如 `feat(p1): ...`）。
2. **CI `backend` job 的 Ruff 检查未通过**（在 `purrwatch_p1_review` 实测）：
   - `ruff check .`：10 errors，来自本分支相对 `main` 的提交（`main@707262e` 上 `ruff check` 与 `ruff format --check` 均通过）：
     - `ai-service/app/pi_main.py`：I001（import 排序）
     - `ai-service/tests/test_p1_adapter.py`：I001 ×2
     - `backend/app/mqtt_client.py`：E402（模块级 import 不在文件顶部）
     - `backend/app/routers/settings.py`：I001
     - `backend/tests/test_p1_mqtt.py`：I001、E701 ×3（单行多条语句）
     - `simulator/ai_event_sim.py`：F841（`steps` 变量未使用）
   - `ruff format --check .`：15 个文件需要重新格式化：`ai-service/app/{edge_adapter,pi_main,pipeline,publisher,roi_sync,zones}.py`、`ai-service/tests/test_p1_adapter.py`、`backend/app/{mqtt_client.py,routers/settings.py,services/ingest.py}`、`backend/tests/{test_event_fusion,test_p1_mqtt,test_pr3_features,test_scenario_fixes}.py`、`simulator/ai_event_sim.py`。
   - 本次交付仅新增文档，未修改上述代码，以免扩大 P1 实施范围；建议在转为 Ready 前单独提交一个 `style(p1):`/`chore(p1):` 修正提交并复跑 CI。
3. 本机没有安装 `amqtt`，`backend/tests/test_p1_mqtt.py` 被跳过；真实 Broker 自动化覆盖需在安装依赖后补跑。
4. 本机无法复现真实 BearPi 三节点与树莓派硬件；Pi 数据来自 2026-12-28 实机运行记录，属于功能连通性验证，不是准确率评测。

## 9. Known Issues（未解决，原文保留）

1. 4:3 摄像头 vs 16:9 前端裁剪/坐标映射不匹配；
2. HLS 与实时 MQTT 检测时间戳未同步；
3. 前端检测框偏移/部分漏检原因待验证；
4. 后台初始化示例 ROI 可能误触发疑似进食；
5. 摄像头自动心跳未正式集成（独立脚本临时联调）；
6. RTSP 推流与 AI 临时视频回传方案待统一采集架构；
7. 后台疑似行为事件入库/ROI 动态下发/断线恢复/长期稳定性未全部验收；
8. 当前不具备正式生产部署条件。

对上述问题的影响说明：

- 第 1–3 项直接影响前端可视化验收：Pi 摄像头为 640×480（4:3），前端播放区域为 16:9 裁剪，叠加层若直接按归一化坐标映射会产生框偏移；HLS 播放存在缓冲延迟，而 MQTT tracking 是实时消息，两者时间基准未对齐，可能导致框与画面中猫的位置不同步。前端已能接收并绘制检测框，但尚未达到对齐验收。
- 第 4 项影响事件语义：后台预置的示例 ROI 与真实设备画面中的食盆/水盆位置不一定吻合，可能把普通停留误判为疑似进食/饮水；在完成现场 ROI 标定之前，事件仅用于证明链路连通。
- 第 5–6 项影响运维与媒体架构：摄像头心跳目前依赖独立脚本临时联调，尚未并入正式运行时；RTSP 推流、MediaMTX 与 AI 临时视频回传/片段生成尚未统一为同一套采集架构。
- 第 7–8 项说明当前只是阶段性成果：行为事件入库、ROI 动态下发后的生效/回退、MQTT/后台断线重连、Pi 长时间运行稳定性、多摄像头并发等尚未完整验收，**不具备正式生产部署条件**。

## 10. 主要风险

- **Pi 处理速度有限**：实机约 2.03 FPS（离线）和 1.83 FPS（RTSP 并发），远低于实时 30 FPS；对快速进入/离开区域的行为可能漏检或延迟，只能作为低频视觉感知验证。LCD 显示的是推理帧，不是流畅预览。
- **身份缺失**：`track_id` 为临时跟踪 ID，不同会话/遮挡后可能变化，不能做个体归因；多猫同框时事件为共享整体事件，活动记录虽逐 track 但仍为 `identity=uncertain`。
- **ROI 与事件准确性**：当前使用示例 ROI，未做现场标定；视觉进食/饮水只是“区域内停留”疑似判断，无称重佐证，误报/漏报均可能较高。
- **可靠送达边界**：tracking 断线丢弃，zone/event 仅内存队列上限 1000 条；断电、长期离线、队列溢出、Broker 保留消息被清理等场景不保证送达或恢复。
- **tracking 状态在内存**：后台最新 tracking 快照不持久化，重启后需等待 AI 重新上报；`stale` 逻辑依赖后台超时判断，跨机时钟偏差未做统一校时验证。
- **事件片段与前端对齐**：`clip_path` 为后台路径占位，未验证片段真实存在；前端叠加与播放视频未对齐，不能据此做可视化验收。
- **CI 尚未全绿**：当前分支 Ruff lint/format 未通过（见第 8 节），PR 标题与 Conventional Commits 校验存在冲突；合并前需处理。
- **数据与隐私边界**：MQTT 不传图像，但视频链路（RTSP/HLS）和事件片段仍是独立媒体通道；本地测试配置/数据库/录像不得提交到仓库。

## 11. 后续修复计划

1. **先让 CI 变绿（小范围、不改行为）**：修复 Ruff import 排序、E402、E701、F841 与 15 个文件的格式问题，复跑 `ruff check .`、`ruff format --check .`、后端 pytest、前端 lint/format/build；确认无行为变化后单独提交。
2. **统一采集与媒体架构（第 5、6 项）**：明确 Pi 端 RTSP 推流（MediaMTX）与 AI 推理共用同一摄像头采集源，避免抢占摄像头；将摄像头心跳纳入正式运行时/守护进程；定义事件视频片段生成与回传方案，替代临时联调脚本/路径占位。
3. **前端视频与检测对齐（第 1、2、3 项）**：
   - 统一坐标约定：摄像头输出、MediaMTX 转码/裁剪、前端容器比例保持一致；如必须裁剪，明确裁剪框并在前端做反向坐标映射；
   - 以摄像头采集时间戳或服务端统一时钟对齐 HLS 播放位置与 MQTT tracking 帧，记录并验证偏移量；
   - 对漏检/错位建立可复现用例（固定视频/固定 ROI/已知猫位置），逐项定位是模型漏检、跟踪丢失还是渲染坐标问题。
4. **ROI 现场标定与误触发控制（第 4 项）**：前端 ROI 编辑保存后即时下发并显示当前生效版本；默认示例 ROI 明确标注“仅演示”，未标定时不启用进食/饮水事件或降低事件级别；AI 记录最后生效 ROI 版本与更新时刻，支持回退与重启恢复。
5. **稳定性与验收（第 7、8 项）**：在组内真实 Broker/后端/前端与真实三节点环境做端到端验收；补充断网重连、Broker 重启、AI 重启、ROI 在离线期间变更后的恢复场景；Pi 连续运行至少达到约定时长并记录 FPS、内存、温度、丢帧/队列溢出；补跑 `tests/test_p1_mqtt.py`（安装 `amqtt` 或指向本地 Mosquitto）。

## 12. 建议分工与验收标准

### 建议分工

| 角色 | 职责 |
|---|---|
| 组长 | 确认 P1 范围、接口契约、验收场景与数据；组织联合验收并最终签字；决定 CI/标题规范问题的处理方式 |
| AI / Pi 负责人（我方） | 维护 `edge_adapter.py`、`pi_main.py`、桌面/Pi 运行时与 LCD 输出；修复采集/推流架构与对齐问题；提供实机日志、dry-run/在线 JSONL 与可复现命令 |
| Backend 负责人 | 审查并确认 `ingest_ai_tracking` / `ingest_ai_zone` / `ingest_ai_event`、ROI 保存/下发/重发、WebSocket tracking、事件/活动入库与 `clip_path` 处理；验证重连与长期稳定性 |
| Frontend 负责人 | 审查前端去称重调整、ROI 编辑、tracking 叠加、HLS 播放与时间同步；提供前端对齐截图与录制证据 |
| IoT 负责人 | 提供组内 Broker 网络/账号/保留消息配置，确认环境传感器三节点链路；确认不再提供称重传感器且不发送 `focus` 指令 |

### 建议验收标准（需组长确认具体数值）

1. **接口契约**：AI 仅发布 tracking / zone / event 三个主题，QoS/retain 与 `docs/contracts/mqtt_topics.md` 一致；后台入库事件的 `cat_id` 为 `null`、`identity` 为 `uncertain`、`weight_change_g` 为 `null`；不再发送称重 `focus` 指令。
2. **ROI 链路**：后台 `PUT /api/settings/roi` 保存后，AI 在线进程在约定时间内收到最新 ROI 并切换；非法/过期/其他摄像头 ROI 被拒绝；AI 重启后从 retained 消息恢复 ROI；ROI 更新不会凭空生成进食/入侵事件。
3. **tracking 链路**：同一摄像头、同一场景下，前端能持续收到 tracking 并在约定超时后正确显示 `stale`；断线期间不缓存 tracking，恢复后不补发过期帧。
4. **事件链路**：只做视觉疑似进食/饮水（不使用称重）；多猫重叠合并为一条共享事件并保留 `meta.track_ids`；事件入库、告警、前端展示与时长一致；`clip_path` 若展示需验证对应片段真实可播放（或明确隐藏/占位规则）。
5. **Pi 实机**：在约定分辨率与 ROI 标定下连续运行约定时长不崩溃；记录实际 FPS/延迟/内存；LCD 检测框与 LCD 画面内猫的位置一致；RTSP 推流与 AI 推理可并发且不抢占摄像头。
6. **前端可视化**：同一场景中，前端检测框与视频画面中猫位置的偏差在约定阈值内；HLS 与 tracking 时间偏差在约定阈值内；4:3 摄像头画面不被错误裁剪或已完成坐标映射。
7. **验收记录**：由组长、AI/Pi、Backend、Frontend、IoT 共同使用同一组场景视频/摄像头、同一数据库快照或明确测试库完成联合验收，记录命令、日志/截图、版本提交号并签字；在此之前 PR 保持 Draft，不自动合并，不宣称完成正式端到端验收。
