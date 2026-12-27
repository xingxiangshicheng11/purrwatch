# N6-E 仓库结构与清理审查报告

> 执行原则：先审查后处理；对所有清理候选先做引用检查，不因文件名或占用空间直接删除。本报告生成于 N6-E 文档整理与最终回归之前；最终清理结论为**不删除任何已跟踪或未跟踪文件**，保留全部历史报告、其他成员成果与待确认项。

## 1. Git 基线

- 分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`（`docs: 记录 SF1 蜂鸣器实板测试结果`）
- upstream：`origin/feat/guobiru-n4-sensor-integration`（同 SHA）
- ahead/behind：`0/0`
- staged：无
- unstaged（N6-B/N6-C 阶段保留）：
  - `backend/app/mqtt_client.py`
  - `backend/app/services/ingest.py`
  - `frontend/package.json`
  - `frontend/src/App.vue`
  - `frontend/src/api/client.js`
  - `frontend/src/router/index.js`
  - `frontend/src/styles.css`
  - `frontend/src/views/Dashboard.vue`
  - `frontend/src/views/Environment.vue`
- untracked：N6-B/N6-C 新增测试与源码、N6-C/N6-D 截图、N5-G/N5-H/N6-A/B/C/D 报告
- `git diff --check`：`RC=0`
- `origin/main`：`bb0806d`，当前分支 merge-base 为 `6b7ab13`；分支已推送 6 个提交（N4/N5），`origin/main` 另有独立提交未合入本分支；本阶段不执行 merge/rebase/push。

## 2. 仓库目录结构盘点

以下为排除 `.git`、`.venv`、`frontend/node_modules`、`frontend/dist`、`firmware/bearpi-hm-nano2/build`、`__pycache__` 等忽略/本地缓存后的结构：

```text
purrwatch/
├─ .github/
│  ├─ pull_request_template.md
│  └─ workflows/ci.yml
├─ .editorconfig / .env.example / .gitattributes / .gitignore / .pre-commit-config.yaml
├─ CONTRIBUTING.md / README.md / ruff.toml
├─ ai-service/
│  ├─ README.md / requirements-heavy.txt
│  └─ app/{__init__,demo,detector,sources,zones}.py
├─ backend/
│  ├─ Dockerfile / pytest.ini / requirements.txt / requirements-dev.txt
│  ├─ app/{main,config,database,models,schemas,seed,auth,mqtt_client,ws_manager}.py
│  ├─ app/routers/（auth/cameras/sensor_nodes/telemetry/cats/events/activity/recordings/devices/settings/alerts/ws/health）
│  ├─ app/services/（ingest/monitor/activity_manager/auth/cat_refs/device_manager/event_engine/recording_manager/rule_engine/settings_manager/time_utils/tracking）
│  └─ tests/（20 个 pytest 文件）
├─ deploy/
│  ├─ README.md / demo.ps1 / docker-compose.yml
│  ├─ mediamtx/mediamtx.yml
│  ├─ mosquitto/mosquitto.conf
│  └─ nginx/nginx.conf
├─ docs/
│  ├─ contracts/{api,db_schema,mqtt_topics,storage_layout}.md
│  ├─ datasets/{README.md,采集计划.csv,数据索引表.csv}
│  ├─ experiments/（N5/N6 报告与 assets 截图）
│  ├─ hardware/n4-board-validation-report.md
│  ├─ prototype/web-console/（静态设计原型）
│  ├─ presentation-outline.md / test_report_template.md
├─ firmware/
│  ├─ bearpi-hm-nano2/
│  │  ├─ README.md
│  │  ├─ app/purrwatch_node/（采集入口、板型配置、SHT30/BH1750/PIR/SF1/MQTT/Wi-Fi/称重模拟）
│  │  ├─ include/（n5_identity/net/payload/policy/ring、n5h_buzzer_logic）
│  │  ├─ patches/（4 个 SDK ADC 补丁 + README）
│  │  ├─ src/（N5 网络/身份/载荷/队列/策略与蜂鸣器安全逻辑）
│  │  └─ tests/（N4/N5/N5-H 主机 C 测试）
│  └─ esp32-s3-sensor/（早期硬件方案骨架：README、platformio.ini、src/main.cpp）
├─ frontend/
│  ├─ Dockerfile / eslint.config.js / index.html / package.json / package-lock.json / vite.config.js
│  ├─ src/
│  │  ├─ App.vue / main.js / styles.css
│  │  ├─ api/{client.js,session.js}
│  │  ├─ mock/data.js（历史模拟数据，当前无业务引用）
│  │  ├─ router/index.js
│  │  ├─ utils/{format.js,polling.js,sensors.js}
│  │  └─ views/{Login,Dashboard,Environment,Live,Playback,Events,Cats,Devices}.vue
│  └─ tests/{n6c-api.test.js,n6c-sensors.test.js}
├─ scripts/
│  ├─ check_commit_msg.py / check_dataset.py / check_pr_body.py / media_pipeline.py
│  ├─ README-media.md
│  └─ tests/test_media_pipeline.py
├─ simulator/
│  ├─ README.md / README-simulator.md
│  ├─ sensor_sim.py / virtual_devices.py / ai_event_sim.py / verify_mqtt.py
│  ├─ sample_data/{sample_ai_event.json,sample_telemetry.json}
│  └─ tests/（sensor/virtual/e2e/reconnect/subscribe/plan）
└─ storage/（运行目录：clips/recordings/reference_images/snapshots，被 .gitignore 忽略）
```

其他本地忽略目录：`data/`（运行数据库）、`frontend/node_modules/`、`frontend/dist/`、`firmware/bearpi-hm-nano2/build/`、`.venv/`、`.pytest_cache/`、`.ruff_cache/`、各处 `__pycache__/`。

## 3. 目录用途与实际内容

| 目录/文件 | 用途 | 引用/活跃情况 |
|---|---|---|
| `backend/` | FastAPI 后端、SQLite 模型、MQTT 消费、告警/规则、测试 | 活跃；N6-B 修改位于工作区 |
| `frontend/` | Vue3 + Vite 管理端，三节点真实数据/历史/认证 | 活跃；N6-C 修改位于工作区 |
| `firmware/bearpi-hm-nano2/` | 当前实际 BearPi 固件（IA1/IS1/SF1 单板构建、N5 联网、测试） | 活跃；N4/N5-H 实板验证；N6-D 使用正式联网固件 |
| `firmware/esp32-s3-sensor/` | 项目早期 ESP32-S3 骨架 | 历史方案；仍被 firmware README 标注为早期骨架，保留 |
| `docs/contracts/` | REST/MQTT/DB/存储契约 | 活跃；N6-E 更新术语与三节点约定 |
| `docs/experiments/` | N5/N6 实验报告与截图证据 | 历史报告保留；N6-E 新增最终报告 |
| `docs/hardware/` | N4 三块 BearPi 硬件与板级验证报告 | 历史证据保留 |
| `docs/prototype/web-console/` | 早期静态设计原型，不参与构建 | 设计参考保留 |
| `docs/datasets/` | 数据采集规范与 CSV 索引 | 保留 |
| `deploy/` | Mosquitto/MediaMTX/Nginx/Compose 与本地演示脚本 | 活跃；部署说明需同步当前认证/真实数据口径 |
| `scripts/` | 提交/PR/数据检查与 FFmpeg 录像脚本 | 被 CI/文档引用 |
| `simulator/` | MQTT 传感器/虚拟设备/AI 事件模拟器与测试 | 被 README/部署文档引用 |
| `ai-service/` | AI 检测/区域工具与 demo | 保留；重型依赖未安装 |
| `storage/` | 运行录像/片段/参考图目录 | 空目录保留；由存储契约和 backend 创建 |
| 根目录 `.docx`/`.pdf` | 项目立项、分工、实施计划等团队文档 | 历史/团队文档，保留 |
| `.env.example` | 环境变量样例 | 保留；无真实密钥 |
| `.github/`、`.pre-commit-config.yaml` | CI 与本地规范检查 | 活跃 |

## 4. 清理候选审查清单

| 路径 | 当前用途 | 清理理由/风险 | 引用检查 | 处理结果 |
|---|---|---|---|---|
| `frontend/src/mock/data.js` | 早期 Mock 演示数据 | 当前无业务引用，但属于原有团队遗留演示资源；删除可能影响后续演示参考 | `frontend/src`、`frontend/tests` 无导入；仅历史报告提及 | **保留**并标注为未引用遗留 Mock；不在正式数据路径使用 |
| `firmware/esp32-s3-sensor/` | 早期 ESP32-S3 硬件骨架 | 已被 BearPi 方案替代，但为项目历史方案 | `firmware/bearpi-hm-nano2/README.md` 与根 README 提及 | **保留** |
| `docs/prototype/web-console/` | 静态管理端设计原型 | `frontend/` 已实现正式应用，但原型仍为设计依据/验收参考 | `docs/prototype/web-console/README.md` 自述独立参考 | **保留** |
| 根目录 `.docx` / `.pdf` | 立项书、模板、分工、实施计划 | 与当前代码无直接引用，但属于团队项目文档；无明确重复判定 | 根 README 目录说明提及现有项目文档 | **保留** |
| `docs/experiments/n5-*`、`n6-a/b/c/d` | 历史实验与交付报告 | 禁止删除历史实验报告；不得覆盖未审阅成果 | 报告互引/证据索引 | **保留** |
| `storage/clips` 等空目录 | 运行时生成的存储目录 | 空目录但由存储契约/代码使用，不是无用占位 | `docs/contracts/storage_layout.md`、backend 初始化 | **保留** |
| `.pytest_cache`、`.ruff_cache`、`.venv`、`data/`、`node_modules`、`dist`、`firmware/build`、`__pycache__` | 本地环境/缓存/运行产物 | 已被 `.gitignore` 忽略，不属于仓库跟踪内容 | `.gitignore` | **保留（未跟踪，不纳入交付）** |
| `firmware/bearpi-hm-nano2/build/n4f/新建文件夹*` | 本地构建空目录 | 位于忽略的 `build/`，不是仓库内容 | `.gitignore` | **保留（未跟踪）** |
| `.gitkeep` | 无 | 未发现 `.gitkeep` 文件 | `find . -name .gitkeep` | **不适用** |
| `deploy/local/`、`docker-compose.override.yml`、`firmware/.../purrwatch_config.h` | 本阶段未在仓库中发现 | 任务要求禁止修改/删除，实际不存在 | `find`/`git ls-files` | **不适用，未创建/未触碰** |

### 清理结论

- **删除文件数：0；删除目录数：0；目录结构无变化。**
- 未发现可无风险删除的空目录/占位文件/重复报告；所有候选均保留并在上表记录理由。
- N6-E 只进行文档/术语/最小文字修正、前端术语/单位统一（`lux`、状态码、`SIMULATED`）与报告生成；不删除历史证据、不清理数据库、不触碰运行目录。

## 5. 审查发现的问题清单（后续阶段处理）

1. 根 `README.md` 仍描述“框架骨架/Mock fallback/仅 env-01 已实现/其他扩展板未实现”，与 N5/N6 实际三节点真实数据、登录认证和前端实现不一致。
2. `deploy/README.md` 存在硬编码历史路径 `D:\cat\purrwatch`、旧版本号、“前端默认请求 8000/Mock”等过时表述。
3. 契约文档 `mqtt_topics.md`、`api.md`、`db_schema.md`、`storage_layout.md` 部分仍以 ESP32/通用旧节点为主，缺少 N6-B 的 Topic/payload 身份校验、字段白名单、三节点查询/422/404、SF1 未标定声明与 `smoke_alarm` 兼容边界。
4. 固件 README 顶部仍写“蜂鸣器尚未进行实物响声测试”，与 N5-H 已验证“单次约 500ms、自动关闭、第二次 `START_FAILED`”不一致；历史阶段记录保留但当前状态需统一。
5. 前端 IA1 光照单位显示为 `lx`，需统一为 `lux`；模拟重量提示可补充 `SIMULATED` 标识；在线/离线/旧数据/错误状态需进一步明确 `REAL`/`STALE` 语义。
6. 安全配置：`.env.example` 与 `backend/app/config.py` 存在默认开发 `PURRWATCH_SECRET_KEY`；生产/演示部署必须显式配置随机密钥（不提交真实密钥）。未发现提交的真实密码/Token/私钥。
7. 前端仍有未引用 Vant 全局注册/样式（`main.js`）和未引用 `mock/data.js`；N6-C 报告已记录其他旧页面网络异常 UI 尚未统一，保留为清理/后续项。
8. 分支基于旧 main，`origin/main` 已包含更多独立提交；PR 前需要在用户授权下同步/rebase 并解决潜在冲突。

> 本审查报告作为 N6-E 最终交付报告的前置依据；后续文档修改和最终回归结果见 `docs/experiments/n6-e-final-delivery-report.md`。
