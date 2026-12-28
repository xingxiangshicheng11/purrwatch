# PurrWatch P1 阶段交接（范围收缩版）：双运行时 AI/MQTT 接入

- 日期：2026-12-28（中国时间）
- 状态：**Draft 阶段性交付，待组长/Backend/Frontend/IoT 联合 Review；未完成端到端验收，不具备合并/上线条件。**
- 审计基线：最新 `team/main@46d8e1e`（PR #42 旧基线为 `707262e`，旧 head `08f8a5d`；PR #17 为 `feat/ai-vision@613d80b`）
- 本分支：`integration/p1-scope-contraction`（从最新 `team/main@46d8e1e` 建立的隔离分支，未推送、未修改 main）
- **范围决定：P1 不再正式调整第一版产品范围，仅负责双运行时 AI/MQTT 接入。**
- 相关资料：[团队规范](../CONTRIBUTING.md)、[P1 接入说明](P1_INTEGRATION.md)、[MQTT 契约](contracts/mqtt_topics.md)；旧版纯视觉去称重方案另见工作区外部文档 `GPT_REPORTS/P1_VISION_ONLY_DEWEIGHING_PROPOSAL_2026-12-28.md`（待团队讨论，不纳入本 PR）。
- **后续更新（2026-12-28）**：PR #47 已合并；事件归属已确认采用**行为 A**（后端区域+重量融合为唯一事件源），AI 默认配置已关闭 `feeding` 与 `anomalies.zone_intrusion` 的重复 `event` 发布并补充回归测试。以下“Draft / 阻断项 / 待确认”为合并前历史记录，当前状态见 `docs/P1_INTEGRATION.md` 第 4 节。

## 1. 审计结论

### 1.1 远端与 PR 状态（审计时）

| 对象 | 状态 |
|---|---|
| 最新 `team/main` | `46d8e1e feat(integration): 新增摄像头定时心跳脚本并接入演示启动 (#45)`；已包含 #41 MQ-2 报告、#43 前端 WebSocket 实时遥测、#44 后端 AI 身份 auto 兼容、#45 摄像头定时心跳 |
| PR #42（旧） | Draft，head `integration/p1-mqtt-dual-runtime@08f8a5d`，base `main`（旧基线 `707262e`）；与最新 main 冲突 `mergeable_state=dirty`；旧 head 无 CI 运行（旧 `63cdf80` 上 backend Ruff/pr-title 失败）；99 files |
| PR #17（旧） | `feat/ai-vision@613d80b` → `main`，open/non-draft，3 commits（`a091376`、`7fd5952`、`613d80b`），71 files；旧 PR #42 包含这三笔提交（旧 main 尚未合并 AI 服务） |
| 当前独立工作区 | 新 worktree `team_integration/purrwatch_p1_scope`，分支 `integration/p1-scope-contraction`，基于 `team/main@46d8e1e`；原始 `purrwatch` 未动 |

组长审查意见要点：PR #42 修改 `ingest.py`（移除视觉+重量融合）、`settings.py`、`console.js`（移除称重指标/曲线/环境与盆重）并宣称第一版不支持多猫共享事件、物品倾倒，改变了第一版产品范围，不能作为纯 AI PR 合并；P1 若只是接入双运行时 AI/MQTT，后端融合逻辑和前端称重页面应保持不动；若确实要改为纯视觉、去称重，需单独拆 PR、同步更新需求/接口契约/测试/汇报口径并经团队确认。旧 `feat/ai-vision` 提交已包含在 #42，建议在 #42 收口后再关闭旧 PR #17（本轮不关闭 #17）。

### 1.2 文件分类（旧 PR #42 实际改动 vs 新方案处理）

| 分类 | 主要文件 | 处理 |
|---|---|---|
| 必须保留的 AI 接入功能 | `ai-service/app/{edge_adapter,pi_main,roi_sync,pipeline,publisher,events,zones,config,main,detector,sources,tracker,video_reader,visualize,visualizer,identity,tracking_main}.py`、`ai-service/configs/{p1_cam_bowls,cam_bowls,cam_living,tracking}.yaml`、`ai-service/assets/*`、`ai-service/tests/*`、`ai-service/scripts/*`（含 MeowID/身份原型/Re-ID/遮挡/B1 等历史研究代码与测试）、`ai-service/README.md`、`ai-service/requirements-*.txt` | 保留/移植到新分支；不删除任何原有研究成果；`pi_main` 不加载 identity/ORT/Torch；默认配置 `identity.enabled=false` |
| 必要的接口兼容修改 | `backend/app/mqtt_client.py`（ROI QoS1+retain、重连重发 ROI 快照、AI 主题 camera_id 校验）；`backend/app/routers/settings.py`（ROI 矩形合法性与 `updated_ts_ms` 递增校验）；`backend/requirements-dev.txt`（Ruff 0.9.6、amqtt==0.12.2）；`.github/workflows/ci.yml`（PR edited/ready_for_review、独立临时测试库、前端 npm test）；`ruff.toml`（`known-first-party` 增加 `scripts`）；`.gitignore`（AI 权重/输出/资产忽略）；`backend/tests/test_p1_mqtt.py`（新增真实 MQTT 测试）；`docs/contracts/mqtt_topics.md` 仅追加 ROI QoS1+retain 与去重待确认说明 | 只做最小接口兼容，不改变 main 业务规则、不改 main 既有测试 |
| 改变现有产品范围的修改（已撤回，不进入新分支） | `backend/app/services/ingest.py`（旧 P1 删除视觉+重量融合、强制身份/事件覆盖、删除 focus）；`backend/tests/{test_event_fusion,test_pr3_features,test_scenario_fixes,test_realtime_tracking,test_n5_backend_protocol}.py`（旧 P1 改写断言）；`frontend/src/prototype/console.js`（旧 P1 去称重）；`simulator/ai_event_sim.py`、`simulator/tests/test_e2e_mqtt.py`（旧 P1 改为纯视觉事件）；旧 `docs/contracts/mqtt_topics.md` 去称重/身份改写；旧 `docs/P1_TEAM_INTEGRATION_PROGRESS_2026-12-28.md` 与旧 `docs/evidence/2026-12-28/` 截图（展示去称重后的旧前端） | 新分支从 main 出发，不包含这些改动；恢复 main 的模拟称重、区域+重量融合、水盆倾倒、多猫共享、烟感、前端称重、WS 遥测、摄像头心跳；纯视觉去称重另整理为待讨论需求 |
| 无关修改或重复提交 | 旧 PR #42 中 PR #17 的 3 个提交（`a091376`、`7fd5952`、`613d80b`）为 AI 服务前置内容，属重复/待收口内容；旧分支相对新 main 缺失的 `.env.example`、`backend/app/config.py`、`deploy/*`、`docs/experiments/mq2-*`、`docs/contracts/api.md`、`docs/frontend-guide.md`、`README.md`、`scripts/camera_heartbeat.py` 及测试、`backend/tests/test_ai_identity_auto.py` 等差异是旧分支基线过旧造成 | 新分支基于最新 main，上述 main 新增内容全部保留、不产生反向差异；PR #17 不重复合并，待 #42 收口后由组长决定关闭；旧分支非规范提交不重写历史 |

### 1.3 重点文件逐文件处理计划

| 文件 | 旧 PR #42 | 新方案 |
|---|---|---|
| `backend/app/services/ingest.py` | 删除视觉+重量融合、强制 `cat_id=null/identity=uncertain/weight_change_g=null`、删除 focus 指令、zone 不再产生事件 | **恢复为最新 main 原文件（零差异）**：保留 `_zone_weight_change`、`_finalize_shared_zone_event`、`anomaly_bowl_tipped`、多猫共享、`_resolve_ai_cat_identity`、focus 采样指令、烟感/遥测逻辑；不修改 main 测试来掩盖任何差异 |
| `backend/app/routers/settings.py` | 增加 ROI 校验与 `updated_ts_ms` 递增 | 保留 main 原有接口语义，仅保留上述 ROI 校验；单测 `test_roi_notify.py` 等 main 测试保持通过 |
| `backend/app/mqtt_client.py` | ROI QoS1/retain、重连重发快照、camera_id 校验、ingest 分发 | 保留 main 的所有 ingest 分发不变，仅保留 ROI QoS1/retain/快照重发、AI 主题 `camera_id` 一致性校验与必要日志；不改变 zone/event/tracking 的后台业务处理 |
| `frontend/src/prototype/console.js` | 移除模拟称重指标/曲线/环境与盆重/阈值等 | **恢复为最新 main 原文件（零差异）**；保留称重指标、曲线、环境与盆重、WS 遥测、事件与告警页面；不在本 PR 调整前端 |
| `simulator/ai_event_sim.py`、`simulator/tests/test_e2e_mqtt.py` | 改为纯视觉 zone/event 场景 | **恢复为最新 main 原文件（零差异）**；保留称重融合场景与测试 |
| `docs/contracts/mqtt_topics.md` | 改写身份/去称重/事件语义 | 保留最新 main 的身份 auto、称重融合、多猫共享、烟感等全部契约；仅追加 ROI QoS1+retain 与 P1 去重口径待 Backend 确认的说明 |
| `backend/tests/test_p1_mqtt.py` | 新增真实本地 Broker 测试（旧值基于去称重断言） | 新增并保留；只调整测试隔离（记录基线事件，避免种子数据干扰），不修改 main 既有测试 |

## 2. 新分支实际改动清单

- 新增/替换 `ai-service/` 完整运行时与研究代码（76 个文件）：双运行时入口、共享 `EdgeAdapter`、ROI 同步、AI 配置、检测/跟踪/规则/身份原型/独立跟踪/B1 研究脚本与测试；保留原有 MeowID/Re-ID 原型（`identity.py`、`tracking_main.py` 等）和全部历史脚本/测试。
- 修改 `backend/app/mqtt_client.py`、`backend/app/routers/settings.py`（仅 ROI 接口兼容）。
- 新增 `backend/tests/test_p1_mqtt.py`（真实 amqtt 本地 Broker + 后台 + AI 适配层联调）。
- 修改 `.github/workflows/ci.yml`、`backend/requirements-dev.txt`、`ruff.toml`、`.gitignore`（CI/测试/忽略规则）。
- 修改/新增文档：`docs/contracts/mqtt_topics.md`（仅追加 ROI 说明）、`docs/P1_INTEGRATION.md`（重写为范围收缩版）、`docs/P1_TEAM_HANDOFF_2026-12-28.md`（本文件）、`docs/P1_DESKTOP_VALIDATION_2026-12-27.md`（保留历史桌面 dry-run 记录并加范围说明）。
- **无差异确认**：`backend/app/services/ingest.py`、全部既有 `backend/tests/`、`frontend/`、`simulator/`、`scripts/camera_heartbeat.py`、`scripts/tests/`、`deploy/`、`.env.example`、`backend/app/config.py`、`docs/contracts/api.md`、`docs/experiments/mq2-*` 等均与 `team/main@46d8e1e` 一致。
- 旧截图 `docs/evidence/2026-12-28/p1-frontend-*.jpeg` 与旧 `docs/P1_TEAM_INTEGRATION_PROGRESS_2026-12-28.md` 未进入新分支（展示的是已撤回的去称重前端）。

## 3. 必须保留/恢复的最新 main 已验收功能对照

| 能力 | 新分支状态 | 依据 |
|---|---|---|
| 模拟称重（旧节点/模拟器） | 保留 | main `ingest.py` / `simulator/` 零差异；main 测试通过 |
| 区域+重量融合的进食、饮水、水盆倾倒 | 保留 | `ingest.py` 零差异；`test_event_fusion.py` 等 main 测试通过 |
| 前端称重指标、曲线、环境与盆重页面 | 保留 | `frontend/` 零差异；17 个前端测试、lint、format、build 通过 |
| 多猫共享整体事件 | 保留 | `ingest.py` `_finalize_shared_zone_event` 与 main 测试零差异 |
| 烟感告警与回放标记 | 保留 | main `ingest.py` / 契约 / 测试零差异 |
| WebSocket 实时遥测与节点状态 | 保留 | main `console.js` / backend WS 代码零差异 |
| 摄像头定时心跳脚本与演示接入 | 保留 | main `scripts/camera_heartbeat.py`、`scripts/tests/`、`deploy/` 零差异 |
| AI 第一版只识别“猫”、不做个体身份 | 保留 | P1 默认配置 `identity.enabled=false`；`EdgeAdapter` 所有业务消息 `cat_id=null`、`identity=uncertain`；新增/保留断言测试 |
| 原有 MeowID/身份原型/轻量 Re-ID 研究代码 | 保留 | `ai-service/app/identity.py`、`tracking_main.py`、历史研究脚本/测试全部保留，未删除未启用 |
| 后台身份 auto 兼容 | 保留 | `ingest.py` 零差异，`test_ai_identity_auto.py` 通过；P1 AI 默认不发 confirmed 身份 |

## 4. 阻断项：zone/event 与后台融合重复事件（待 Backend 负责人确认）

**当前事实**（未修改 main 逻辑/测试，仅在隔离临时 DB 上运行探针 `p1_semantic_probe.py`）：

- `main` 后台 `ingest_ai_zone` 在 food/water 离开时按重量差生成融合事件；`forbidden` 离开生成 `zone_intrusion` + 告警；`ingest_ai_event` 直接把 AI 事件入库（异常类再生成告警）。
- 旧 P1 AI `EdgeAdapter` 同时发布 `zone` 与 `event`（含疑似进食/饮水与异常事件）。两者叠加的探针结果：
  - food 访问（400→380 g，30 秒，identity=uncertain）：`ingest_ai_zone` 生成 `suspected_eating`（`weight_change_g=-20.0`），`ingest_ai_event` 再入库 `suspected_eating`（`weight_change_g=null`）→ **同一访问 2 条疑似进食事件**；
  - forbidden 进入/离开：`ingest_ai_zone` 生成 1 条 `zone_intrusion` + 1 条告警，`ingest_ai_event` 再入库 1 条 + 1 条告警 → **2 条事件、2 条告警**。

**两种待确认行为及测试案例**：

| 用例 | 输入 | 行为 A：后台融合为唯一事件源（AI 抑制重复 event/只发 zone） | 行为 B：AI event 为事件源（后台关闭/去重融合） | 当前 main+P1 AI 实测 |
|---|---|---|---|---|
| TC1 food 访问 + 重量下降 | food enter/leave（400→380 g）+ AI suspected_eating event | 1 条融合 `suspected_eating`，`weight_change_g≈-20`，无重复 AI event | 1 条 AI `suspected_eating`，`weight_change_g=null`，后台不重复生成 | **2 条**：`(-20.0)` 与 `(null)` 各 1 条 |
| TC2 forbidden 进入/离开 | forbidden enter/leave + AI zone_intrusion event | 1 条 `zone_intrusion` + 1 条告警 | 1 条 AI `zone_intrusion` + 1 条告警 | **2 条事件 + 2 条告警** |
| TC3 water 大重量下降 | water enter/leave（1200→1000 g）+ AI suspected_drinking event | 1 条 `anomaly_bowl_tipped` + critical 告警（融合路径） | 需 Backend 明确水盆倾倒是否仍由重量判断；否则无法保留倾倒能力 | 预期同时出现融合 `anomaly_bowl_tipped` 与 AI `suspected_drinking`（未在本次探针中固化） |
| TC4 多猫同区域 | 两 track 重叠进入 food 后全部离开 | 后台生成 1 条共享整体事件，AI 不重复发 event | AI 生成共享事件，后台不重复生成；需定义与后台 `meta.track_ids` 的映射 | AI 与后台均可能各生成 1 条（待补探针） |
| TC5 无重量读数（纯视觉） | food/water enter/leave 无称重遥测 + AI event | 后台融合返回 None，**不产生进食/饮水事件**（纯视觉需另行立项） | 1 条 AI 疑似事件（无重量证据） | 1 条 AI 事件 |

- **行为 A** 保留 main 已验收称重/融合/共享/倾倒逻辑，但纯视觉（无重量）下不产生进食/饮水/倾倒事件，需与“纯视觉去称重方案”一起由团队决策（该方案不在本 PR）。
- **行为 B** 会把 AI 事件提升为唯一事件源，需要 Backend 调整 `ingest.py`、契约、main 测试与告警去重；超出 P1“仅 AI 接入”范围，本分支不擅自修改。
- **本轮处理**：新分支保持 main 后端和测试原样，AI 端未擅自删除 `event` 发布逻辑；在 Backend 负责人确认前，带重量遥测的真实联调仍存在重复事件风险，PR 保持 Draft，不宣称完成端到端验收。

## 5. 验证结果（新分支实际执行）

环境说明：Windows 本机仅有 Python 3.12.8，使用独立临时 venv（`C:\Users\31384\AppData\Local\Temp\opencode\p1_ci_venv`，Ruff 0.9.6、pre-commit 4.7.0、amqtt 0.12.2）；GitHub CI 使用 Python 3.13；Node 24.14.1 / npm 11.11.0；AI 全量测试使用本机已有 `E:\miniconda3\envs\purrwatch\python.exe`（含 PyTorch/Ultralytics/OpenCV/Paho）。后端测试全部使用 `%TEMP%` 下独立临时数据库/存储路径，未触碰真实/已有本地数据库。

| 检查 | 实际结果 |
|---|---|
| `python -m ruff check .`（Ruff 0.9.6） | **All checks passed** |
| `python -m ruff format --check .` | **141 files already formatted** |
| `python -m pre_commit run --all-files`（pre-commit 4.7.0） | **11 项全部通过**（trim trailing whitespace、end of files、yaml、json、merge conflict、large files、no-commit-to-branch、ruff、ruff-format、frontend eslint、frontend prettier） |
| Backend pytest（`pytest -c backend/pytest.ini backend/tests -q`，独立临时 DB） | **110 passed**，1 warning（含 `test_ai_identity_auto.py`、`test_event_fusion.py`、`test_roi_notify.py`、`test_realtime_tracking.py` 等 main 既有测试） |
| 真实 MQTT 测试（`backend/tests/test_p1_mqtt.py`，真实本地 amqtt Broker + FastAPI TestClient + AI EdgeAdapter 子进程） | **1 passed**（独立临时 DB；修复种子事件基线过滤后稳定通过；在 Backend 全量中同样通过，无 skipped） |
| Frontend `npm ci` / `npm run lint` / `npm run format:check` / `npm test` / `npm run build` | 全部通过；**17 tests passed**；build 10.12 s，仅有 chunk > 500 kB 提示 |
| AI 全量 `pytest -q tests`（含 B1/身份/遮挡/P1 测试） | **414 passed**（新增 1 条 P1 默认身份关闭断言后的结果；原 413 条全部保留） |
| `pytest -q scripts/tests` | 29 passed（含 main #45 摄像头心跳脚本测试） |
| `pytest -q simulator/tests`（无外部 Broker/API） | 46 passed, 13 skipped（main 原版模拟器测试未改） |
| main 功能回归对照 | `ingest.py`、全部既有 backend tests、`frontend/`、`simulator/`、`scripts/camera_heartbeat.py` 与 main 零差异且测试通过 |
| 语义冲突探针 | 见第 4 节（TC1 当前 2 条事件；TC2 当前 2 条事件/2 条告警） |

## 6. 已有验证记录（历史，不虚构）

以下为旧 P1 实机/桌面记录，本轮**未重新连接树莓派/摄像头**，仅原样保留作为历史依据，不代表当前分支已重新验收：

- 桌面真实视频 dry-run（2026-12-27，`test_mini.mp4` 100 帧）：183 检测 / 14 zone / 2 event / 9.0 s（约 11.11 FPS），JSONL 116 行（100 tracking，13 空帧）；格式检查通过；使用模板示例 ROI，不代表行为准确率。详见 `docs/P1_DESKTOP_VALIDATION_2026-12-27.md`。
- 树莓派实机（2026-12-28 用户联调记录：Pi 4 2GB、ARM64 OS、Python 3.13.5、OpenCV 4.10.0、OV5647 CSI 640×480、480×320 RGB565 LCD）：
  - 直接 CSI dry-run：100 帧 / 184 检测 / 14 zone / 3 条 suspected_eating / 49.14 s（约 2.03 FPS）；证明规则链路，不确认进食；
  - RTSP 回读 + Pi AI：100 帧 / 244 检测 / 2 zone / 1 条 suspected_drinking / 54.56 s（约 1.83 FPS）；该饮水事件在 EOS 结束时生成，不能作为真实饮水证据；
  - `GET /api/cameras/cam_bowls/tracking` 曾返回 640×480、3 个检测框、`stale=false`、`cat_id=null`；MediaMTX HLS 可播放，前端能绘制框但部分偏移/缺失；自动心跳与统一采集未完成。
- 以上旧实机结果来自含去称重改动的旧分支联调环境；新分支只撤回后端/前端/模拟器产品范围改动，AI 端运行时文件与旧分支相同，但**仍需在最新 main 环境重新做实机/端到端验收**。

## 7. Known Issues（全部保留，未标记为已解决）

1. 4:3 摄像头 vs 16:9 前端裁剪/坐标映射不匹配；
2. HLS 与实时 MQTT 检测时间戳未同步；
3. 前端检测框偏移/部分漏检原因待验证；
4. 后台初始化示例 ROI 可能误触发疑似进食；
5. 摄像头自动心跳未正式集成（独立脚本临时联调）；**补充：最新 main #45 已合入定时心跳脚本并接入演示启动，但 AI 运行时/视频健康与正式心跳的统一集成仍待验证**；
6. RTSP 推流与 AI 临时视频回传方案待统一采集架构；
7. 后台疑似行为事件入库/ROI 动态下发/断线恢复/长期稳定性未全部验收；
8. 当前不具备正式生产部署条件。

事件归属（第 4 节）：**后续已确认采用行为 A**，AI 默认配置不再重复发布 `feeding`/`zone_intrusion` event，并已补充回归测试；其余上述 Known Issues 仍未解决。

## 8. 待确认事项 / 建议分工

- [x] **Backend 负责人（已确认）**：第 4 节采用行为 A；后端区域+重量融合为进食/饮水/水盆倾倒/禁区事件的唯一来源，AI 默认只发 tracking/zone；`feeding.enabled` 与 `anomalies.zone_intrusion.enabled` 默认 false；相关契约与测试已更新。
- [ ] **组长**：确认 PR #42 收口方式（新分支 `integration/p1-scope-contraction` 推送后是新建替代 Draft PR 还是采用其他非 force-push 流程）；确认旧 PR #17 在 #42 收口后关闭；确认旧非规范提交（`f79e08a`、`7b86d7c`）处理方案（保留历史或从最新 main 重新 squash 成合规提交的新分支/替代 PR，不重写共享历史）。
- [ ] **Frontend**：确认保留 main 现有称重页面/WS 遥测不变；后续在前端单独立项处理 4:3/16:9 坐标映射、HLS/MQTT 同步、ROI 编辑坐标变换（不在本 PR）。
- [ ] **IoT**：确认不修改三节点协议/模拟称重演示；确认 AI 主题与 Broker 网络/认证/保留消息策略；确认摄像头心跳统一接入方式。
- [ ] **AI / Pi**：保持桌面/PyTorch 与 Pi/NCNN 双运行时、ROI 同步、默认身份关闭；在 Backend 确认事件口径后调整 AI 发布策略（若选 A 需提供仅 zone/tracking 模式或开关，并另行提交）；补齐实机长测/采集架构。
- [ ] **纯视觉去称重方案**：已单独整理为 `GPT_REPORTS/P1_VISION_ONLY_DEWEIGHING_PROPOSAL_2026-12-28.md`，待团队讨论后决定是否单独立项/单独 PR，不纳入当前 PR。

## 9. 风险、兼容与回滚

- 当前分支无任何 main 业务逻辑回退；相对 main 仅新增 AI 接入、ROI 兼容接口、测试/CI/文档。若需回滚，因分支尚未推送/合并，可整体放弃该分支；合并后按团队流程使用独立 revert PR，不重写共享历史、不直接修改 main。
- 重复事件（第 4 节）是当前最大未决风险；在确认前不将真实带重量遥测联调视为通过。
- 不提交模型权重、测试视频、数据库、venv/node_modules、密码/Token 或本地环境文件；原始 `purrwatch` 工作区与 B2.0 文件未修改。
