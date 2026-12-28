# PurrWatch P1 — 双运行时 AI/MQTT 接入（范围收缩版）

## 1. 范围结论

- P1 **仅负责双运行时 AI/MQTT 接入**：桌面 PyTorch 与树莓派 NCNN 两种运行方式、YOLO 检测与 ByteTrack 追踪、统一 MQTT 适配层、ROI 配置同步、默认关闭个体身份识别，以及必要的自动化测试和 CI 修复。
- P1 **不正式调整第一版产品范围**。以下最新 `main` 已验收能力保持原实现，不由 P1 修改：
  - 模拟称重（`bowls-01` 等旧节点/模拟器）与前端称重指标、曲线、环境与盆重页面；
  - 后台“区域 + 重量融合”的疑似进食/疑似饮水/水盆倾倒判断与多猫共享整体事件；
  - 烟感告警与回放标记；
  - WebSocket 实时遥测与节点状态推送；
  - 摄像头心跳相关脚本与演示启动接入；
  - 后台 `PURRWATCH_AI_IDENTITY_MODE=auto|cat_only` 身份兼容逻辑（P1 AI 默认仍只发 `cat_id=null`、`identity=uncertain`）。
- 纯视觉去称重方案单独整理为待团队讨论需求，**不在本 PR 范围**（见交接文档说明）。
- 交接与审计详情见 `docs/P1_TEAM_HANDOFF_2026-12-28.md`。

## 2. 本次分支实际改动边界

相对最新 `team/main`：

| 模块 | 处理 | 说明 |
|---|---|---|
| `ai-service/` | 保留/新增 | 双运行时入口、统一适配层、MQTT/ROI 同步、检测/跟踪/规则/研究代码与测试（原有 MeowID/Re-ID 原型、`tracking_main.py`、历史研究脚本均保留，不删除） |
| `backend/app/mqtt_client.py` | 最小接口兼容 | ROI 发布使用 QoS1 + retain；MQTT 重连时重发数据库中的 ROI 快照；AI 主题校验 topic 与 payload `camera_id` 一致；其余既有 ingestion 行为不变 |
| `backend/app/routers/settings.py` | 最小接口兼容 | `PUT /api/settings/roi` 校验 `food`/`water`/`forbidden` 矩形合法性、保证 `updated_ts_ms` 单调递增；保留原有保存与发布失败不影响保存的行为 |
| `backend/app/services/ingest.py` | **不修改** | 完整保留 main 的区域+重量融合、多猫共享、烟感、身份 auto、focus 指令等既有逻辑 |
| `frontend/src/prototype/console.js` 等前端 | **不修改** | 保留 main 的称重指标/曲线/环境与盆重页面、WebSocket 遥测与现有交互 |
| `simulator/` | **不修改** | 保留 main 的称重融合演示与模拟器 e2e 用例 |
| `backend/tests/` 既有测试 | **不修改** | main 既有测试全部保持；仅新增 `test_p1_mqtt.py` |
| `docs/contracts/mqtt_topics.md` | 最小补充 | 保留 main 的身份/称重/共享事件契约；仅补充 P1 ROI retained/QoS1 与去重口径待确认说明 |
| CI / 开发依赖 | 必要修复 | 固定 Ruff 0.9.6、增加 `amqtt==0.12.2`、后端测试独立临时库、前端测试与 PR 编辑触发 |

## 3. AI 接口与运行

### 3.1 MQTT 主题（与 main 契约一致）

| 方向 | 主题 | QoS / retain | 说明 |
|---|---|---|---|
| AI → Broker | `pet/ai/{camera_id}/tracking` | 0 / false | 归一化 xywh、Unix epoch 毫秒、`frame_width/frame_height`；空帧也发 `[]`；`cat_id=null`、`identity=uncertain` |
| AI → Broker | `pet/ai/{camera_id}/zone` | 1 / false | `food`/`water`/`forbidden` 的 `enter`/`leave`，携带 `session_id`、`reason`、`shared` |
| AI → Broker | `pet/ai/{camera_id}/event` | 1 / false | 疑似进食/饮水候选与异常事件；AI 侧 `cat_id=null`、`identity=uncertain`、`weight_change_g=null`、`meta.source=vision` |
| Backend → AI | `pet/ai/{camera_id}/config/roi` | 1 / true | `PUT /api/settings/roi` 保存后发布；后台 MQTT 重连时重发数据库快照；AI 只接受 `camera_id` 匹配、`updated_ts_ms` 递增、坐标合法的配置 |

断线行为：tracking 不排队；zone/event 使用上限 1000 条的进程内队列（满丢最旧），恢复连接后补发；退出时最多等待 2 秒确认。不承诺断电、队列溢出或长期离线可靠送达。未收到有效 ROI 的在线 AI 只上报 tracking 与无区域依赖的异常规则。

### 3.2 桌面与树莓派

- 桌面：`ai-service/app/main.py`，使用用户本地单类别 YOLO26n PyTorch 权重 + Ultralytics ByteTrack；权重不入库。
- 树莓派：`ai-service/app/pi_main.py`，Picamera2（OV5647 CSI 640×480）→ 已有 C.7 `pi_runtime` 的 NCNN FP16 640 检测器 → Standalone ByteTrack → 共享 `EdgeAdapter`；入口不导入 Torch/ORT/identity 模型；LCD（`/dev/fb1` 或 `/dev/fb0`，480×320 RGB565）显示已推理帧、ROI、检测框与临时 `Cat #{track_id}`。
- 身份默认关闭：`configs/p1_cam_bowls.yaml` 中 `identity.enabled: false`；`edge_adapter.py` 所有业务消息统一 `cat_id=null`、`identity=uncertain`。原有 `identity.py`、ResNet50 外观原型、`tracking_main.py` 与历史研究脚本保留，不启用 ORT/Re-ID。
- 本地配置：复制 `configs/p1_cam_bowls.yaml` 为本地未入库配置，填写实际 `camera_id`、Broker、权重绝对路径；不要提交密码或 Token。Pi 使用既有 C.7 `pi_runtime` 与 NCNN 640 模型目录，不能只改配置到 384。

## 4. 待 Backend 负责人确认：zone/event 与后台融合重复（阻断项）

当前 `main` 后台同时存在两条视觉事件路径：

1. `ingest_ai_zone`：food/water `enter` + `leave` 之间读取重量读数，按重量变化生成 `suspected_eating`/`suspected_drinking`/`anomaly_bowl_tipped`；`forbidden` 离开生成 `zone_intrusion` 事件与告警；多猫重叠合并共享整体事件。
2. `ingest_ai_event`：直接入库 AI 上报事件（按 `event_id` 去重），异常类事件同时生成告警。

P1 AI 适配层目前按原 AI 服务契约同时发布 `zone` 与 `event`（含疑似进食/饮水与异常事件）。在隔离临时库上对当前 `main` 后端做探针验证（不修改 main 逻辑/测试）：

- food 区域有重量下降（400→380 g，30 秒）：`ingest_ai_zone` 返回融合事件 `suspected_eating`（`weight_change_g=-20.0`），`ingest_ai_event` 再入库 AI 事件 `suspected_eating`（`weight_change_g=null`），同一访问产生 **2 条疑似进食事件**；
- forbidden 区域进入+离开：`ingest_ai_zone` 生成 1 条 `zone_intrusion` + 1 条告警，`ingest_ai_event` 再生成 1 条 `zone_intrusion` + 1 条告警，共 **2 条事件、2 条告警**。

两种可选行为（需要 Backend 负责人确认，不在本 PR 擅自选择或修改 main 测试）：

- **行为 A：后台融合为唯一视觉事件源**。P1 AI 接入时只发 tracking/zone（或提供显式开关关闭 AI 重复事件），保留 main 重量融合、共享事件和告警；纯视觉、无重量时不产生进食/饮水事件，需要单独的纯视觉去称重方案（待团队讨论，不在本 PR）。
- **行为 B：AI event 为事件源**。后台对已有 AI 事件跳过融合/去重或显式关闭部分融合路径，并同步修改 `ingest.py`、契约与既有测试；这超出“P1 仅 AI 接入”范围，需 Backend/组长确认后单独立项。

本分支保持 **main 后端不改、测试不改**，AI 端沿用现有 zone+event 行为；在该口径确认前，带重量遥测的真实联调会出现上述重复事件，PR 保持 Draft，不宣称端到端验收通过。详细测试案例见交接文档。
