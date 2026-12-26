# PurrWatch N6-F：Git 同步前审查与 PR 集成准备报告

> 本阶段严格只读：未执行 `git fetch/pull/rebase/merge/cherry-pick/reset/stash/clean/checkout/switch/add/commit/push`，未修改、删除、覆盖任何既有项目文件，未创建 PR。本报告为唯一新增文件。

## 1. 当前 Git 基线

| 项目 | 值 |
|---|---|
| 当前分支 | `feat/guobiru-n4-sensor-integration` |
| HEAD 完整 SHA | `1f47584b648178ff573ff70cee8785806f9d8e99` |
| HEAD 说明 | `docs: 记录 SF1 蜂鸣器实板测试结果` |
| HEAD 作者/时间 | `R7141` / `2026-12-26T15:17:41+08:00` |
| upstream | `origin/feat/guobiru-n4-sensor-integration` = `1f47584b648178ff573ff70cee8785806f9d8e99` |
| 相对 upstream ahead/behind | `0 / 0` |
| `origin/main` 完整 SHA | `bb0806d4d0314057bc7e0d98e16a73fb7a1d40ff` |
| `origin/main` 说明 | `feat(frontend): 完成前端真实接口联调、自适应与异常场景验收 (#37)` |
| 相对 `origin/main` ahead/behind | **ahead 6 / behind 32** |
| 共同祖先（merge-base） | `6b7ab137d79bfdb5e378e02e35a2ef23e21ed3eb`（`feat(backend): 接入烟感异常告警与回放自动标记 (#30)`） |
| 远程 | `origin https://github.com/xingxiangshicheng11/purrwatch.git` |
| 本地 `main` | `7fedd20`（落后 `origin/main` 6 个提交，不能作为 PR 比较基准；应以 `origin/main` 为准） |
| staged | 无 |
| `git diff --check` | `RC=0` |

最近 20 条提交（HEAD 视角）：

```text
1f47584 2026-12-26T15:17:41+08:00 R7141 docs: 记录 SF1 蜂鸣器实板测试结果
612d3c6 2026-12-26T15:17:31+08:00 R7141 test(firmware): 添加 SF1 蜂鸣器安全测试
02e0424 2026-12-25T17:26:15+08:00 R7141 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b 2026-12-25T17:26:15+08:00 R7141 docs: 补充 N5 多板型网络交付文档
c20b9d5 2026-12-25T17:26:15+08:00 R7141 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c 2026-12-25T11:03:03+08:00 R7141 feat(firmware): 完成 N4 多板型传感器集成
6b7ab13 2026-12-25T09:00:54+08:00 xingxiangshicheng11 feat(backend): 接入烟感异常告警与回放自动标记 (#30)
69da78e 2026-12-25T09:00:11+08:00 R7141 Merge pull request #24 from xingxiangshicheng11/feat/guobiru-is1-sensors
070fb33 2026-12-25T08:59:03+08:00 兴香石城11 feat(backend): 接入烟感异常告警与回放自动标记
9ab3234 2026-12-24T22:44:05+08:00 xingxiangshicheng11 feat(backend): 第一版范围调整为只识别猫 (#28)
27a7ced 2026-12-24T22:42:17+08:00 兴香石城11 feat(backend): 第一版范围调整为只识别猫
10fbe9b 2026-12-24T22:37:22+08:00 xingxiangshicheng11 feat(backend): 增加多猫共享事件与消息幂等处理 (#27)
41de5af 2026-12-24T19:30:59+08:00 兴香石城11 feat(backend): 增加多猫共享事件与消息幂等处理
27750e2 2026-12-24T19:08:29+08:00 xingxiangshicheng11 feat(backend): 完善设备配置、手动控制优先与自动规则指标 (#26)
44604e8 2026-12-24T19:04:22+08:00 兴香石城11 feat(backend): 完善设备配置、手动控制优先与自动规则指标
63a0236 2026-12-24T19:01:12+08:00 xingxiangshicheng11 feat(backend): 增加多用户注册登录与数据隔离 (#25)
3c61eab 2026-12-24T18:37:21+08:00 兴香石城11 feat(backend): 增加多用户注册登录与数据隔离
fde41e8 2026-12-24T17:16:35+08:00 xingxiangshicheng11 fix(backend): 修复场景走查发现的事件告警活动与控制缺陷 (#23)
65de9fe 2026-12-24T17:08:30+08:00 R7141 docs(embedded): 修正 N3-S1 补丁 SHA 记录
e2440d4 2026-12-24T17:03:59+08:00 R7141 feat(embedded): 完成 E53-SF1 ADC 采集功能
```

---

## 2. 工作区状态

### 2.1 当前实际状态（不能假定与 N6-E 报告生成时一致）

- 工作区**不干净**。
- staged：无。
- unstaged（`git diff --name-status`）：
  - `M` `.env.example`
  - `M` `README.md`
  - `M` `backend/app/mqtt_client.py`
  - `M` `backend/app/services/ingest.py`
  - `M` `deploy/README.md`
  - `M` `docs/contracts/api.md`
  - `M` `docs/contracts/db_schema.md`
  - `M` `docs/contracts/mqtt_topics.md`
  - `M` `docs/contracts/storage_layout.md`
  - `M` `docs/presentation-outline.md`
  - `M` `docs/test_report_template.md`
  - `M` `firmware/bearpi-hm-nano2/README.md`
  - **`D` `firmware/esp32-s3-sensor/README.md`（N6-E 报告生成后新出现的删除，未提交、未还原）**
  - **`D` `firmware/esp32-s3-sensor/platformio.ini`（同上）**
  - **`D` `firmware/esp32-s3-sensor/src/main.cpp`（同上）**
  - `M` `frontend/package.json`
  - `M` `frontend/src/App.vue`
  - `M` `frontend/src/api/client.js`
  - `M` `frontend/src/router/index.js`
  - `M` `frontend/src/styles.css`
  - `M` `frontend/src/views/Dashboard.vue`
  - `M` `frontend/src/views/Environment.vue`
  - `M` `simulator/README.md`
  - `M` `simulator/tests/test_plan.md`
- untracked（全部为 N6-B/C/D/E 新增测试、源码、报告与截图，均需保护）：
  - `backend/tests/test_n6_sensor_pipeline.py`
  - `frontend/src/api/session.js`、`frontend/src/utils/polling.js`、`frontend/src/utils/sensors.js`、`frontend/src/views/Login.vue`、`frontend/tests/n6c-api.test.js`、`frontend/tests/n6c-sensors.test.js`
  - `docs/experiments/n5-g-git-delivery-report.md`、`n5-h-git-delivery-report.md`、`n6-a-integration-audit-report.md`、`n6-b-backend-validation-report.md`、`n6-c-frontend-integration-report.md`、`n6-d-integration-recovery-report.md`、`n6-e-repository-structure-audit.md`、`n6-e-pr-body-draft.md`、`n6-e-final-delivery-report.md`
  - `docs/experiments/assets/n6-c-dashboard.png`、`n6-c-history-smoke.png`、`n6-d-backend-error.png`、`n6-d-dashboard-online.png`、`n6-d-env-offline.png`、`n6-d-history-smoke-online.png`、`n6-d-smoke-offline.png`、`n6-e-dashboard-status.png`
- 补充：`git status --short` 还显示 `M frontend/src/main.js`、`M frontend/src/utils/format.js`（属于 stat/行尾缓存噪音）；`git diff --quiet -- <file>` 返回 0，实际内容与 HEAD 无差异，无文本 diff，不属于本阶段修改。

### 2.2 工作区差异重点

1. **N6-B 后端修复仍在工作区**：`backend/app/mqtt_client.py`、`backend/app/services/ingest.py`、`backend/tests/test_n6_sensor_pipeline.py`。
2. **N6-C 前端真实接入仍在工作区**：`frontend/src/api/client.js`、`App.vue`、`router/index.js`、`styles.css`、`Dashboard.vue`、`Environment.vue`、`package.json`，新增 `session.js`、`polling.js`、`sensors.js`、`Login.vue`、前端测试。
3. **N6-E 文档/契约/README 统一仍在工作区**：`README.md`、`deploy/README.md`、`docs/contracts/{api,db_schema,mqtt_topics,storage_layout}.md`、`docs/presentation-outline.md`、`docs/test_report_template.md`、`firmware/bearpi-hm-nano2/README.md`、`simulator/README.md`、`simulator/tests/test_plan.md`、`.env.example`。
4. **未提交的其他成员成果**：工作区另有 **3 个 `firmware/esp32-s3-sensor/` 文件被 unstaged 删除**，N6-E 报告/审计当时明确记录该目录保留且 N6-E 未删除任何文件；本次 N6-F 未执行任何删除/恢复操作，无法判断该删除是用户后续清理还是误操作，**必须由用户确认后才能决定保留删除或恢复**。其余未提交文件均为本分支 N6 阶段成果。
5. N6-E 报告/证据全部保留，无覆盖。

---

## 3. 上游 `origin/main` 独有的 32 个提交清单

比较范围：`6b7ab13..origin/main`（本地已有 `origin/main` 引用，未 fetch）。32 个提交中 24 个普通提交、8 个合并/合并分支提交；作者分布：`pan-522401` 18、`er202-dot` 8、`xingxiangshicheng11` 5、`兴香石城11` 1。

| # | SHA | 作者 | 时间 | 类型/提交说明 | 主要文件与功能 | N4–N6 关系/覆盖风险 |
|---:|---|---|---|---|---|---|
| 1 | `2d66fed` | pan-522401 | 2026-12-24 23:39 | `feat(frontend)` 细化 Web 管理端原型回放/告警/设备交互 | `docs/prototype/web-console/*`（5 文件） | 无直接 N4–N6 文件重叠；LOW |
| 2 | `8983bd2` | pan-522401 | 2026-12-25 00:12 | `feat(frontend)` 原型设备规则/操作限制 | `docs/prototype/web-console/*`（5 文件） | 无直接重叠；LOW |
| 3 | `a1ad410` | pan-522401 | 2026-12-25 00:36 | `feat(frontend)` 原型历史/活动/猫档案 | `docs/prototype/web-console/*`（5 文件） | 无直接重叠；LOW |
| 4 | `d9dc715` | pan-522401 | 2026-12-25 08:59 | `fix(frontend)` 原型告警标签位置 | `docs/prototype/web-console/*`（3 文件） | 无直接重叠；LOW |
| 5 | `b998e84` | er202-dot | 2026-12-25 09:53 | `test(simulator)` E2E 登录鉴权/烟感/跟踪/幂等 | `simulator/ai_event_sim.py`、`simulator/tests/{helpers_api,test_e2e_mqtt}.py` | 不重叠 feature 文件；LOW（合并后需跑 simulator 测试） |
| 6 | `bec400a` | er202-dot | 2026-12-25 09:53 | `feat(scripts)` 真板 MQTT 上报探针 | 新增 `scripts/sensor_probe.py` | 无重叠；LOW |
| 7 | `1fab3a6` | er202-dot | 2026-12-25 10:02 | `feat(scripts)` 录像分段接口入库/丢空壳尾段 | `scripts/media_pipeline.py`、`simulator/tests/test_e2e_mqtt.py` | 无重叠；LOW |
| 8 | `04a2736` | er202-dot | 2026-12-25 10:11 | `feat(scripts)` 录像质量检查 `check` | `scripts/media_pipeline.py`、`scripts/tests/test_media_pipeline.py` | 无重叠；LOW |
| 9 | `351bb48` | er202-dot | 2026-12-25 10:17 | `feat(deploy)` MediaMTX 路径与 HLS 说明 | `deploy/README.md`、`deploy/mediamtx/mediamtx.yml` | **与 N6-E 工作区 `deploy/README.md` 全文件重写重叠**；HIGH（文档冲突，保留 main 的 MediaMTX 说明并合并） |
| 10 | `9716914` | pan-522401 | 2026-12-25 10:21 | `fix(backend)` 修复默认设置重复插入启动失败 | `backend/app/services/settings_manager.py` | 不重叠 N6-B 文件（`mqtt_client`/`ingest`）；行为相关，LOW/MEDIUM（合并后回归后端） |
| 11 | `14546c1` | pan-522401 | 2026-12-25 10:23 | `feat(frontend)` 用原型重建 Web 前端并接入登录 | 19 文件：删除 `styles.css`、`Dashboard.vue`、6 个旧视图；新增 `Console.vue`、`prototype/*`、`Login.vue`；改 `App/router/api/main` | **与 N6-C 前端工作区正面架构冲突（删改旧 Dashboard/styles、add/add Login）**；CRITICAL/HIGH |
| 12 | `3932a61` | er202-dot | 2026-12-25 10:27 | `feat(scripts)` cleanup 保留天数读后台设置 | `scripts/media_pipeline.py` | 无重叠；LOW |
| 13 | `e7beffe` | pan-522401 | 2026-12-25 10:28 | `feat(frontend)` 原型登录/退出 | `docs/prototype/web-console/*`（4 文件） | 无直接 feature 文件；LOW |
| 14 | `47ce97b` | pan-522401 | 2026-12-25 10:39 | `feat(frontend)` 重做登录页并接入后端换 token | `backend/app/config.py`（CORS +5174/5402）、`docs/prototype/web-console/*`、`frontend/src/views/Login.vue` | 与 N6-C `Login.vue` add/add；HIGH（Login）；config 不重叠 feature 修改 |
| 15 | `21db6a4` | pan-522401 | 2026-12-25 10:48 | `feat(frontend)` 浅色插画登录页、保留真实登录 | `frontend/src/views/Login.vue`、`frontend/src/api/client.js`、`docs/prototype/web-console/*` | 与 N6-C `Login.vue`/`api/client.js` 重叠；HIGH |
| 16 | `67ffb63` | er202-dot | 2026-12-25 10:58 | `feat(deploy)` 演示脚本自动取 token/拉起 HLS | `deploy/README.md`、`deploy/demo.ps1` | `deploy/README.md` 冲突；HIGH（文档）/ LOW（脚本） |
| 17 | `9fac37b` | er202-dot | 2026-12-25 11:01 | `feat(deploy)` 局域网接入/校时自检/一键配置 | `deploy/README.md`、`deploy/mosquitto/mosquitto.conf`、新增 `deploy/net-setup.ps1`、`scripts/net_check.py`、`scripts/tests/test_net_check.py` | `deploy/README.md` 冲突（HIGH）；其余 ONLY_MAIN；mosquitto 配置变化需合并后验证 |
| 18 | `67b812c` | pan-522401 | 2026-12-25 11:03 | `feat(frontend)` 原型页面业务数据读真实接口 | `docs/prototype/web-console/*`、`frontend/src/prototype/*` | 无直接 feature 文件；属于新前端基础，**MEDIUM（集成架构依赖）** |
| 19 | `0f21ff4` | pan-522401 | 2026-12-25 11:34 | `Merge branch 'main' into feat/panliping-prototype-v2`（2 parents） | 相对第一父节点 32 文件（含 prototype、旧 firmware/docs 等历史合并）；相对 base 的 `origin/main` 净 firmware 变化为空 | merge commit；不直接冲突 N4–N6；LOW/INFO，但需保留主分支历史 |
| 20 | `68988ec` | xingxiangshicheng11 | 2026-12-25 14:47 | `feat(integration)` 补录像检查/入库、真板探针、E2E 鉴权与 MediaMTX (#32)（merge PR） | 13 文件：`deploy/README.md`、`deploy/demo.ps1`、`deploy/mediamtx/mediamtx.yml`、`deploy/mosquitto/mosquitto.conf`、`deploy/net-setup.ps1`、`scripts/*`、`simulator/*` | `deploy/README.md` 与 N6-E 重叠 HIGH；其余 ONLY_MAIN；不触碰 N6-B `mqtt_client/ingest` |
| 21 | `19554f7` | xingxiangshicheng11 | 2026-12-25 14:47 | `feat(frontend)` 用管理端原型重建 Web 前端并接真实数据 (#29)（merge PR） | 26 文件：删除旧 `style/Dashboard/Cats/Devices/Events/Live/Playback`，新增 `Console.vue`/`prototype/*`/`Login.vue`，改 `App/router/api` | **与 N6-C 前端冲突核心提交**（删改旧页面、add/add Login、API/router 重构）；CRITICAL/HIGH |
| 22 | `dbbfc28` | pan-522401 | 2026-12-25 15:09 | `feat(frontend)` 写操作落后端、界面按契约收敛 | `frontend/src/api/client.js`、`prototype/*`、`Console.vue`、`docs/prototype/*` | `api/client.js` 与 N6-C 重叠；HIGH（前端 API 认证/接口集合需合并） |
| 23 | `65923f2` | pan-522401 | 2026-12-25 15:11 | `Merge remote-tracking branch 'origin/main' into feat/panliping-prototype-v2`（2 parents） | 相对第一父节点 13 文件（deploy/scripts/simulator 等 main 侧改动） | merge commit；无额外 N4–N6 直接覆盖；`deploy/README.md` 间接重叠；INFO/LOW |
| 24 | `6ad2f46` | xingxiangshicheng11 | 2026-12-25 15:17 | `feat(frontend)` 写操作落后端并按契约收敛猫归因 (#33)（merge PR） | `docs/prototype/*`、`frontend/src/api/client.js`(+8)、`prototype/console.js/css/shell`、`Console.vue` | `api/client.js` 与 N6-C 重叠；HIGH/MEDIUM（前端架构/API）；不覆盖 N6-B |
| 25 | `b6cca0c` | 兴香石城11 | 2026-12-25 16:25 | `feat(backend)` 补齐参考图接口、操作限制统计、修改密码 | `backend/app/routers/{auth,cats,devices}.py`、`schemas.py`、`services/device_manager.py`、3 个新测试、`docs/contracts/api.md`、`mqtt_topics.md`、`console.js` | 不重叠 N6-B 后端文件；`api.md`/`mqtt_topics.md` 与 N6-E 文档重叠 MEDIUM/HIGH；保留 main 新后端功能 |
| 26 | `7fedd20` | xingxiangshicheng11 | 2026-12-25 16:27 | `feat(backend)` 补齐参考图/限制/改密码 (#34)（merge PR） | 11 文件：同 b6cca0c 净变更（auth/cats/devices/schemas/device_manager、3 测试、api/mqtt、console） | 同上：后端无文件冲突、契约与 N6-E 重叠；MEDIUM/HIGH 文档 |
| 27 | `825bcb7` | pan-522401 | 2026-12-25 16:43 | `feat(backend)` 增加猫参考图文件读取接口 | `backend/app/routers/cats.py`、`backend/tests/test_reference_images.py`、`docs/contracts/api.md` | 后端 ONLY_MAIN；`api.md` 与 N6-E 重叠 MEDIUM/HIGH；合并后 N6-C 前端如需参考图可复用 |
| 28 | `3d1edd5` | pan-522401 | 2026-12-25 16:45 | `feat(frontend)` 打通真实接口、自适应与异常场景 | 25 文件：`README.md`、`deploy/README.md`、`deploy/nginx/nginx.conf`、新增 `docs/frontend-guide.md`、`docs/screenshots/*`、prototype、`frontend/src/{api/client,prototype/*,views/Console.vue,views/Login.vue}`、`vite.config.js` | **与 N6-C 前端、N6-E README/deploy 文档大面积重叠**；CRITICAL/HIGH；必须保留 main 的前端交互/截图/指南 |
| 29 | `8c7cb83` | pan-522401 | 2026-12-25 17:01 | `fix(frontend)` 修复侧栏滚动吸附并合并回放统计/事件折叠 | `docs/prototype/*`、`frontend/src/prototype/{console.css,console.js}` | 不触碰 feature 文件，但属于 main 新前端核心；MEDIUM（架构整合依赖） |
| 30 | `4b33aa0` | pan-522401 | 2026-12-25 17:06 | `chore(frontend)` 同步 main 的参考图/限制/改密码接口（merge） | 12 文件：backend auth/cats/devices/schemas/device_manager/3 测试、docs/contracts api/mqtt、frontend-guide、console.js | 后端 main-only；docs 契约与 N6-E 重叠；MEDIUM/HIGH 文档；merge commit |
| 31 | `1e9729c` | pan-522401 | 2026-12-25 17:12 | `docs: 清理文档中的人员姓名并改为模块称谓` | `docs/datasets/README.md`、`docs/frontend-guide.md`、`scripts/check_dataset.py`、`scripts/sensor_probe.py` | ONLY_MAIN，无冲突；LOW |
| 32 | `bb0806d` | xingxiangshicheng11 | 2026-12-26 14:43 | `feat(frontend)` 完成前端真实接口联调/自适应/异常场景验收 (#37)（merge PR） | 28 文件：`docs/screenshots/*`、`frontend/src/{api/client,prototype/console.css/console.js/shell.js,views/Console.vue,views/Login.vue,vite.config.js}`、`scripts/check_dataset.py`、`scripts/sensor_probe.py` | **最终 main 前端版本**；与 N6-C 的 `api/client`/`Login`/旧视图直接冲突（前端架构完全不同）；CRITICAL/HIGH |

补充：32 个提交中 30 个标题符合 Conventional Commits 规范；`0f21ff4`、`65923f2` 为普通 merge 提交（非 Conventional），其余 PR 合并提交采用 `feat/... (#编号)` 形式。未执行历史重写，不建议改动 main 历史。

---

## 4. 当前分支独有的 6 个提交清单

均位于 `origin/feat/guobiru-n4-sensor-integration`（已推送，未在 `origin/main` 中吸收）。

| # | SHA | 说明 | 修改文件 | 功能归属 | 已推送 | N5/N6 关键成果 | 与 main 是否重复/吸收 | 冲突风险 |
|---:|---|---|---|---|---|---|---|---|
| 1 | `8bd401c` | `feat(firmware): 完成 N4 多板型传感器集成` | 12 文件：`firmware/bearpi-hm-nano2/app/purrwatch_node/{BUILD.gn,e53_sf1.*,n1_env_main.c,n4_board_config.h,sensor_frame.*,weight_sim.*}`、`tests/test_n4_modules.c`、`firmware README`、`docs/hardware/n4-board-validation-report.md` | N4 多板型采集/软件模拟称重/硬件报告 | 是 | N4 核心成果 | **未吸收**（main 无 `base..origin/main -- firmware` 变更，也没有 N4 文件变更） | 无 main 文件重叠；LOW |
| 2 | `c20b9d5` | `feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持` | 17 文件：`firmware/.../{BUILD.gn,n1_env_main.c,n4_board_config.h,pw_net.c}`、`include/n5_{identity,net,payload,policy,ring}.h`、`src/n5_*.c`、`tests/test_n5_{board_identity,modules,policy}.c` | N5 Wi-Fi/SNTP/MQTT/Ring/Payload/Identity | 是 | N5 核心成果 | **未吸收**（main 无 N4/N5 固件差异） | 无 main 重叠；LOW |
| 3 | `1b8812b` | `docs: 补充 N5 多板型网络交付文档` | `docs/contracts/mqtt_topics.md`（N5 节点约定）、`firmware README`、`purrwatch_config.example.h`、5 个 N5 实验报告 | N5 协议/文档/交付证据 | 是 | N5 文档核心成果 | **未吸收**（main 无 N5 报告；`mqtt_topics.md` main 仅改 ROI 段落，不含本分支 N5 开头补充） | 同一 docs 文件不同区域；MEDIUM（`mqtt_topics.md` 合并需人工核对） |
| 4 | `02e0424` | `test(backend): 覆盖 N5 MQTT 协议边界` | 新增 `backend/tests/test_n5_backend_protocol.py` | N5 后端协议边界测试 | 是 | N5 后端测试 | **未吸收**（main 无该文件） | 无冲突；LOW |
| 5 | `612d3c6` | `test(firmware): 添加 SF1 蜂鸣器安全测试` | 7 文件：`BUILD.gn`、`n1_env_main.c`、`n5h_buzzer_test.{c,h}`、`n5h_buzzer_logic.{h,c}`、`test_n5h_buzzer.c` | N5-H 蜂鸣器安全测试模式/逻辑 | 是 | N5-H 核心成果 | **未吸收** | 无 main 重叠；LOW |
| 6 | `1f47584` | `docs: 记录 SF1 蜂鸣器实板测试结果` | 新增 `docs/experiments/n5-h-buzzer-validation-report.md` | N5-H 实板证据与限制 | 是 | N5-H 验收记录 | **未吸收**（main 无该报告） | 无冲突；LOW |

结论：6 个功能分支提交均有效、均未被 main 吸收或重复；不要重做/重写这些已推送提交。N6-B/C/E 改动目前仍在工作区（未形成提交），PR 前需纳入提交范围。

---

## 5. 文件变化分类

### 5.1 已提交范围（`merge-base 6b7ab13 ↔ HEAD 1f47584` vs `origin/main bb0806d`）

统计：`ONLY_MAIN=64`、`ONLY_FEATURE=38`、`BOTH_CHANGED=1`、`ADDED_BOTH=0`、`DELETE_MODIFY=0`、`RENAME_CONFLICT=0`（main 未删改 feature 独有固件/文档文件）。

#### ONLY_MAIN（64 个，main 独有）

```text
M docs/prototype/web-console/改造说明.md
M README.md
M backend/app/config.py
M backend/app/routers/auth.py
M backend/app/routers/cats.py
M backend/app/routers/devices.py
M backend/app/schemas.py
M backend/app/services/device_manager.py
M backend/app/services/settings_manager.py
A backend/tests/test_auth_password.py
A backend/tests/test_device_limits_used_today.py
A backend/tests/test_reference_images.py
M deploy/README.md
M deploy/demo.ps1
M deploy/mediamtx/mediamtx.yml
M deploy/mosquitto/mosquitto.conf
A deploy/net-setup.ps1
M deploy/nginx/nginx.conf
M docs/contracts/api.md
M docs/datasets/README.md
A docs/frontend-guide.md
M docs/prototype/web-console/README.md
M docs/prototype/web-console/app.js
M docs/prototype/web-console/index.html
A docs/prototype/web-console/login.html
M docs/prototype/web-console/styles.css
A docs/screenshots/01-login.png
A docs/screenshots/02-home.png
A docs/screenshots/03-live.png
A docs/screenshots/04-replay.png
A docs/screenshots/05-alerts.png
A docs/screenshots/06-history.png
A docs/screenshots/07-cats.png
A docs/screenshots/08-env.png
A docs/screenshots/09-devices.png
A docs/screenshots/10-settings.png
M frontend/.prettierignore
M frontend/index.html
M frontend/src/App.vue
M frontend/src/api/client.js
M frontend/src/main.js
A frontend/src/prototype/console.css
A frontend/src/prototype/console.js
A frontend/src/prototype/shell.js
M frontend/src/router/index.js
D frontend/src/styles.css
D frontend/src/views/Cats.vue
A frontend/src/views/Console.vue
D frontend/src/views/Dashboard.vue
D frontend/src/views/Devices.vue
D frontend/src/views/Events.vue
D frontend/src/views/Live.vue
A frontend/src/views/Login.vue
D frontend/src/views/Playback.vue
M frontend/vite.config.js
M scripts/check_dataset.py
M scripts/media_pipeline.py
A scripts/net_check.py
A scripts/sensor_probe.py
M scripts/tests/test_media_pipeline.py
A scripts/tests/test_net_check.py
M simulator/ai_event_sim.py
A simulator/tests/helpers_api.py
M simulator/tests/test_e2e_mqtt.py
```

#### ONLY_FEATURE（38 个，已提交分支独有）

```text
A backend/tests/test_n5_backend_protocol.py
A docs/experiments/n5-backend-protocol-audit.md
A docs/experiments/n5-ef-final-report.md
A docs/experiments/n5-evidence-index.md
A docs/experiments/n5-h-buzzer-validation-report.md
A docs/experiments/n5-network-delivery.md
A docs/hardware/n4-board-validation-report.md
M firmware/bearpi-hm-nano2/README.md
M firmware/bearpi-hm-nano2/app/purrwatch_node/BUILD.gn
M firmware/bearpi-hm-nano2/app/purrwatch_node/e53_sf1.c
M firmware/bearpi-hm-nano2/app/purrwatch_node/e53_sf1.h
M firmware/bearpi-hm-nano2/app/purrwatch_node/n1_env_main.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/n4_board_config.h
A firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/n5h_buzzer_test.h
M firmware/bearpi-hm-nano2/app/purrwatch_node/purrwatch_config.example.h
M firmware/bearpi-hm-nano2/app/purrwatch_node/pw_net.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/sensor_frame.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/sensor_frame.h
A firmware/bearpi-hm-nano2/app/purrwatch_node/weight_sim.c
A firmware/bearpi-hm-nano2/app/purrwatch_node/weight_sim.h
A firmware/bearpi-hm-nano2/include/n5_identity.h
A firmware/bearpi-hm-nano2/include/n5_net.h
A firmware/bearpi-hm-nano2/include/n5_payload.h
A firmware/bearpi-hm-nano2/include/n5_policy.h
A firmware/bearpi-hm-nano2/include/n5_ring.h
A firmware/bearpi-hm-nano2/include/n5h_buzzer_logic.h
A firmware/bearpi-hm-nano2/src/n5_identity.c
A firmware/bearpi-hm-nano2/src/n5_net.c
A firmware/bearpi-hm-nano2/src/n5_payload.c
A firmware/bearpi-hm-nano2/src/n5_policy.c
A firmware/bearpi-hm-nano2/src/n5_ring.c
A firmware/bearpi-hm-nano2/src/n5h_buzzer_logic.c
A firmware/bearpi-hm-nano2/tests/test_n4_modules.c
A firmware/bearpi-hm-nano2/tests/test_n5_board_identity.c
A firmware/bearpi-hm-nano2/tests/test_n5_modules.c
A firmware/bearpi-hm-nano2/tests/test_n5_policy.c
A firmware/bearpi-hm-nano2/tests/test_n5h_buzzer.c
```

#### BOTH_CHANGED（1 个，已提交层）

- `docs/contracts/mqtt_topics.md`：feature `1b8812b` 在文件开头增加 N5 三节点字段/Topic 约定；main 在文件中部 ROI 示例处修改 `forbidden` 多矩形说明（`base..main` 仅 4 行变更）。不同区域，**合并预计可保留两者，风险 MEDIUM**（同文件需人工确认）。

### 5.2 结合当前未提交 N6-B/C/E 工作区后的分类

当前工作区改动/未跟踪文件与 main 重叠情况：

| 分类（工作区相对 main） | 文件 |
|---|---|
| **BOTH_CHANGED（modify/modify，7）** | `README.md`、`deploy/README.md`、`docs/contracts/api.md`、`docs/contracts/mqtt_topics.md`、`frontend/src/App.vue`、`frontend/src/api/client.js`、`frontend/src/router/index.js` |
| **DELETE_MODIFY（main 删除、feature 修改，2）** | `frontend/src/styles.css`、`frontend/src/views/Dashboard.vue` |
| **ADDED_BOTH（add/add，1）** | `frontend/src/views/Login.vue`（main 已跟踪新增；feature 未跟踪新增） |
| **ONLY_FEATURE / feature 修改且 main 未改（15+）** | `.env.example`、`backend/app/mqtt_client.py`、`backend/app/services/ingest.py`、`backend/tests/test_n6_sensor_pipeline.py`、`docs/contracts/db_schema.md`、`docs/contracts/storage_layout.md`、`docs/presentation-outline.md`、`docs/test_report_template.md`、`firmware/bearpi-hm-nano2/README.md`、`frontend/package.json`、`frontend/src/views/Environment.vue`、`frontend/src/api/session.js`、`frontend/src/utils/{polling,sensors}.js`、`frontend/tests/n6c-*.js`、`simulator/README.md`、`simulator/tests/test_plan.md`、N5/N6 报告与截图等 |
| **feature 删除、main 未删除（3，异常/待确认）** | `firmware/esp32-s3-sensor/README.md`、`platformio.ini`、`src/main.cpp`（main 保留这些文件；当前工作区未提交删除） |
| **main 删除且 feature 未改（无冲突）** | `frontend/src/views/{Cats,Devices,Events,Live,Playback}.vue`（main 删除，feature 无改动） |
| **其他 main 独有（无冲突）** | `backend/` main 新增/修改文件、`deploy/` 脚本/配置/README 部分、`docs/frontend-guide.md`、`docs/screenshots/*`、`docs/prototype/*`、`scripts/*`、`simulator/*` 等 |

---

## 6. 冲突风险清单

| 风险级别 | 路径/范围 | 冲突原因与可能后果 | 结论/处理建议 |
|---|---|---|---|
| **CRITICAL** | `frontend/src/views/Dashboard.vue`（feature 修改 / main 删除） | main 已用 `Console.vue` 管理端替代旧 Dashboard；直接合并会出现 delete/modify，若误取 feature 会丢失 main 新前端，若误取 main 会丢失 N6-C 三节点卡片/轮询实现 | 保留 main 新前端为基线，将 N6-C 三节点展示/轮询/字段语义移植到 main `Console`（或新组件），不要原样保留旧 Dashboard；需用户确认 |
| **CRITICAL** | `frontend/src/styles.css`（feature 修改 / main 删除） | main 样式迁移到 `prototype/console.css`，直接保留旧样式会无效/污染；丢失 N6-C 样式需重新在 main 样式中实现 | 以 main 新样式为基线，将 N6-C 所需样式（三节点卡片/状态/免责声明）移植进去 |
| **CRITICAL** | `frontend/src/views/Login.vue`（ADDED_BOTH） | main 有完整插画登录页 + 显式离线 Mock 按钮；N6-C 有无 Mock 简单登录页；同路径只能保留一个实现，且 token storage key/行为不同（main `pw_token`/`pw_user`+sessionStorage，feature `purrwatch_access_token`） | 以 main 登录页为视觉/交互基线，合并 N6-C 认证要求（确保真实页面不静默回退 Mock、统一 token 存储/401 跳转）；需用户确认离线演示是否保留为显式 `MOCK` 模式 |
| **CRITICAL/HIGH** | `frontend/src/api/client.js`（BOTH_CHANGED） | main 的 `getWithFallback` 在网络错误时静默回退 `mock/data.js`，缺三节点 `node_id` API、缺 N6-C `session` 接口；feature 的 API 无 Mock fallback 且含节点接口；直接覆盖任一方都损失功能/语义 | 手动合并：保留 main 全部业务 API（密码/参考图/设备限制等）并移植 N6-C `getSensorNodes/getLatestTelemetry(nodeId)/getTelemetrySeries(nodeId,hours)`、去除静默 Mock fallback（仅保留明确标记的离线演示模式）；统一鉴权存储/错误类型 |
| **HIGH** | `frontend/src/App.vue`、`frontend/src/router/index.js`（BOTH_CHANGED） | main 已改为 `Console.vue` 单页控制台 + `Login.vue` 路由；feature 自定义顶栏/多路由页面；路由/导航结构完全不同 | 采用 main 的控制台壳/路由；将三节点/历史能力嵌入 Console 或增加受保护页面；保留 main 的页面入口与自适应 |
| **HIGH** | `frontend/src/views/Environment.vue`（feature 修改，main 保留旧 base 版本但不路由） | 文件层面 main 无 diff，不会产生 git 冲突，但 main 路由器不引用它（main 使用 Console 环境页）；合并后它可能成为孤儿旧页面，且 main Console 环境页仍展示旧重量/烟感逻辑 | 需决定：将 N6-C 环境历史页功能移植进 main Console 环境页并移除/退役旧孤儿文件；不能误以为 main 已在用该类 |
| **HIGH** | `README.md`（BOTH_CHANGED） | main 在旧 README 的“启动前端”处新增 5174/手机访问/离线 Mock 说明；N6-E 工作区已将 README 重写为当前项目总览 | 保留 N6-E 重写版本，人工并入 main 的 5174/手机访问/`docs/frontend-guide.md` 链接等有效信息；注意不要重新写入“静默 Mock fallback” |
| **HIGH** | `deploy/README.md`（BOTH_CHANGED） | main 新增 MediaMTX 实测、`net-setup.ps1`、演示脚本 token/HLS、局域网/校时等 123 行内容；N6-E 工作区整个重写并移除了机器路径/旧描述 | 以 N6-E 重写版为骨架，逐段合并 main 的 MediaMTX/网络/演示/排错有效内容，去掉 `D:\cat\...` 等个人路径并保持安全说明；不可直接覆盖导致其他成员文档丢失 |
| **MEDIUM** | `docs/contracts/api.md`（BOTH_CHANGED） | main 新增密码修改/参考图 GET/DELETE/设备限制 `used_today`/ROI 多禁区；N6-E 修改遥测与三节点查询章节；同一文件不同章节 | 合并两边内容，保留 main 新接口并保留 N6-E `node_id`/字段隔离/未标定声明；合并后检查接口契约测试 |
| **MEDIUM** | `docs/contracts/mqtt_topics.md`（BOTH_CHANGED committed + 工作区） | main 只改 ROI forbidden 多矩形；feature 增加 N5/N6 约定/字段隔离/未标定声明 | 同文件不同区域，人工合并确认 N5/N6 文本与 ROI 段落都保留 |
| **MEDIUM** | `backend/app/config.py`、`routers/{auth,cats,devices}.py`、`schemas.py`、`services/{device_manager,settings_manager}.py`（ONLY_MAIN） | 无文件冲突，但 main 引入密码/参考图/设备限制/CORS 5174 等新行为，与 N6-B 的 MQTT/入库测试共用后端与数据库启动流程 | 直接采用 main 变更；合并后运行后端全量测试（main 新增 3 个测试文件 + feature 97 项），关注 settings_manager 修复与新接口 |
| **MEDIUM** | `frontend/vite.config.js`、`frontend/src/main.js`、`frontend/package.json` | main 改 Vite `/health` 代理/main.js；feature package.json 增加 test 脚本；无直接冲突但运行构建依赖需合并后验证 | 采用 main Vite/main.js；保留 package.json test 脚本；更新 N6-C 前端测试以适配 main Console/新 API |
| **LOW/MEDIUM** | `deploy/mosquitto/mosquitto.conf`、`deploy/nginx/nginx.conf`、`deploy/demo.ps1`、`deploy/mediamtx/mediamtx.yml`、新增 `deploy/net-setup.ps1`、`scripts/*`、`simulator/*` | ONLY_MAIN，与 feature 源码无文件冲突；但 main 将 Mosquitto 改为 `listener 1883 0.0.0.0`、nginx 加 `/health`、模拟器/ E2E 测试更新 | 直接合并 main；合并后需注意运行中 Docker Mosquitto 配置与 N6-D 本地验证假设，验证健康/三节点连接与模拟器测试 |
| **LOW** | `firmware/bearpi-hm-nano2/*`（ONLY_FEATURE） | main 无 firmware 任何变化；feature N4/N5 固件应全部保留 | 合并保留 feature 固件与 N5-H 文档；不需要也不应重烧 |
| **LOW/待确认** | `firmware/esp32-s3-sensor/*`（feature 工作区未提交删除、main 保留） | 删除不是 N6-E 产物，来源不明；若随 N6 提交会无依据删除早期骨架；若保留则需恢复（但本阶段禁止修改） | 先由用户确认；建议恢复保留早期骨架，除非用户明确要在清理中删除 |
| **无冲突** | `.github/*`、`.pre-commit-config.yaml`、`CONTRIBUTING.md`、`docs/datasets/*`（除 main 改）、`frontend/tests`、`backend/tests/test_n6_sensor_pipeline.py`、docs experiments N5/N6 报告/截图 | main 与 feature 互不改或文件路径不重叠 | 保留；无冲突 |

---

## 7. 重要文件逐项分析

### 7.1 后端

- `backend/app/mqtt_client.py`、`backend/app/services/ingest.py`（feature 未提交 N6-B）：main `6b7ab13..origin/main` **无任何改动**。可无损保留 feature 修复（Topic/payload 校验、缺失 `node_id` 拒绝、字段白名单、时间戳清洗、单调 `last_seen`）。
- `backend/app/services/settings_manager.py`（main `9716914`）：修复默认设置重复插入导致启动失败（`+4` 行）。与 N6-B 测试共用启动/设置路径，文件不冲突；合并 main 后需复跑 `test_n6_sensor_pipeline.py` 等全部后端测试。
- `backend/app/config.py`（main `47ce97b`）：仅扩展默认 CORS origins（+5174/5402）；feature 仅 `.env.example` 增加密钥注释，不冲突。
- `backend/app/routers/auth.py`、`cats.py`、`devices.py`、`schemas.py`、`services/device_manager.py`（main `b6cca0c`/`7fedd20`/`825bcb7`）：新增修改密码、参考图读写/删除、设备限制 `used_today`、ROI 等；feature 不修改这些文件，合并不冲突；主分支新测试文件为 `test_auth_password.py`、`test_device_limits_used_today.py`、`test_reference_images.py`，与 feature `test_n5_backend_protocol.py`、`test_n6_sensor_pipeline.py` 无文件名冲突。合并后后端测试总数将从 97 增加（本报告未执行合并/测试）。
- N6-B 跨板字段白名单仍允许 `smoke-*` 显式 `smoke_alarm`（旧协议兼容）；合并后保持此语义，不因 main 新功能改动。

### 7.2 前端（最大冲突源）

- main 的 32 个提交中大部分是前端架构重构与新产品功能：
  - `14546c1`/`19554f7`/`3d1edd5`/`bb0806d` 等将旧 `Dashboard.vue`/`Cats.vue`/`Devices.vue`/`Events.vue`/`Live.vue`/`Playback.vue`/`styles.css` 删除，改为 `Console.vue` + `src/prototype/{console.js,console.css,shell.js}` 单页控制台；新增 `Login.vue`（插画登录页、显式离线 Mock 按钮）、`docs/frontend-guide.md`、`docs/screenshots/*`、`vite.config.js` `/health` 代理等。
  - main `api/client.js` 使用 `pw_token`/`pw_user`/`pw_login_at` 存储，`getWithFallback` 在 `NetworkError` 时仍返回 `mock/data.js`；`getLatestTelemetry`/`getTelemetrySeries` 无 `node_id` 参数，页面用全局 `/api/telemetry/latest`、`series?hours=720`；`Login.vue` 可进入 `mock-offline` 离线演示；`console.js` 导入 `MOCK` 并展示旧“食盆/水盆/烟感阈值”口径，**没有** `env-01`/`pir-01`/`smoke-01` 三节点字段、PIR、光照 lux、SF1 未标定声明、模拟称重 `SIMULATED` 展示约束或三节点独立查询。
  - main `frontend/src/views/Environment.vue` 与 base 相同（未被 main 修改），但 main 路由只挂 `Console.vue`/`Login.vue`，该文件成为未路由的旧页面；其内容是旧全局温度/食盆/水盆/烟感页，不能当作 N6-C 三节点页面。
- feature 工作区 N6-C：
  - 旧版多页面架构下新增登录/路由守卫/会话、无 Mock fallback 的 `api/client.js`、三节点卡片/历史/轮询/错误状态、`session/polling/sensors` 与测试；修改 `Dashboard.vue`/`Environment.vue`/`App.vue`/`router`/`styles.css`；新增 `Login.vue`。
  - 其与 main 的冲突不是简单文本冲突，而是**两套前端架构并行演进**：main 当前版本功能面更广（Console 10 页面、自适应、密码/参考图/设备限制/ROI），feature N6-C 的三节点数据语义与无静默 Mock 要求尚未移植进 main 新前端。
- 推荐集成方向（需用户确认）：以 main 的 `Console.vue`/`prototype`/登录/路由/API 体系为结构基线，**移植** N6-C 的三节点 API/字段映射/5 秒轮询/错误旧数据状态/无静默 Mock fallback/SF1/IS1/SIMULATED 语义到新前端；旧 `Dashboard.vue`/`styles.css` 等不再单独保留，`Environment.vue` 退役或仅作为迁移来源；`Login.vue` 合并 main 视觉与 N6-C 认证约束，统一 token 存储键并明确 `MOCK` 仅可显式离线演示。

### 7.3 固件

- `base..origin/main -- firmware` 无变更；feature 39 个文件变更全部保留即可，无冲突。
- 三节点固件/协议/板型配置与 N5-H 蜂鸣器测试均未被 main 触及；合并 main 不会改变 N4/N5 固件。
- `firmware/esp32-s3-sensor/` 3 个文件当前被 unstaged 删除，但 main 仍保留；属于工作区异常变动，见第 2、12 节。

### 7.4 部署、脚本、模拟器与 CI

- `deploy/README.md`、`deploy/mosquitto/mosquitto.conf`、`deploy/mediamtx/mediamtx.yml`、`deploy/nginx/nginx.conf`、`deploy/demo.ps1`、新增 `deploy/net-setup.ps1`、`scripts/{media_pipeline,net_check,sensor_probe,check_dataset}.py`、`simulator/{ai_event_sim,test_e2e_mqtt,helpers_api}.py`：main 引入大量集成/演示能力；feature 仅 N6-E 工作区改 `deploy/README.md`，其余无 feature 改动。合并后建议保留 main 新能力，但 `deploy/README.md` 必须手工合并，不能覆盖 main 的 MediaMTX/网络/演示脚本文档。
- `.github/workflows/ci.yml`、`.pre-commit-config.yaml`、`CONTRIBUTING.md`、`ruff.toml`、`.gitignore`：main 与 feature 均无变更；无冲突。注意 main 新增的 `scripts/tests/test_net_check.py` 等 CI 测试合并后应可运行；当前本地 CI 未执行 fetch/远程。
- main `deploy/mosquitto/mosquitto.conf` 改为 `listener 1883 0.0.0.0`、`log_type ...`；合并后本地 Docker Mosquitto 挂载的配置会变化，联调前需确认服务重启与 N5/N6 连接回归（本阶段不操作）。
- main 新增 `docs/frontend-guide.md` 与 10 张 `docs/screenshots`；feature 无这些路径，合并直接保留。

### 7.5 文档与根目录

- `README.md`、`deploy/README.md`：main 与 N6-E 工作区双改，必须手工合并（main 增加 5174/手机访问/离线 Mock/MediaMTX/网络自检；N6-E 重写为当前 N4–N6 真实三节点/无静默 Mock 口径）。
- `docs/contracts/api.md`：main 增加密码/参考图/设备限制 used_today/ROI 多禁区；N6-E 增加三节点遥测与错误语义；合并保留双方。
- `docs/contracts/mqtt_topics.md`：main 仅 ROI 多矩形；feature 的 N5/N6 约定在另一区域；保留双方并核对。
- `docs/contracts/db_schema.md`、`storage_layout.md`、`docs/presentation-outline.md`、`docs/test_report_template.md`、`simulator/README.md`、`simulator/tests/test_plan.md`：ONLY_FEATURE（N6-E），main 无改动；保留。
- `docs/frontend-guide.md`、`docs/screenshots/*`、`docs/prototype/web-console/*`（main 更新）、`docs/datasets/README.md`（main 清理姓名）：ONLY_MAIN；合并直接取 main，保留 N6 文档不冲突。

---

## 8. 同步方案比较

### 方案 A：Rebase 到最新 `origin/main`

- 需将当前 6 个已推送提交逐个重放到 `origin/main` 之上；重放后会生成新的 SHA，`origin/feat/guobiru-n4-sensor-integration` 已有的 6 个提交被改写，必须 `git push --force`（或 `--force-with-lease`）。
- 当前 6 个提交本身跨固件、文档、测试，main 不改 firmware，但改 `docs/contracts/mqtt_topics.md` 等，重放时至少该文件需要解决；如果 N6-B/C/E 工作区提交后再 rebase，还会在 frontend/docs/deploy 的 10+ 冲突文件上逐个提交重放，冲突解决分散在多个提交中，更难追溯。
- 强制推送会破坏已推送分支的历史；其他成员/远端可能已引用这些提交（本分支已推送），不符合“优先协作历史、不得擅自扩大写操作”的要求。
- **结论：不推荐**；除非团队明确要求线性历史且书面同意重写已推送分支，否则不采用。

### 方案 B：Merge `origin/main` 到功能分支（保留已推送历史）

- 保留当前 6 个已推送提交及 main 的 32 个提交，不重写 SHA，无需强制推送；新增一个 merge commit（功能分支历史多一个合并节点，但保留完整协作历史）。
- 冲突集中在一次 merge 中，可按模块集中解决：后端/固件基本无冲突；前端架构冲突可统一决策并一次性迁移；文档/部署 README 集中合并；冲突解决记录在一个 merge commit 中，便于 Review 追溯。
- 需要先处理当前工作区（提交 N6-B/C/E 或经用户确认保留/备份），确保合并前无未跟踪/删除误丢；本阶段不执行，仅方案。
- PR 可正常从功能分支发起；需在合并后用合并后的代码复跑全量测试并更新 PR 描述。merge commit 对 GitHub PR 无阻塞，符合团队现有历史（main 本身有 merge commits）。
- **结论：推荐方案 B**。理由：保留已推送提交与协作者历史、无强推风险、冲突一次集中处理、主分支新功能完整保留，再在此基础上移植 N6-C 前端三节点能力。

### 方案 C：从最新 `origin/main` 新建集成分支（不重写原功能分支）

- 可选做法：从 `origin/main` 创建新分支（例如 `feat/integration-n4-n6`，本阶段不创建），将当前功能分支的 N4/N5 6 个提交与 N6-B/C/E 工作区改动合并/移植到新分支，再向 main 提 PR；原功能分支保留原样。
- 优点：完全不触碰原功能分支历史，PR 分支可保持最新 main 基线；适合团队要求 PR 分支从最新 main 切出的规范（CONTRIBUTING 要求从最新 main 拉分支）。
- 缺点：多一个分支和一次集成合并；需把未提交工作区安全迁移；若直接 cherry-pick 6 个提交，也需处理它们与 main 的交互并可能产生新 SHA（新分支推送无强推问题）；评审范围需要同时看原分支与新集成分支；对已推送分支的复用不够直接。
- **结论：作为备选方案 C**；仅在团队要求 PR 分支必须从最新 main 创建/不允许 merge commit，或用户希望完全隔离原功能分支时采用。无论 B 或 C，前端架构冲突与用户确认项相同。

### 明确推荐

**推荐方案 B：在用户授权后先将当前工作区确认/整理为提交，再 `git merge origin/main` 到 `feat/guobiru-n4-sensor-integration`（不 rebase、不 force-push），集中解决冲突并复跑回归，然后推送并创建 PR。**
若团队强制要求线性 PR 分支或不允许 merge commit，再改用方案 C 新建集成分支；方案 A（rebase + 强推）不作为默认方案。

---

## 9. 最终推荐方案与执行边界

- 推荐方案：**方案 B（merge origin/main 到功能分支）**。
- 原则：
  1. 不重做/不重写已推送的 6 个提交；不改写 main 历史。
  2. 后端 N6-B、固件 N4/N5、N5-H 报告/测试全部保留。
  3. main 的主分支成果（新前端/密码/参考图/设备限制/ROI/MediaMTX/脚本/模拟器测试/前端指南/截图）全部保留，不覆盖。
  4. 前端冲突按“main 新 Console 前端为基线 + 移植 N6-C 三节点真实数据/认证/无静默 Mock 语义”处理（待用户确认）。
  5. 未确认的 `firmware/esp32-s3-sensor` 删除不得进入提交；先确认恢复或保留删除。
- 本阶段不执行任何方案；执行前需用户授权并分别确认第 12 节事项。

---

## 10. PR 文件范围审查

### 10.1 当前分支相对 main 的完整范围（提交 + 工作区）

- 已推送 feature 相对 base：39 个文件（38 feature-only + `docs/contracts/mqtt_topics.md` shared；详见第 5 节）。
- 当前未提交 N6-B/C/D/E 源码/测试/文档/报告（详见第 2 节）；其中 `docs/experiments/assets/*` 8 张截图和 N5-G/N5-H/N6-A/B/C/D/E 报告为证据文档，建议随最终交付 PR 保留（当前均 untracked，不可丢失）。
- 不应纳入 PR：`data/purrwatch.db` 及 data/、`storage/` 运行数据、`frontend/node_modules/`、`frontend/dist/`、`firmware/bearpi-hm-nano2/build/`、`.venv/`、缓存/`__pycache__`、本地 `purrwatch_config.h`/`.env`/真实凭据、临时脚本/提权助手/测试日志。当前 `git ls-files`/`.gitignore` 检查确认这些均未被跟踪。
- **不属本项目功能或来源待确认**：`firmware/esp32-s3-sensor/` 当前 3 个 unstaged 删除（不属于 N6-E 报告范围，可能是用户清理或误操作）；在用户确认前不得将删除纳入 PR。

### 10.2 必须进入最终 PR 的内容

- N4 多板型传感器集成（`8bd401c` 固件/报告/测试）。
- N5 网络/MQTT/Ring/身份/策略与 N5 文档/后端协议测试（`c20b9d5`、`1b8812b`、`02e0424`）。
- N5-H 蜂鸣器安全测试/逻辑/实板报告与限制（`612d3c6`、`1f47584`、`n5-h-buzzer-validation-report.md`）。
- N6-B 后端修复与 `test_n6_sensor_pipeline.py`。
- N6-C 前端真实数据接入（认证/无 Mock fallback/三节点展示/历史/轮询/错误状态/术语）——合并 main 后应转化为适配 main 新前端的移植提交，同时保留 N6-C 报告/截图证据。
- N6-E README/部署/契约/统一口径文档、仓库结构审查/最终报告/PR 草稿。
- main 分支已有成果（通过合并保留）：新前端 `Console.vue`/`prototype`/`Login.vue`/`docs/frontend-guide.md`/截图、后端密码/参考图/限制/ROI、deploy/net-setup/scripts/simulator 增强。
- 历史 N5/N6 报告与截图（保留；若团队要求 PR 精简可仅保留最终交付报告+证据，但不能删除/覆盖用户已有报告；建议全部纳入最终交付）。

### 10.3 N6-E PR 草稿准确性

- `docs/experiments/n6-e-pr-body-draft.md` 对 N4–N6 的变更/验证/风险描述仍基本准确，但**尚未覆盖 main 的 32 个上游提交与前端架构冲突**；同步合并后必须更新：
  - 增加 main 新前端/后端（密码/参考图/限制/ROI）、部署/脚本/模拟器/截图说明；
  - 将“前端三节点页面”描述改为合并后实际实现位置（main Console 内移植后的三节点能力），不能假设旧 Dashboard/Environment 保留；
  - 更新测试数量（main 新增后端测试 + 前端测试/构建）与文件清单；
  - 保留分支同步风险/未验证项，合并完成后替换为真实合并后状态。
- N6-E 最终报告说“未删除 `firmware/esp32-s3-sensor` 等”与当前未提交删除不一致；合并/提交前需以用户确认为准并更新事实。

---

## 11. 需要用户确认的冲突/决策

1. **`firmware/esp32-s3-sensor/` 3 个未提交删除**：N6-E 时保留，当前工作区出现 unstaged 删除（README/platformio.ini/src/main.cpp）。是否为有意清理？
   - 建议：如无明确删除理由，恢复保留（N6-E 报告/README 仍将其作为早期硬件骨架）；如确认删除，需在最终报告/清理清单登记并同步调整 README/N6-E 报告（但合并前不要静默提交）。
2. **前端架构整合方向（最高优先级）**：main 已用 `Console.vue + prototype/console.js` 重建管理端，且新增登录/自适应/大量页面；feature N6-C 是旧多页面 Vue 实现。建议确认采用“**保留 main 新前端 + 把 N6-C 三节点真实数据/认证/无静默 Mock/轮询与 SF1/PIR/SIMULATED 语义移植进 main Console**”，并退役旧 `Dashboard.vue`/`styles.css`/未路由 `Environment.vue`；而不是以旧 N6-C 页面覆盖 main 新前端。
3. **离线 Mock 策略**：main 登录页有“后端未启动？进入离线演示（内置 Mock，只读）”按钮，且 `api/client.js` 在网络错误时静默回退 Mock；N6-C/N6-E 要求真实页面失败不得静默回退 Mock（`MOCK` 仅明确开发演示）。请确认：
   - 保留显式离线演示按钮（明确标记 `MOCK`，不写入真实 API 流程）但移除静默 fallback；或
   - 完全移除离线演示/ Mock 回退（更严格但会影响 main 演示便利性）。建议前者（显式标记 + 默认 REAL 不静默）。
4. **README/部署文档冲突**：main 的 `deploy/README.md` 新增 MediaMTX/网络自检/演示脚本/HLS 实测与个人路径，N6-E 重写版删除机器路径并统一三节点/无静默 Mock 说明。是否同意按“保留 N6-E 骨架 + 合并 main 有效技术说明并去掉个人硬编码路径”的折中方式人工合并？`README.md` 是否同意以 N6-E 重写版为骨架并入 main 的 5174/手机访问/frontend-guide 链接？
5. **旧前端页面处理**：main 已删除 `Dashboard.vue`、`Cats.vue`、`Devices.vue`、`Events.vue`、`Live.vue`、`Playback.vue`、`styles.css`；N6-C 修改了 `Dashboard.vue`/`Environment.vue`/`styles.css`。是否同意将 N6-C 页面能力迁移到 main 新前端后，在合并冲突中接受 main 对这些旧文件的删除（并处理孤儿 `Environment.vue`）？
6. **`frontend/src/views/Login.vue` 认证存储统一**：main 使用 `pw_token`/`pw_user`/`pw_login_at`（local/sessionStorage），N6-C 使用 `purrwatch_access_token`/`purrwatch_user`（localStorage）。合并时是否统一为 main 现有 key/安全策略（避免已存 token 失效）并保留 N6-C 401/无静默 fallback 行为？建议以 main key 为准、迁移说明文档化，避免 User 需重新登录导致混淆。
7. **PR 集成方式确认**：同意方案 B（merge `origin/main` 到当前功能分支，保留已推送历史、不 rebase/force-push），还是要求方案 C（新集成分支）？方案 C 需额外分支管理但符合 `CONTRIBUTING.md` 从最新 main 拉分支的规范；本报告推荐 B，最终以用户决定为准。
8. **合并后测试/环境**：合并 main 后本地后端/前端代码会新增 main 测试与接口（密码/参考图/设备限制/ROI）；是否授权合并完成后重启/重建本地后端容器并跑端到端回归（需在后续阶段明确授权；本阶段未操作）。

---

## 12. 下一阶段执行计划（需用户授权后执行，本阶段不执行）

1. **确认工作区异常与业务决策**：处理第 11 节 esp32 删除/前端架构/Mock 策略/文档合并/方案 B 或 C 等确认；保持现有报告与证据完整。
2. **整理当前工作区成果（不丢失）**：
   - 将 N6-B 后端修复 + 测试、N6-C 前端（或经确认的移植方案）、N6-E 文档/报告/截图分别整理为符合中文 Conventional Commits 的提交；保留原有 6 个已推送提交（不重写、不压缩历史）。
   - 如需备份当前未提交内容，先创建明确备份分支或补丁（仅在用户授权下；本阶段禁止写操作）。
3. **获取最新远程并合并**：
   - 经授权执行 `git fetch origin`，核实 `origin/main` 是否仍为 `bb0806d` 或有新提交；
   - 执行 `git merge origin/main`（方案 B；禁止未经授权的 rebase/force-push）；
   - 分模块解决冲突：
     1. `backend/`：保留 feature `mqtt_client.py`/`ingest.py`/N6 测试 + main 新接口/测试/配置；确认 `settings_manager` 修复和 CORS 变更；合并后运行全量 pytest/ruff。
     2. `firmware/`：保留 feature N4/N5/N5-H 及报告，保持 main 无 firmware 变更；处理 esp32 删除确认。
     3. `frontend/`：采用 main Console/Prototype 新架构；移植 N6-C 三节点 API/展示/轮询/错误/`SIMULATED`/`REAL`/`STALE`/`lux`/PIR/SF1 语义；移除静默 Mock fallback（或仅保留显式 `MOCK` 离线演示）；保留 main 新增页面/密码/参考图/限制/ROI/自适应；统一登录/token key；更新前端测试和 `docs/frontend-guide.md`。
     4. `docs/deploy`：手工合并 README、deploy README、`docs/contracts/{api,mqtt_topics}.md`，保留 main 的 MediaMTX/网络/脚本/接口说明与 N6-E 三节点/无标定声明；保留 main 的 `docs/frontend-guide.md`/截图/prototype。
     5. `deploy/mosquitto`/nginx/scripts/simulator：接受 main 增强并验证（尤其 Mosquitto `listener 1883 0.0.0.0`、nginx `/health`、net-setup 与 E2E 测试）。
4. **合并后全量回归**（隔离数据库，不污染 demo 数据）：
   - 后端 pytest（含 main 新增测试与 N6 测试）、ruff check/format、核心 API/权限/MQTT 消费检查；
   - 前端 `npm test`（适配新架构后的 N6 测试 + main 现有测试/构建）、lint、format check、Vite build；
   - 固件主机 C 测试 + 现有正式固件哈希核对（无固件改动不重烧）；
   - 浏览器轻量联调三节点/历史/错误/离线/旧数据/无静默 Mock/登录认证；三块实板若在线则轻量检查，不重复故障注入。
5. **更新交付文档与 PR 草稿**：
   - 更新 N6-E 交付报告/PR 正文草稿，加入 main 新功能、合并后测试结果、实际文件清单与冲突解决说明；核对 `scripts/check_pr_body.py`；
   - 确认没有 `data/`、`.env`、密钥、构建产物、个人路径进入 PR。
6. **推送与创建 PR**（需再次明确授权）：
   - `git push origin feat/guobiru-n4-sensor-integration`（非强推；若选方案 C 则推送新集成分支）；
   - 使用最终 PR 草稿创建 PR，正文引用 N6-E/F 报告与验证证据，等待团队 Review。

**本阶段只读审查完成，未执行以上任何写操作；等待用户审阅本报告并对第 11 节事项明确授权后再进入同步/合并/PR 阶段。**
