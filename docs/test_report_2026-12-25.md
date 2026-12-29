# PurrWatch 媒体链路与传感器联调验收报告

> 历史文档说明：本报告记录 `main@6ad2f46` 的 2026-12-25 媒体/传感器验收基线，文中“三节点监测/回放与标记/阈值页”等为旧版前端布局。当前主分支回归与最新 UI 说明见 `docs/test_report_2026-12-29.md` 与 `docs/frontend-guide.md`。

## 1. 基本信息

| 项 | 内容 |
|---|---|
| 项目 | 基于嵌入式 AI 的居家猫监测与远程管理系统（PurrWatch，第一版只识别“猫”，不做多猫个体身份识别） |
| 版本 / 提交 | `main@6ad2f46`（feat(frontend): 写操作全部落到后端接口并按契约收敛猫归因 #33） |
| 测试阶段 | 集成 + 端到端 + 验收 |
| 测试人 | 卢欢欢（集成 / MediaMTX / FFmpeg 分工） |
| 测试时间 | 2026-12-25 16:04 ~ 16:45 |
| 报告版本 | v1 |

## 2. 测试环境

| 项 | 实际值 | 备注 |
|---|---|---|
| 操作系统 | Windows 11（本机） | |
| Python | 3.13.16 | `python -V` |
| Node / npm | 22.23.2 / 10.9.8 | `node -v`、`npm -v` |
| Mosquitto | 服务 Running，监听 `0.0.0.0:1883` | `Get-Service mosquitto`；配置在 `D:\Mosquitto\mosquitto.conf` |
| 后台 | uvicorn 0.58.0 + FastAPI 0.168.4，`0.0.0.0:8000`，`PURRWATCH_MQTT_ENABLED=true` | |
| 前端 | Vite 6.4.6，`0.0.0.0:5173` | |
| 数据库 | SQLite `data/purrwatch.db`（演示库）+ `storage/test/fresh_full.db`（测试库） | 两套分别对应演示与用例执行 |
| MediaMTX | v1.23.0，`D:\cat\tools\mediamtx\mediamtx.exe`，RTSP 8554 / HLS 8888 | 配置 `deploy/mediamtx/mediamtx.yml` |
| FFmpeg | 9.1-full_build（winget Gyan.FFmpeg） | 已在 PATH |
| 硬件 | **无** ESP32 真板、无真实摄像头；节点与 AI 事件用 `simulator/` 替代，视频源用 `storage/test/pattern.mp4` 冒充摄像头 | 真板联调待郭碧茹提供板子后补一轮 |

## 3. 测试范围

覆盖：

- RTSP → MediaMTX → HLS 实时链路（主清单、变体清单、分片可取）
- FFmpeg 分段录像落盘（`storage/recordings/{cam}/{date}/*.mp4`）与 `POST /api/recordings` 入库
- 回放页真实分段播放、事件片段播放（`storage/clips/{event_id}.mp4`）
- 录像连续性、码率、存储占用、7 天清理与片段保留
- 传感器 MQTT 上报契约（温湿度、食盆/水盆、光照、PIR、烟感、离线）
- 端到端：遥测入库、设备上下线与指令 ack、事件融合、告警、去重、断连重连

不覆盖：

- 真实硬件采集（板子未到货）、AI 推理精度（无摄像头与训练数据）
- 真实热点断开现场验证（本机走的是有线/共享网络，仅以 `net_check` 与断连重连用例替代）
- 演示视频录制（需人工录屏，见第 7 节）

## 4. 用例执行统计

| 层级 | 用例数 | 通过 | 失败 | 跳过 | 执行方式 |
|---|---|---|---|---|---|
| 后端接口/服务 | 82 | 82 | 0 | 0 | `cd backend; python -m pytest -q`（`PURRWATCH_DB_PATH` 指向空库） |
| 模拟器单测 + 端到端 + 断连重连 | 59 | 59 | 0 | 0 | `python -m pytest simulator\tests -q` |
| 媒体脚本单测 | 23 | 23 | 0 | 0 | `python -m pytest scripts\tests -q` |
| 手工验收（媒体链路 / 传感器 / 前端回放） | 12 | 12 | 0 | 0 | 见第 5 节 |

实际执行输出（原文）：

```text
=== backend (fresh db) ===
82 passed, 1 warning in 7.64s
=== simulator ===
59 passed in 68.74s (0:01:08)
=== scripts ===
23 passed in 0.14s
```

对演示库（`data/purrwatch.db`，已被多轮手工操作污染）直接跑后端用例时为 `2 failed, 80 passed`，两个失败在空库上重跑均通过，原因见 BUG-05。

## 5. 用例明细

| 编号 | 场景 | 预期结果 | 实际结果 | 结论 | 证据 |
|---|---|---|---|---|---|
| TC-01 | MediaMTX 起服务并推样例视频 | 8554/8888 监听，`/cam_bowls/index.m3u8` 可取 | `[RTSP] started on :8554`、`[HLS] started on :8888`；主清单 200 → `main_stream.m3u8?session=...`；分片 200、939,060 字节 | 通过 | `storage/test/mtx.out.log` |
| TC-02 | 分段录像落盘 + 入库 | 每段 60s 左右，落 `storage/recordings/cam_bowls/2026-12-25/`，`POST /api/recordings` 成功 | 连续两轮共 6 段（`160456/160543/160623`、`161948/162051/162151`），入库 id 11~16，全部 `available=true` | 通过 | `docs/evidence/2026-12-25/recording_check.json` |
| TC-03 | 回放页播放真实分段 | `<video>` 指向 `/api/recordings/{id}/file`，能持续播放 | duration=60s、640×360、readyState=4，播放中 currentTime 3→6.5s | 通过 | `01-回放页-真实分段播放.png` |
| TC-04 | 事件片段播放 | 事件详情/「此刻」里能播 `storage/clips/{event_id}.mp4` | 片段 62.4s / 5.27MB / h264 640×360，弹窗内 `<video>` 指向 `/api/events/evt-48139f145a/clip/file`，播放中 | 通过（前端入口为本轮补做，见 BUG-04） | `02-事件片段-片段弹窗播放.png` |
| TC-05 | 录像连续性与码率 | 相邻段缺口 ≤1.5s，码率 ≤3Mbps | 16 段、6 次录制，平均码率 0.705Mbps，判定通过 | 通过 | `recording_check.json` |
| TC-06 | 7 天清理与片段保留 | 超期录像删除，`clips/`、`snapshots/` 不动 | 隔离目录演练：找到 1 个超期段（5.04MB）→ `--apply` 删除 1/1，`clips/` 与 `snapshots/` 保留，空目录与 `segments.csv` 一并清掉 | 通过 | 第 5 节执行记录 |
| TC-07 | 传感器 1Hz 上报契约 | 20s 内 ~20 帧、时间戳不回退、含光照与 PIR | 20 帧 / 5 状态帧，间隔中位数 1018ms，最大间隔 1020ms，回退 0 次，缺字段 0，判定通过 | 通过 | `probe_env01.json` |
| TC-08 | 遥测入库含扩展字段 | `/api/telemetry/latest?node_id=env-01` 返回 `illuminance`、`pir_motion` | `{"temp_c":30.7,"humidity":64.4,"illuminance":320.0,"pir_motion":true,...}` | 通过 | 接口返回 |
| TC-09 | 节点离线（LWT） | 崩溃后 `sensor_nodes.online=false` | 发 3 帧后 `os._exit`，6s 内 `online=False`，生成“传感器离线”告警 | 通过 | 接口返回 |
| TC-10 | 烟感异常 | `smoke_mv ≥ 1500` → critical「烟雾异常」+ `anomaly_smoke` 事件 | 1800mV → alert id 55 critical「烟雾异常」，事件 `evt-smoke-1d4d3a4487`（`anomaly_smoke`） | 通过 | 接口返回 |
| TC-11 | 局域网可达（板子接入前提） | 1883 监听 0.0.0.0、局域网 IP 可连、时间偏差 ≤2s | 全部 OK；偏差 +0.073s | 通过 | `net_check.json` |
| TC-12 | 场景覆盖（自动化） | 多猫共享 / 重复消息 / 设备离线 / 控制失败 / 断连重连 均有对应用例且通过 | `test_ai_multi_cat_records_are_uncertain`、`test_duplicate_telemetry_is_idempotent`、`test_device_online_state_and_offline_alert`、`test_failed_command_creates_alert`、`test_pending_command_timeout_marks_failed_and_alerts`、`test_simulator_reconnects_after_broker_restart` 全通过 | 通过 | pytest 输出 |

TC-06 执行记录（隔离目录 `storage/test/cleanup_bench`，不动真实录像）：

```text
=== 演练 ===
保留 7 天（来源：命令行），找到 1 个超期录像，合计 5.04 MB
  - storage\test\cleanup_bench\recordings\cam_bowls\2026-12-10\cam_bowls_20261210_120000.mp4
[dry-run] 未删除。确认真删加 --apply
=== 真删 ===
[ok] 已删除 1/1 个文件；clips/、snapshots/、reference_images/ 未动
=== 结果 ===
cleanup_bench\clips\evt-old-0001.mp4            5521464   （保留）
cleanup_bench\recordings\cam_bowls\2026-12-25\cam_bowls_20261225_120000.mp4 5288867（7 天内保留）
cleanup_bench\snapshots\snap_old.jpg            5288867   （保留）
```

## 6. 缺陷记录

| 编号 | 描述 | 等级 | 复现步骤 | 影响范围 | 状态 |
|---|---|---|---|---|---|
| BUG-01 | `deploy/mediamtx/mediamtx.yml` 注释里的启动命令写成 `mediamtx.exe -config xxx`，v1.23 只打印 Usage 就退出，8888 不监听 | 严重 | 照注释执行 → 实时页无流 | MediaMTX 接入 | 已修复（注释改为位置参数并注明原因） |
| BUG-02 | `deploy/net-setup.ps1` 第 75 行 `Sort-Object -Unique -join ', '` 在 pwsh 7 抛 `ParameterBindingException`，改完 mosquitto listener 后脚本直接退出，防火墙规则与校时从不执行 | 严重 | 管理员执行该脚本 → 只到“mosquitto 已重启”就停 | 局域网接入 / 校时 | 已修复（先赋值再 `-join`），修复后规则与校时均落到位 |
| BUG-03 | `scripts/net_check.py` 用 `text=True` 按 utf-8 解 netstat 的中文表头，抛 `UnicodeDecodeError` 后 `stdout=None`，再 `AttributeError` | 一般 | 在中文控制台/管理员窗口跑 `net_check.py` | 自检脚本 | 已修复（收字节，utf-8→mbcs→replace 三级解码） |
| BUG-04 | 前端只把 `clip_path` 的文件名当文字显示，没有任何播放入口，“事件片段播放”实际不可用 | 一般 | 回放页 → 点事件 → 只看到 `evt-xxx.mp4` 文本 | 前端回放 | 已修复（事件详情与「此刻」加 `play-clip`，弹窗内 `<video>` 走 `/api/events/{id}/clip/file`） |
| BUG-05 | 后端用例共用演示库，第二次起跑会出现“活动量明显下降”去重命中、`dispenser_01` 缺失等失败 | 一般 | 在 `data/purrwatch.db` 上连跑两次 `pytest backend` | 测试可重复性 | 未修复（空库 82 全过；建议用例显式指向临时库） |
| BUG-06 | `seed.py` 给两路摄像头各插 5 条 `{cam}_1~5.mp4` 假录像，文件不存在，回放页出现 10 条点不开的记录 | 一般 | 打开回放页按天翻 | 回放页观感 | 已修复（seed 改为扫描 `storage/recordings/{cam}/{date}/segments.csv` 登记真实分段；演示库已删 10 条假记录） |
| BUG-07 | 最新前端实时监控页是原型稿（SVG 场景插画 + 检测框），`camera.hls_url` 只当文本显示，不播 HLS | 一般 | 打开「实时监控」 | 实时画面验收口径 | 未修复（需确认是补 hls.js 还是改口径） |
| BUG-08 | `storage/recordings/cam_bowls/2026-12-24/` 4 段真录像未入库；`events` 里 18 个事件指向的 clip 文件不存在（录像时间不在覆盖范围内） | 提示 | `/api/recordings?date=2026-12-24` 查不到 | 回放/事件片段 | 部分修复（4 段 12-24 与 12-25 的 8 段已补登记，`available=true`；老事件的 clip 仍缺，需按范围重录） |

## 7. 未覆盖项与风险

| 项 | 原因 | 风险 | 计划 |
|---|---|---|---|
| 真实板子（env-01 / smoke-01） | 郭碧茹的板子未在本机 | 供电、Wi-Fi 时序、真实 ADC 抖动未验证 | 板子到手后直接跑 `scripts\sensor_probe.py --node env-01 --duration 60 --expect illuminance,pir_motion` |
| 真实摄像头 RTSP | 摄像头未到货 | 真实 H.264 参数、RTSP 鉴权、断流恢复未验证 | 到货后只改 `deploy\mediamtx\mediamtx.yml` 的 `source` |
| AI 推理精度 | 无摄像头与训练数据 | 只保证报文契约，不保证识别准确率 | 接入视频源后单独评测 |
| 热点断开 | 本机走有线/共享网络，未开移动热点 | 热点掉线后板子重连行为未现场验证 | 用手机热点现场验证，配合断连重连用例 |
| 演示视频录制 | 需人工录屏，本轮未录 | 答辩材料缺一段实拍 | 按第 8 节顺序录 5 分钟 |

## 8. 答辩演示建议顺序（约 5 分钟）

1. `D:\cat\tools\mediamtx\mediamtx.exe deploy\mediamtx\mediamtx.yml`，日志出现 `[RTSP] :8554`、`[HLS] :8888`
2. `ffmpeg -re -stream_loop -1 -i storage\test\pattern.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/cam_bowls`
3. 后台 + 前端起来后，回放页点 16:20 的事件圆点 → 画面起播、缺口块可见、点「▶ evt-xxx.mp4」播事件片段
4. `python simulator\sensor_sim.py --node-id env-01 --illuminance 320 --pir-motion 1` 现场灌数据，首页/环境页看遥测
5. `python scripts\sensor_probe.py --node env-01 --duration 20 --expect illuminance,pir_motion` 当场出“判定：通过”
6. 烟感：`python simulator\sensor_sim.py --node-id smoke-01 --smoke-only --smoke-mv 1800 --count 1` → 事件告警页出现 critical「烟雾异常」

## 9. 结论

本轮在 `main@6ad2f46` 上把「RTSP → MediaMTX → HLS → FFmpeg 分段录像 → recordings 入库 → 前端回放 → 事件片段播放」整条链跑通并留了截图与 JSON 证据；传感器侧用契约报文补上了光照/PIR，探针 20 秒判定通过。自动化用例后端 82、模拟器 59、媒体脚本 23，全通过；共记录 8 个缺陷，已修复 6 个（MediaMTX 启动参数、net-setup 崩溃、net_check 中文解码、前端片段播放入口、seed 假录像、12-24 真录像补登记）。

遗留 BUG-05、BUG-07 不影响功能正确性：BUG-05 只影响「在演示库上重复跑测试」，用临时库即 82 全过；BUG-07 是实时页不播 HLS 的口径问题（当前实时页为原型插画），需要确认是否补 hls.js。老事件缺失的 clip 属于录像覆盖范围之外，需按范围重录才能补。

修补后复核：`PURRWATCH_DB_PATH=storage\test\fresh_after_seed.db` 上后端仍 `82 passed`；演示库清理后 `/api/recordings` 返回 12-24 与 12-25 共 16 段，全部 `available=true`（id 17~26 为补登记，11~16 为原入库）。

## 10. 附录

- 证据目录：`docs/evidence/2026-12-25/`（回放播放截图、片段弹窗截图、`probe_env01.json`、`net_check.json`、`recording_check.json`）
- 执行命令：见第 4、5 节
- 相关文档：`deploy/README.md`、`scripts/README-media.md`、`docs/contracts/mqtt_topics.md`、`docs/contracts/storage_layout.md`
- 本轮代码改动（未提交）：`deploy/mediamtx/mediamtx.yml`、`deploy/net-setup.ps1`、`deploy/README.md`（新增 1.6 节验收自检）、`scripts/net_check.py`、`simulator/sensor_sim.py`、`frontend/src/prototype/console.js`、`backend/app/seed.py`（录像改为扫描真实分段）
- 答辩材料：`docs/PurrWatch-答辩演示.pptx`（13 页，数据与本报告一致）
