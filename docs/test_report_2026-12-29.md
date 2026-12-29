# PurrWatch 当前主分支回归记录（2026-12-29）

## 1. 基本信息

| 项 | 内容 |
|---|---|
| 项目 | PurrWatch 居家猫监测与远程管理系统 |
| 版本 / 提交 | `main@e2ed6c9`（PR #52 注册/单路摄像头/ROI/传感器闭环 + PR #51 前端原型精简界面） |
| 测试范围 | 后端接口、前端检查、合并后 Playwright 主链路冒烟 |
| 测试日期 | 2026-12-29 |
| 说明 | 本文件是当前版本回归记录；`docs/test_report_2026-12-25.md` 保留为历史媒体链路验收基线 |

## 2. 自动化结果

| 层级 | 命令 | 结果 |
|---|---|---|
| 后端 pytest | 设置独立 `PURRWATCH_DB_PATH` / `PURRWATCH_STORAGE_DIR` 后执行 `.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q` | `111 passed, 1 warning` |
| 前端单测 | `npm --prefix frontend test` | `18 passed` |
| 前端静态检查 | `npm --prefix frontend run lint`、`npm --prefix frontend run format:check` | 通过 |
| 前端构建 | `npm --prefix frontend run build` | 通过（仅 Vite chunk >500 kB 提示） |
| pre-commit | 提交前钩子（ruff/eslint/prettier/conventional commit/EOF） | 通过 |
| CI | PR #51/#52：frontend、backend、pr-title、pr-body | 全部通过 |

> 注意：后端测试应指向独立的临时 SQLite DB；直接复用已被手工操作污染或含同标题历史告警的演示库时，`test_activity_drop_reminder_and_dedupe` 可能因去重逻辑失败，属于测试环境隔离问题。

## 3. 合并后 Playwright 主链路冒烟

环境：临时 SQLite DB/storage + 本地 uvicorn（`127.0.0.1:8000`）+ Vite dev（`127.0.0.1:5173`），未连接真实 MediaMTX/AI。

| 场景 | 实际结果 | 结论 |
|---|---|---|
| 登录页注册新用户 | 切到注册，填写账号/密码/确认密码，注册成功自动登录 | 通过 |
| 新用户摄像头管理 | 空状态可添加 1 路摄像头；表单展示 MediaMTX/心跳/AI 接入说明；单路时监控不显示切换 tabs | 通过 |
| 单路约束 | 已有摄像头时管理弹窗隐藏新增；直接 `POST /api/cameras` 返回 409 | 通过 |
| 新摄像头 ROI | 在「事件与告警」页保存 feeder x=11.11，后端返回 `0.1111`；刷新后页面仍显示 `11.11`，当前摄像头名称可见 | 通过 |
| 非法传感器前缀 | 输入 `test_ui_bad` 被前端拦截，未写入后端 | 通过 |
| 动态传感器节点 | 新增 `env-xxxx` 节点后，环境页历史下拉自动选中该节点并携带节点 ID；合并后的精简 UI 不再渲染旧 `sensorHistoryMeta` 元素 | 通过（按新 UI 口径） |
| demo 多摄像头 ROI 隔离 | `cam_bowls=21.11`、`cam_living=33.33` 分别保存；切换摄像头后读取对应值，切回 `cam_bowls` 仍为 `21.11` | 通过 |
| 今日回放与抓帧移除 | 回放默认日期为今天；`data-action="snapshot"` 与「抓一帧」文案均不存在 | 通过 |
| 猫参考图上传/删除 | 上传 1 张参考图后缩略图出现；点击缩略图删除按钮并确认后，后端参考图数量回到上传前 | 通过 |
| 页面异常 | 无 page error、无失败请求；仅新用户空遥测/第二路 409 等预期 404/409 资源日志 | 通过 |

## 4. 本轮合入的关键逻辑

- 登录/注册入口（`frontend/src/views/Login.vue`），注册后自动登录。
- 初版每账号 1 路摄像头：后端 `POST /api/cameras` 409 约束 + 前端隐藏新增/单路隐藏切换条；demo 种子保留 `cam_bowls`/`cam_living` 兼容旧数据。
- 摄像头接入提示：平台只登记配置，需手工配置 MediaMTX 源、`scripts/camera_heartbeat.py --camera-id <id>` 与 `ai-service/configs` 同 `camera_id` YAML。
- ROI 按摄像头隔离：`loadRoiForCurrentCamera()` 带竞态保护与默认重置；事件与告警页 ROI 卡片可切换历史多摄像头，保存只作用于当前摄像头。
- 传感器前缀动态接入：`env-* / pir-* / smoke-*` 动态识别与显示，非法前缀拦截，`loadSensors` 在节点列表/选中节点变化时刷新历史下拉。
- 猫参考图缩略图支持删除确认（调用 `DELETE /api/cats/{id}/reference-images/{filename}`）。
- 前端原型精简界面（PR #51）：6 个主导航、告警已读/未读交互、精简猫卡片；阈值与 ROI 合并到「事件与告警」页。
- 摄像头休眠：当前版本没有单独休眠开关，仅 `offline_threshold_s`（设备/摄像头 MQTT 心跳离线判定）。
- 回放逻辑修复：`daySegments` 按自然日区间重叠裁剪（支持跨午夜分段）；进入回放/切换日期/刷新时重拉 `/api/recordings`；事件时刻无录像时自动跳到最近可用分段并提示；无录像时给出录制与刷新引导；`deploy/demo.ps1` 默认自动推流录像并注册；页面跨零点自动同步日期。

## 5. 回放专项验证（真实 mp4）

使用临时 DB/storage + 本地后端/前端 + FFmpeg 生成的真实 20 秒 mp4，通过 `POST /api/recordings` 注册后 Playwright 验证：

| 场景 | 结果 |
|---|---|
| 初始无录像 | 显示「当天还没有可用录像文件」与「刷新录像」按钮，无 `video` 元素 |
| 页面不刷新注册今日录像 → 点击刷新录像 | 出现 `<video id="replayVideo">`，`readyState=4`、`duration=20`、播放后 `currentTime` 前进、无错误 |
| 跨午夜分段（昨天 23:59:50–今天 00:00:10） | 选择昨天后出现可用分段并可加载视频 |
| 点击今日 seed 事件（事件时刻不在录像内） | 自动跳最近可用分段并显示提示，视频可加载 |
| 页面异常 | 无 page error、无失败请求、无控制台错误 |

补充：用仓库 `视频/` 目录 3 个真实视频实测（`2db02b7639ab1c43c6ee7d075e888abf.mp4` 20.92s 作为今日第 1 段、`7b04c47fc62641d00ee431ad0ffb424a.mp4` 14.87s 作为今日第 2 段、`b1d1fc5d94793d49a90e3e6c2f4de5e8.mp4` 9.87s 作为昨日 23:59:55 跨午夜段）：三段 `available=true`，页面不刷新刷新录像后均可起播，`readyState=4`、时长分别约 20.92/14.87/9.87s、`currentTime` 前进；跨午夜段在今日被裁剪为 `00:00–00:00:05` 一段、昨日为 `23:59–24:00` 一段；相邻分段边界点击修复为归属下一段（`segmentAt` 使用 `[from,to)`），无 page error/失败请求/控制台错误。证据：`test-results/2026-12-29-video-replay/video_replay_results.json`。

## 6. 本轮未覆盖 / 后续建议

- 未在真实 MediaMTX + `deploy/demo.ps1` 全流程下重跑自动录像（脚本已更新并通过 UTF-8 PowerShell 语法解析；回放播放使用真实 mp4 + 后端录制注册接口验证）；媒体链路历史证据见 `docs/test_report_2026-12-25.md` 与 `test-results/2026-12-28-video/`。
- 未在本轮用真实 MQTT Broker 对新账号自定义 `env-*` 节点灌遥测并观察 WS/KPI 曲线；后端遥测/隔离用例已通过，前端动态下拉选中已验证，建议答辩前补一次实机/模拟器端到端。
- 未在本轮重跑 AI 测试集与树莓派实机流；AI 相关变更未在本轮修改，历史验证见 `docs/P1_DESKTOP_VALIDATION_2026-12-27.md` 等。
- `docs/screenshots/` 仍是旧版多页面布局截图，待最终 UI 冻结后补拍。
- 旧 AI PR #42/#17 仍未关闭（内容已被后续 PR 替代），可作为仓库清理项。
