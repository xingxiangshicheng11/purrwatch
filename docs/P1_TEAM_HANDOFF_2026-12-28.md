# PurrWatch P1 阶段交接：AI 双运行时与全链路联调

- 日期：2026-12-28（中国时间）
- 当前状态：**核心代码已实现、真实设备通信已验证；Draft PR 待联合 Review，尚不具备正式合并/上线条件。**
- P1 原始集成提交：`7b86d7c`，隔离合并基线 `f79e08a`（当时主分支 `707262e`）。当前团队远端及 PR 最新状态需由提交人以 GitHub 实际信息核验。
- 单一主题：在既有 PurrWatch AI 主线上统一桌面和树莓派视觉接口，保留既有团队系统；本文件不授权修改其他开发分支。
- 相关资料：[团队规范](../CONTRIBUTING.md)、[P1 运行说明](P1_INTEGRATION.md)、[MQTT 契约](contracts/mqtt_topics.md)。

## 1. 已确认的架构决策

1. 桌面 PyTorch/Ultralytics YOLO26n + ByteTrack 用于模型研究与 PC 运行；Pi 4 使用现有 NCNN FP16 640 YOLO26n + standalone ByteTrack。两者共享 `EdgeAdapter`、区域规则、MQTT 消息、JSONL 输出。ORT 是后续个体身份功能的可选运行时，**P1 不加载 ORT/Re-ID**，也不删除原研究模型。
2. 第一版识别猫这一类别，不识别具体哪只猫；`track_id` 只是会话内临时跟踪标识，不是永久猫 ID。身份字段统一 `cat_id=null`、`identity=uncertain`，后台的 `cat_name=null`。
3. 取消进食/饮水的称重依赖，不使用重量变化确认进食、饮水或水盆倾倒；已有可空字段、历史数据、旧接口保留兼容，不破坏数据库。不要求 IoT 提供称重。仅将 ROI 停留视为疑似行为，不证明摄入、吞咽或饮水量。
4. 后台是 ROI 唯一配置来源，按 camera_id 下发；在线 AI 未收到有效配置时不进行区域判定。示例默认 ROI 自动下发是当前缺陷，必须修复后才能验收真实行为。
5. 视频与元数据分别传输，MQTT 不传视频。单路摄像头同一时间只允许一个 AI 发布实例。环境传感器、智能设备已有 Topic 及固件不改变。

```mermaid
flowchart LR
    P[桌面 PyTorch] --> A[共享 EdgeAdapter]
    N[树莓派 NCNN + ByteTrack] --> A
    A --> M[MQTT Broker]
    M --> B[Backend / DB / WS]
    B -->|ROI| M
    M -->|ROI| A
    B --> F[Frontend 检测框和事件]
    C[CSI 摄像头] --> V[RTSP / MediaMTX / HLS]
    V --> F
    C --> N
    N --> L[LCD]
```

说明：上图是目标逻辑架构。现阶段同时运行测试采用 CSI → RTSP → MediaMTX → Pi RTSP 回读 → AI，另有 Windows 临时心跳脚本；统一摄像头采集、编码及心跳尚未正式实现。

## 2. 实际改动与需要组员 Review 的范围

P1 原始提交 `7b86d7c` 涉及 27 个文件（+1009/-697）；下面列的是原始功能改动，不含后续 CI 格式修复和交接文档。

| 负责模块 | 关键文件 | 改前 → 改后 | 希望负责人审查的事项 |
|---|---|---|---|
| AI（14 文件） | `ai-service/app/edge_adapter.py`、`pi_main.py`、`pipeline.py`、`publisher.py`、`roi_sync.py`、`zones.py`、配置/测试 | 运行时各自处理、依赖个体判断 → 共享适配器和消息契约；Pi 复用现有模型；身份关闭；更新 ROI | 模型路径、采集时钟、临时轨迹、丢帧、质量门槛、无称重事件规则 |
| Backend（8 文件） | `backend/app/mqtt_client.py`、`routers/settings.py`、`services/ingest.py`、5 个测试文件 | 原重量融合 → AI event 为疑似视觉事件来源，zone 仅管理活动；ROI 合法性与递增版本校验、QoS1 retained、重连重发 | 不重复生成事件；数据库归属、版本、默认 ROI、真实事件存储、异常状态 |
| Frontend（1 文件） | `frontend/src/prototype/console.js` | 食盆/水盆模拟重量展示、曲线、低重量阈值 → 移除重量依赖、保留温湿度/事件/ROI，展示疑似进食饮水 | 界面是否仍符合需求；检测框几何/时间同步待修；勿将疑似事件写成确认事实 |
| Simulator（2 文件） | `simulator/ai_event_sim.py`、`tests/test_e2e_mqtt.py` | 称重融合演示 → 视觉 zone/event 模拟 | 不把模拟数据当作设备实测；模拟与真机不可复用同一 camera_id 同时发布 |
| Docs（2 文件） | `docs/P1_INTEGRATION.md`、`docs/contracts/mqtt_topics.md` | 旧契约 → 统一接口、身份/称重边界及运行说明 | 团队确认接口及数据语义 |
| IoT / Firmware | 无 P1 固件文件修改 | N5/N6 环境/光照/PIR/烟感保持现有协议；AI 不再要求称重数据 | Broker、网络、认证、时钟同步、环境传感器独立验证 |

本次 CI 后续修复仅涉及 Ruff lint/format、依赖版本/测试环境、工作流触发与前端测试、少量文档末尾空白；不改变 P1 模型或行为规则。

## 3. 统一接口（P1 现行契约）

详细字段以 [MQTT 契约](contracts/mqtt_topics.md) 为准。JSON UTF-8，时间统一 Unix epoch 毫秒；`camera_id` 必须与 Topic 及后台注册设备一致且全局唯一。禁止将不同用户、不同设备的消息串接。

| Topic | 发布 → 订阅 | QoS / Retain | 用途 |
|---|---|---|---|
| `pet/ai/{camera}/tracking` | AI → Backend | 0 / false | 一帧所有猫的位置、临时 ID、置信度；无猫 `detections: []`；旧帧不补发 |
| `pet/ai/{camera}/zone` | AI → Backend | 1 / false | `food/water/forbidden` 的 enter/leave 活动，含 session_id、reason、shared |
| `pet/ai/{camera}/event` | AI → Backend | 1 / false | 带 event_id 的疑似行为/异常，后台按 event_id 去重 |
| `pet/ai/{camera}/config/roi` | Backend → AI | 1 / true | 最新 ROI 快照；按 updated_ts_ms 版本递增，重连重新订阅/下发 |

zone/event 断线时只有有限进程内队列（1000 条，满时丢旧）；不能承诺断电或长期中断时全部补发。QoS1 可能重复投递。后台 tracking 超过 3 秒陈旧时 API 返回 `stale=true` 和空检测数组。

### 3.1 示例（演示格式，不是真实事件或默认配置）

Tracking：AI 发布于 `pet/ai/cam_bowls/tracking`。

```json
{
  "camera_id": "cam_bowls",
  "ts_ms": 1798393497326,
  "frame_width": 640,
  "frame_height": 480,
  "detections": [
    {"track_id": 8, "bbox": [0.0894, 0.6281, 0.1658, 0.2666], "confidence": 0.8611, "cat_id": null, "identity": "uncertain"}
  ]
}
```

bbox 是原始画面归一化 xywh，不是 xyxy 或像素值；前端须按实际视频内容区域换算坐标，而不是直接按整个显示容器缩放。显示不确定身份时不可映射到猫档案。

Zone：`zone=food|water|forbidden`，`state=enter|leave`，还含 `track_id`、`cat_id=null`、`identity=uncertain`、`confidence`、`reason`、`shared`、`session_id`。`lost`（跟踪丢失）、`eos`（结束）、`roi_changed`（配置更新）不是确认猫主动离开的证据。

Event：`event_id`、`camera_id`、`ts_ms`、`event_type`、`category`、`start_ts_ms`、`end_ts_ms`、`confidence`、`cat_id=null`、`identity=uncertain`、`weight_change_g=null`、`meta`；共享访问数据通过 `meta.shared` 和 `meta.track_ids` 保留。

ROI：`GET /api/settings/roi?camera_id=cam_bowls` 查询；`PUT /api/settings/roi` 提交 `camera_id`、`zones`。food/water 使用单个矩形 `[x,y,w,h]`，forbidden 使用多矩形数组；坐标归一化，不能超出画面。无区域时传空对象或相应空数组；不得将示例坐标当成已确认区域。例如以下配置仅表示全部禁用：

```json
{"camera_id":"cam_bowls","zones":{"food":[],"water":[],"forbidden":[]}}
```

后台下发时增加 `ts_ms` 和 `updated_ts_ms`，AI 拒绝非法、错摄像头或旧版本数据。ROI 变更关闭旧活动，不应凭配置编辑生成疑似进食。

### 3.2 Backend / Frontend / 视频接口

| 接口 | 说明 |
|---|---|
| `GET /api/cameras/{camera_id}/tracking` | 查询最新框、frame_width/height、ts_ms、stale；需要登录 |
| `/ws/events` | 跟踪 `type=tracking` 与业务事件/设备状态推送；前端以 API 轮询兜底 |
| `GET /api/events?camera_id=...&event_type=...` | 查询已入库业务事件，不能将 AI 本地日志直接视作已入库 |
| `GET /api/settings/roi` / `PUT /api/settings/roi` | 后台配置权威来源，保存并下发 retained ROI |
| `POST /api/cameras/{camera_id}/heartbeat` | 已存在的摄像头状态接口；自动心跳尚未集成，暂时手动联调 |
| `rtsp://<media-host>:8554/{camera_id}` | H.264 推流，媒体服务器 MediaMTX |
| `http://<media-host>:8888/{camera_id}/index.m3u8` | HLS 前端播放 |

本地联调默认 Backend 8000、Frontend 8080、MQTT 1883、RTSP 8554、HLS 8888；实际组内域名/IP、认证、ACL、TLS、端口及部署由组员共同确认。请不要把本地账户、IP、密码、Token、视频和权重提交至 Git。

## 4. 已完成的验证及结果

实机环境：Pi 4 (2 GB RAM)，Raspberry Pi OS 64-bit / Debian 13，Python 3.13.5，OpenCV 4.10.0，OV5647 CSI 640×480，480×320 RGB565 LCD。先 `cat /proc/fb` 确认 LCD 所在设备，不固定假设 fb0 或 fb1。模型为已验证的静态 640 NCNN 导出，不能只修改配置到 384。

| 测试 | 证据和结果 | 验收边界 |
|---|---|---|
| 桌面真实视频 dry-run | 用户 Windows 100 帧 / 183 检测 / 14 zone / 2 event / 9.0 s（约 11.11 FPS），AI 全量 413 passed（原记录） | 使用模板 ROI，非行为准确率；未测 GPU 全场景 |
| Pi 直接 CSI dry-run | 100 帧 / 184 检测 / 14 zone / 3 suspected_eating / 49.14 s（约 2.03 FPS） | 证明链路，不确认进食；JSONL 117 行 |
| Pi → MQTT → Backend tracking | `cam_bowls`、640×480、3 个 detection、`stale=false`，id 为 null/uncertain | 证明真实数据可查询，不证明所有猫准确追回 |
| 视频推流 | MediaMTX 日志 `stream is available and online`，H264，HLS muxer 正常；8888 独立播放器可见，手动心跳后 PurrWatch 也可播放 | 仅视频链路及临时状态机制，无自动心跳 |
| RTSP 回读 + Pi AI | 100 帧 / 244 检测 / 2 zone / 1 suspected_drinking / 54.56 s（约 1.83 FPS），MQTT 正常退出 | 饮水事件在 eos 结束时生成，不能当真实饮水证据；实际入库未单独核验 |
| 前端与 LCD 同时显示 | 用户确认 LCD 检测框正常，前端可绘制框但部分偏移/缺失 | 只通过联通性，不通过视频检测同步或准确率 |
| 真实 ROI 热更新与断线恢复 | 软件端测试覆盖、真机在线更新和断线长测未完成 | 待联合验收 |

检测次数是逐帧累加，不是独立猫数；置信度不是准确率。上述前端手工结果来自用户实际联调反馈，截图可由提交人在 PR 中附上（删除凭据及私人内容）。

### 当前待解决缺陷与建议责任人

| 优先级 | 问题及修改建议 | 建议负责人 | 验收指标（建议，待团队确认） |
|---|---|---|---|
| 阻塞 | `backend/app/seed.py` 默认 ROI 自动存在；新环境无用户 ROI 时应为空，旧示例数据的迁移须经同意，真实已配置 ROI 不应清除；前端显示未配置，AI 不判对应行为 | Backend 主责 + AI/Frontend | 新库无 ROI 时 0 进食/饮水/区域事件；配置后触发和清除后停止，两摄像头隔离 |
| 阻塞 | `console.js` detLayer + `Console.vue` object-fit:cover：4:3 源被裁至 16:9，检测框仍按容器；ROI 编辑也须使用同一坐标变换 | Frontend 主责 + AI 提供 JSON | 4:3、16:9、全屏、resize 同一帧框与 ROI 坐标一致；测试空框/旧数据 |
| 阻塞 | HLS 有缓冲、MQTT 仅最新帧，RTSP AI 回读也有缓冲；评估单源、采集时间戳与前端按播放时间选框/过期清除，不能靠固定经验偏移 | AI + Frontend + Backend | 静止和移动猫对齐；记录端到端延时、同帧坐标误差及丢帧，不虚构 30 FPS 推理 |
| 高 | 截止/丢失 `eos/lost` 可能产生疑似进食；讨论过滤或明确标注不完整访问；保证不将区域停留表述为真实摄入 | AI + Backend | 明确关闭原因，空 ROI 不触发，多猫共享只生成一事件、同 ID 不重复入库 |
| 高 | 同帧核查 YOLO 输出、ByteTrack 保留框、MQTT detections 与前端显示，区分漏检/遮挡/过期/裁剪；先排查再改模型 | AI + Frontend | 同一帧 frame_id/ts 对照，记录漏检、ID 变化和不同场景；不以体感代替统计 |
| 高 | 正式摄像头状态应来自真实采集/视频健康，不能由手动脚本永久标在线 | Backend + AI/IoT | 正常、断流、恢复、退出的状态正确；不与 tracking 的 3 秒 stale 混淆 |
| 高 | 单 Picamera2 采集 → 独立编码推流/最新帧 AI/LCD，避免重复占摄像头或往返解码；可加入可靠停止/重连 | AI + IoT | 单命令启动/停止，CPU/内存/温度/FPS/延迟和长期稳定性有日志 |
| 中 | 后台实际事件查询、录像关联、权限与 Broker ACL、消息去重、网络中断测试 | Backend + IoT + Frontend | 事件 ID/时间戳一致，真实与模拟隔离，测试数据不写正式库 |

## 5. 后续小组对接与待确认事项

建议由 Backend 负责人组织端到端联调，组长确认接口与合并门槛。AI 负责真机与模型，Frontend 负责播放器/映射/ROI UI，IoT 负责 Broker、网络和固件。以下是待组员确认，而非替组员作出决定：

- [ ] 组长：目标分支、PR 提交范围及 Review 人，至少一名成员 Review，CI 全绿后才考虑合并；上述阻塞项如何安排修复或隔离。
- [ ] Backend：确认 camera_id 注册/归属、ROI 空值与版本、初始化样例迁移策略、事件唯一来源、入库查询以及状态心跳契约。
- [ ] Frontend：确认同源坐标映射与时间戳同步方案，ROI 编辑与检测框共享变换，未配置区域/陈旧数据/离线状态的 UI。
- [ ] IoT：确认不提供称重；环境节点契约、Broker 地址与认证/授权、设备网络与时间同步；不修改原固件协议。
- [ ] AI：确认正式推流/采集架构、性能预算、区域判定与失踪/EOS 规则，后续 ID 模型作为独立阶段。
- [ ] 共测：无猫 → 单猫 → 多猫/遮挡 → 无 ROI → 设置/清除 ROI → food/water/禁区验证 → 网络断开与恢复 → 长时间视频/AI 运行；逐项保留证据。
- [ ] 最终验收：除 CI 软件测试外，同步验收检测框、事件、ROI、状态和性能；在明确接受范围前不标记为 Ready to merge。

## 6. 开发规范、风险与回滚

- 不直接改 main，不 force-push；最新 team/main 和 PR base 由实际远端核实。当前隔离基线的早期非 Conventional Commits 保留历史；若组内要求每个新提交都合规，由组长确认采用新的 squash 分支/替代 PR，而非重写已共享分支。
- PR 标题建议 `feat(ai): 统一桌面与树莓派 MQTT 视觉联调接口`；Draft 使用 GitHub 原生 Draft 状态，不要在标题加 `[Draft][P1]` 前缀。正文按模板填写。所有新提交使用 Conventional Commits。
- CI 保留原 Ruff、格式、后端测试、前端检查及标题/正文检查；修复代码而非跳过检查。固定 Ruff 版本与 pre-commit 一致，补齐真实 MQTT 测试依赖、独立测试库及前端测试，并在 PR 编辑时重新检查。实际 GitHub CI 结果仍须等待 GitHub。
- 不迁移数据库结构、删除历史兼容字段或提交敏感/运行文件。正式部署需认证、ACL、密码管理和数据隔离。回滚应由组长通过独立 revert PR 恢复相应变更；本地测试分支可保留或丢弃，不影响原始 B2.0 工作区。

## 7. 本次 CI 修复复测（隔离工作区）

本轮在原有 P1 源码副本上复现 Ruff，基线 0 错误，而 P1 初始 10 lint 错误、15 文件待格式化；已修复 import 顺序、日志初始化顺序、测试单行语句和未使用变量，并按团队格式工具整理。没有关闭检查、添加 ignore 或更改断言。Ruff 0.9.6 与团队 pre-commit 一致；CI 现在运行实际 MQTT 测试、Frontend 单测，使用独立数据库并在 PR 标题/正文编辑时重新触发。新增 `amqtt==0.12.2` 仅为 dev 测试依赖。

| 实际执行 | 结果 |
|---|---|
| `python -m ruff check .` | 通过，0 错误 |
| `python -m ruff format --check .` | 通过，138 个 Python 文件格式正确 |
| Backend，Python 3.13.5：`cd backend && python -m pytest -q`（独立 DB/storage，已安装 amqtt） | **106 passed**，含真实本地 Broker 的 P1 测试 |
| `cd ai-service && python -m pytest -q tests/test_p1_adapter.py tests/test_pipeline.py`（Python 3.13.5，安装 NumPy/OpenCV，无真实模型） | **10 passed** |
| `python -m pytest -q scripts/tests`（Python 3.13.5） | 23 passed |
| `python -m pytest -q simulator/tests`（Python 3.13.5，未启动独立外部 Broker/API） | 46 passed，13 skipped |
| `npm run lint`、`npm run format:check`、`npm test`、`npm run build`（Node 24） | 全部通过，17 tests passed；构建提示 bundle 较大 |
| `python -m pre_commit run --all-files` | 远程 hook 下载被本环境 TLS 证书问题阻塞；未关闭证书校验 |
| 使用已安装的相同版本 `pre-commit-hooks==5.0.0`、Ruff 0.9.6 及本地等效 hook 配置执行 `pre-commit run --all-files` | 11 项通过，包含 YAML/JSON、冲突符号、文件大小、末尾换行、Ruff 及前端检查。原仓库 pre-commit 配置未改；需在实际 GitHub/Windows 环境重新运行原命令 |
| `git diff --check` / `scripts/check_commit_msg.py` | 本轮 diff 和新提交标题已检查 |

本次未重跑依赖真实 Windows 权重的 AI 全量 413 测试（413 是前次桌面记录）；未重新连接 Pi 或运行实机回归；未宣称远端 CI 已通过。等效 hook 检查中补齐了 2026-12-25 的两个跟踪 JSON 证据文件和一个旧报告的末尾 LF，仅格式变化，原有 JSON 值及报告文本未变。原始的 P1 文件也修复了空行末尾空白。仍需提交人在真实 PR 分支运行原 pre-commit、查看 GitHub Actions，并附非敏感前端截图。
