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
| `docs/contracts/mqtt_topics.md` | 最小补充 | 保留 main 的身份/称重/共享事件契约；补充 P1 ROI retained/QoS1 与行为 A 事件归属/去重说明 |
| CI / 开发依赖 | 必要修复 | 固定 Ruff 0.9.6、增加 `amqtt==0.12.2`、后端测试独立临时库、前端测试与 PR 编辑触发 |

## 3. AI 接口与运行

### 3.1 MQTT 主题（与 main 契约一致）

| 方向 | 主题 | QoS / retain | 说明 |
|---|---|---|---|
| AI → Broker | `pet/ai/{camera_id}/tracking` | 0 / false | 归一化 xywh、Unix epoch 毫秒、`frame_width/frame_height`；空帧也发 `[]`；`cat_id=null`、`identity=uncertain` |
| AI → Broker | `pet/ai/{camera_id}/zone` | 1 / false | `food`/`water`/`forbidden` 的 `enter`/`leave`，携带 `session_id`、`reason`、`shared` |
| AI → Broker | `pet/ai/{camera_id}/event` | 1 / false | 行为 A 下仅发后端融合未覆盖的纯视觉异常（如 `prolonged_stay`/`cat_conflict`/`abnormal_activity`）；AI 侧 `cat_id=null`、`identity=uncertain`、`weight_change_g=null`、`meta.source=vision` |
| Backend → AI | `pet/ai/{camera_id}/config/roi` | 1 / true | `PUT /api/settings/roi` 保存后发布；后台 MQTT 重连时重发数据库快照；AI 只接受 `camera_id` 匹配、`updated_ts_ms` 递增、坐标合法的配置 |

断线行为：tracking 不排队；zone/event 使用上限 1000 条的进程内队列（满丢最旧），恢复连接后补发；退出时最多等待 2 秒确认。不承诺断电、队列溢出或长期离线可靠送达。未收到有效 ROI 的在线 AI 只上报 tracking 与无区域依赖的异常规则。

### 3.2 桌面与树莓派

- 桌面：`ai-service/app/main.py`，使用用户本地单类别 YOLO26n PyTorch 权重 + Ultralytics ByteTrack；权重不入库。
- 树莓派：`ai-service/app/pi_main.py`，Picamera2（OV5647 CSI 640×480）→ 已有 C.7 `pi_runtime` 的 NCNN FP16 640 检测器 → Standalone ByteTrack → 共享 `EdgeAdapter`；入口不导入 Torch/ORT/identity 模型；LCD（`/dev/fb1` 或 `/dev/fb0`，480×320 RGB565）显示已推理帧、ROI、检测框与临时 `Cat #{track_id}`。
- 身份默认关闭：`configs/p1_cam_bowls.yaml` 中 `identity.enabled: false`；`edge_adapter.py` 所有业务消息统一 `cat_id=null`、`identity=uncertain`。原有 `identity.py`、ResNet50 外观原型、`tracking_main.py` 与历史研究脚本保留，不启用 ORT/Re-ID。
- 本地配置：复制 `configs/p1_cam_bowls.yaml` 为本地未入库配置，填写实际 `camera_id`、Broker、权重绝对路径；不要提交密码或 Token。Pi 使用既有 C.7 `pi_runtime` 与 NCNN 640 模型目录，不能只改配置到 384。

## 4. 已确认行为 A：后端融合为唯一视觉事件源

`main` 后台同时存在两条视觉事件路径：

1. `ingest_ai_zone`：food/water `enter` + `leave` 之间读取重量读数，按重量变化生成 `suspected_eating`/`suspected_drinking`/`anomaly_bowl_tipped`；`forbidden` 离开生成 `zone_intrusion` 事件与告警；多猫重叠合并共享整体事件。
2. `ingest_ai_event`：直接入库 AI 上报事件（按 `event_id` 去重），异常类事件同时生成告警。

合并前的隔离探针曾复现重复问题：

- food 区域有重量下降（400→380 g，30 秒）：后端融合与 AI event 各生成 1 条 `suspected_eating`，同一访问产生 **2 条**；
- forbidden 区域进入+离开：后端与 AI 各生成 1 条 `zone_intrusion` 与告警，共 **2 条事件、2 条告警**。

**最终决议：采用行为 A**。保留 `main` 后端“区域+重量融合”为唯一事件源，AI 端不再重复发送后端已能生成的事件：

- AI 默认（`configs/cam_bowls.yaml`、`configs/cam_living.yaml`、`configs/p1_cam_bowls.yaml` 及代码默认值）保持 `feeding.enabled: false` 与 `anomalies.zone_intrusion.enabled: false`；
- AI 继续上报 `pet/ai/{camera}/tracking` 与 `pet/ai/{camera}/zone`（food/water/forbidden）；
- `suspected_eating`、`suspected_drinking`、`anomaly_bowl_tipped`、`zone_intrusion` 及对应告警、多猫共享事件由后端根据 `zone` + 重量遥测生成；
- AI `event` 仅用于后端融合未覆盖的纯视觉异常（如 `prolonged_stay`、`cat_conflict`、`abnormal_activity`）；
- 没有重量读数时后端不生成进食/饮水/倾倒事件；纯视觉去称重方案仍作为独立需求，不在当前 P1 范围；
- `feeding.enabled` / `anomalies.zone_intrusion.enabled` 若在自定义配置中显式开启，仅用于无后台的离线纯视觉实验，与后台联调会重新产生重复事件。

对应回归：`backend/tests/test_p1_mqtt.py` 验证 AI 只发 zone、不产生重复 event；`ai-service/tests/test_p1_adapter.py` 验证三类区域的 zone-only 行为及非后端覆盖异常仍可上报；`backend/tests/test_event_fusion.py`、`backend/tests/test_pr3_features.py` 保持验证后端融合/共享/倾倒唯一事件。
