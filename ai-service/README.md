> **P1 范围收缩说明（2026-12-28）**：P1 仅负责桌面 PyTorch / 树莓派 NCNN 双运行时与 MQTT/ROI 接入；AI 第一版仅识别“猫”，所有业务消息 `cat_id=null`、`identity=uncertain`，`track_id` 为会话内临时 ID。**事件归属已确认采用行为 A**：food/water/forbidden 的进食、饮水、水盆倾倒和禁区事件由后台“区域+重量融合”生成唯一事件；AI 默认只发 `tracking`/`zone` 与后端未覆盖的纯视觉异常，`feeding.enabled` 和 `anomalies.zone_intrusion.enabled` 默认 false。不会移除或改变后台现有称重、多猫共享、烟感告警与前端称重页面。原有身份/Re-ID 研究代码保留但不启用（见 `docs/P1_INTEGRATION.md`）。

# AI 视觉服务（ai-service）

PurrWatch 的猫检测跟踪与事件识别模块：读取测试视频或 RTSP 摄像头，使用 **YOLO（猫检测）+ ByteTrack（多目标跟踪）**，输出区域进入/离开事件、疑似进食/饮水候选事件与疑似异常事件，通过 MQTT 上报后台。不直接访问数据库、不截取录像片段。

## 当前状态（P1 骨架已完成，P2 核心逻辑已接通，待真实素材调参）

| 能力 | 状态 |
|---|---|
| YAML 配置加载与完整校验（`app/config.py`） | ✅ 已完成，含 `--check-config` |
| 视频文件 / RTSP 读取，抽帧到 `infer_fps`，RTSP 断线重连（`app/sources.py`） | ✅ 已完成 |
| YOLO 猫检测 + ByteTrack 跟踪（`app/detector.py`） | ✅ 已完成，每路独立 tracker |
| 多边形 ROI + 区域状态机（进入确认、离开宽限、共享区域不确定）（`app/zones.py`） | ✅ 已完成 |
| 区域进入/离开事件（行为 A 生产配置默认；进食/饮水事件由后端融合，AI 默认不重复发 `event`） | ✅ 已完成 |
| 个体识别原型（ResNet50 外观特征 + 参考图库，多帧 EMA、阈值+间隔双条件）（`app/identity.py`） | ✅ 已实现，默认关闭，待参考图与真实素材标定阈值 |
| 异常规则：禁入区 / 长时间停留 / 多猫冲突 / 剧烈活动（`app/rules.py`） | ✅ 已实现，阈值待素材标定 |
| MQTT 发布（QoS1、断线重连、未连接时内存暂存）（`app/publisher.py`） | ✅ 已完成 |
| JSONL 回放输出、标注视频（`--dry-run` / `--jsonl` / `--annotated-video`） | ✅ 已完成 |
| 真实摄像头联调、素材评测、多路并发压测、24h 稳定性 | ⏳ 待素材/摄像头到位后执行 |

## 环境

已在本机用 Miniconda 建好隔离环境 `purrwatch`（Python 3.12）：

```powershell
# 直接指定解释器（推荐）
E:\miniconda3\envs\purrwatch\python.exe --version

# 或在 PowerShell 中激活
& E:\miniconda3\shell\condabin\conda-hook.ps1
conda activate purrwatch
```

依赖安装（新机器复现时）：

```powershell
# 1) PyTorch GPU 版（CUDA 12.6 轮子，按本机驱动选择）
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
# 2) 视觉与通信依赖
python -m pip install -r requirements-heavy.txt
# 3) 测试依赖（可选）
python -m pip install -r requirements-dev.txt
```

模型权重：`weights/yolo11n.pt`（RTX 4060 实测约 10.7 ms/帧 ≈ 93.7 FPS，显存约 44 MB）。权重目录不入库。

## 运行（以下命令均在 `ai-service/` 目录执行）

```powershell
# 1) 只校验配置
python -m app.main --config configs\cam_bowls.yaml --check-config

# 2) 离线模式：不连 MQTT，输出 JSONL 文件（正式接入前先用这个自测）
python -m app.main --config configs\cam_bowls.yaml --dry-run --jsonl outputs\cam_bowls.jsonl

# 3) 指定其他测试视频 / 摄像头覆盖 source
python -m app.main --config configs\cam_bowls.yaml --source assets\videos\C001_single_cat_eat.mp4 --dry-run --jsonl outputs\c001.jsonl

# 4) 离线加速 + 输出标注视频（ROI/框/track_id/事件横幅）
python -m app.main --config configs\cam_bowls.yaml --source assets\videos\C001_single_cat_eat.mp4 --realtime false --dry-run --annotated-video outputs\c001_annotated.mp4

# 5) MQTT 模式：连接与后台相同的 Broker（host/port 在 YAML 的 mqtt 段）
python -m app.main --config configs\cam_bowls.yaml

# 6) 只看前 N 帧（调试）
python -m app.main --config configs\cam_bowls.yaml --dry-run --max-frames 30
```

常用参数：

| 参数 | 说明 |
|---|---|
| `--config PATH` | 必填，摄像头 YAML 配置 |
| `--source` | 覆盖配置中的 `source`（视频文件路径或 `rtsp://...`，带协议自动按 RTSP 处理） |
| `--dry-run` | 不连接 MQTT；配合 `--jsonl` 写文件，否则消息打印到标准输出 |
| `--jsonl PATH` | JSONL 输出路径，每行 `{"topic": ..., "payload": {...}}`，与 `demo.py` 格式一致 |
| `--annotated-video PATH` | 输出带 ROI、检测框、track_id、身份与事件横幅的标注视频（帧率 = `infer_fps`） |
| `--realtime true/false` | 文件源是否按原速播放；`false` 用于离线评测 |
| `--max-frames N` | 处理 N 帧后结束（调试） |
| `--log-level` | `DEBUG/INFO/WARNING/ERROR` |
| `--check-config` | 只校验配置并打印摘要 |

退出码：`0` 成功；`2` 配置错误、视频源错误或文件不存在；`130` 用户中断。
日志输出到 `stderr`，标准输出只输出运行统计 JSON（或 `--dry-run` 且未给 `--jsonl` 时的消息 JSONL）。

## 输出契约

主题与字段严格遵循 `docs/contracts/mqtt_topics.md`：

- `pet/ai/{camera_id}/zone`：`camera_id, ts_ms, zone, state, enter/leave, track_id, cat_id, identity, confidence`
  - `zone` 为 `food` / `water` / `forbidden`；`state` 为 `enter` / `leave`
  - 身份未确认 / 多猫同时在同区域：`cat_id="unknown"`, `identity="uncertain"`
- `pet/ai/{camera_id}/event`：`event_id, camera_id, ts_ms, event_type, category, cat_id, identity, confidence, start_ts_ms, end_ts_ms, weight_change_g, meta`
  - 行为 A（默认）：AI 不再发送 `suspected_eating` / `suspected_drinking` / `zone_intrusion` 重复事件；这些由后台根据 `zone` + 重量融合生成。`feeding.enabled` / `anomalies.zone_intrusion.enabled` 仅在无后台的纯视觉离线实验中显式开启，此时才发送对应 `event`（`weight_change_g=null`）。
  - 后端未覆盖的纯视觉异常仍通过 AI `event` 上报：`prolonged_stay` / `cat_conflict` / `abnormal_activity`，`category="anomaly"`；多猫事件（冲突）`cat_id="unknown"`, `identity="uncertain"`，`meta.track_ids` 列出涉及轨迹
  - `event_id` 规则：`evt-{camera_id}-{ts_ms}-{seq:03d}`（同毫秒多个事件递增序号）

时间语义：`ts_ms` 取抽帧时刻的 Unix epoch 毫秒；文件源以本次运行开始时刻为基准按视频 PTS 递增；RTSP 源取抓帧时刻。

## 目录结构

```text
ai-service/
├─ app/
│  ├─ main.py         # 命令行入口
│  ├─ config.py       # YAML 解析、校验、类型化配置
│  ├─ sources.py      # 视频文件 / RTSP 读取与重连
│  ├─ detector.py     # YOLO 猫检测 + ByteTrack
│  ├─ zones.py        # 多边形 ROI、锚点、区域状态机
│  ├─ identity.py     # 个体识别原型（参考图库 + 外观特征）
│  ├─ rules.py        # 异常规则引擎
│  ├─ events.py       # 契约消息体构造、event_id 生成
│  ├─ publisher.py    # MQTT / JSONL 输出
│  ├─ visualize.py    # 标注视频
│  ├─ pipeline.py     # 主流水线编排
│  ├─ video_reader.py # 独立跟踪：本地视频（MP4/AVI）逐帧读取
│  ├─ tracker.py      # 独立跟踪：Ultralytics ByteTrack 封装
│  ├─ visualizer.py   # 独立跟踪：检测框 / Track ID / 帧号 / FPS / 输出视频
│  ├─ tracking_main.py # 独立跟踪：命令行入口（不影响 app/main.py）
│  └─ demo.py         # 原契约样例脚本（保留）
├─ configs/           # cam_bowls.yaml / cam_living.yaml / tracking.yaml / README.md
├─ assets/            # 素材目录结构与 clips_index.csv（大文件不入库）
├─ weights/           # 模型权重（不入库）
├─ tests/             # pytest 单元测试（111 条）
├─ outputs/           # 运行输出（不入库）
├─ requirements-heavy.txt
└─ requirements-dev.txt
```

## 测试

```powershell
# 在 ai-service/ 下执行
python -m pytest tests -q
```

覆盖：配置解析与非法配置、多边形/锚点、区域状态机（确认、宽限、遮挡、丢失、共享、结束 flush）、异常规则（4 条规则、冷却、轨迹重获）、消息体契约字段与 event_id、身份识别降级、以及用假检测器驱动的端到端流水线（区域事件 + 进食候选 + EOS 收尾）。独立视频跟踪部分另有 `test_video_reader.py`、`test_detector.py`、`test_tracker.py`、`test_visualizer.py`、`test_tracking_main.py`。

## 独立视频检测跟踪（YOLO26n + ByteTrack）

独立跟踪入口只做本地视频逐帧检测、ByteTrack 跟踪、可视化与视频保存，不涉及 ROI、进食饮水识别、个体识别或 MQTT，也不会修改原有 `app/main.py` 主服务。当前使用 COCO 训练的 YOLO26n 单类别猫检测权重（`nc=1`、`names={0: 'cat'}`、`classes=[0]`），不复制权重，配置文件直接引用工作区已有 `best.pt`。

ByteTrack 的关联匹配依赖 `lap==0.5.14`（已固定写入 `requirements-heavy.txt`，并已安装到 `purrwatch` 环境；无需升级 torch / CUDA / Ultralytics / OpenCV）。

配置文件：`configs/tracking.yaml`。字段包括 `model_path`、`device`、`classes`、`conf`、`iou`、`imgsz`、`source_video`、`output_video`、`tracker`、`show`、`save`、`line_width`、`show_fps`、`show_frame_index`；相对路径以 `ai-service/` 为基准。默认输入为单猫测试视频 `E:\English file\pet visual model\_ai_work_backup\ai-service\assets\videos\Black and white cat.mp4`（原文件未移动），输出到 `outputs/tracking/black_and_white_cat_tracked.mp4`。

在 `ai-service/` 目录执行：

```powershell
# 1) 实时窗口 + 保存视频（默认配置；窗口内按 P 暂停/继续，按 Q 退出，视频结束自动退出）
E:\miniconda3\envs\purrwatch\python.exe -m app.tracking_main --config configs\tracking.yaml

# 2) 无窗口自动运行并保存视频（适合批量/CI 验证）
E:\miniconda3\envs\purrwatch\python.exe -m app.tracking_main --config configs\tracking.yaml --no-show

# 3) 多猫视频验证（覆盖输入与输出路径）
E:\miniconda3\envs\purrwatch\python.exe -m app.tracking_main --config configs\tracking.yaml --no-show --source "E:\English file\pet visual model\_ai_work_backup\ai-service\assets\videos\Multiple cats.mp4" --output outputs\tracking\multiple_cats_tracked.mp4

# 4) CPU 推理或调试前 N 帧
E:\miniconda3\envs\purrwatch\python.exe -m app.tracking_main --config configs\tracking.yaml --no-show --device cpu --max-frames 30
```

常用参数：

| 参数 | 说明 |
|---|---|
| `--config PATH` | `tracking.yaml` 路径，默认 `configs/tracking.yaml` |
| `--source PATH` | 覆盖配置中的 `source_video`（相对路径以 `ai-service/` 为基准） |
| `--output PATH` | 覆盖配置中的 `output_video`（相对路径以 `ai-service/` 为基准） |
| `--device` | 覆盖配置中的 `device`：`0` / `cuda` / `cuda:N` / `cpu` |
| `--no-show` | 关闭实时窗口（仅按配置保存视频） |
| `--no-save` | 不保存输出视频（仍可实时显示） |
| `--max-frames N` | 最多处理 N 帧（调试用） |

运行结果：标准输出打印一次运行统计 JSON（处理帧数、写出帧数、检测总数、按帧统计的 Track ID、平均 FPS、是否用户 Q 退出等）；错误输出到 `stderr`，配置/视频/权重错误返回码为 `2`。窗口标注包含检测框、`cat` 类别、置信度、`Track ID`、当前帧号与 FPS，`line_width` 可配置。注意 `Track ID` 只保证单次运行内的短期跟踪，不是永久身份；遮挡、漏检后可能发生 ID 切换或新建，这是可接受的跟踪现象。

## 处理逻辑要点

1. **抽帧**：文件源按 `video_fps / infer_fps` 抽帧；RTSP 按墙钟节流，只取最新帧，不积压。
2. **跟踪**：`model.track(persist=True, classes=[15], tracker="bytetrack.yaml")`，每路摄像头独立 Detector 实例，`track_id` 仅在单路单次运行内有效。
3. **区域判定**：锚点默认取猫框底边中点（`bottom_center`），点在多边形内才算进入；`enter_confirm_s` 内持续在区域内才 enter，离开超过 `leave_grace_s` 才 leave；track 消失超 `leave_grace_s` 补发 `leave`（`closed_by="lost"`），视频结束对残留停留补发 `leave`（`closed_by="eos"`）。
4. **进食/饮水候选**：区域 leave 且停留 ≥ `min_dwell_s` 时生成；置信度 = 平均检测置信度 × `confidence_weight` + 停留时长因子 × (1 − `confidence_weight`)；同区域同时出现 ≥2 只猫则整个停留标记 shared，输出不确定身份。
5. **异常规则**（均可单独开关、阈值在 YAML 中，带 `cooldown_s` 冷却）：
   - `zone_intrusion`：进入禁入区停顿达到 `min_dwell_s` 立即上报，不等离开
   - `prolonged_stay`：同一轨迹在 `radius_norm` 半径内累计不动 ≥ `duration_s`
   - `cat_conflict`：≥2 只猫质心距离 ≤ 阈值且至少一只速度 ≥ `min_speed_norm`，持续 `duration_s`
   - `abnormal_activity`：单只猫 EMA 速度 ≥ `speed_norm`，持续 `duration_s`
   - 轨迹中断后重新出现（间隔 > 1.5s）会重置速度，避免瞬移误报
6. **个体识别**（`identity.enabled: true` 且 `assets/refs/{cat_id}/` 有图时启用）：ResNet50 ImageNet 特征，同 track 多帧 EMA + 有效帧数 ≥ `min_frames`，top1 ≥ `top1_threshold` 且 top1−top2 ≥ `margin` 才 `confirmed`；框过小或模糊不参与判定；初始化失败自动降级为 `unknown`，不影响主链路。

## 已知限制与待办

- 真实猫视频/摄像头尚未接入：所有阈值（ROI 坐标、`conf`、识别阈值、异常阈值）目前是示例值，需用 `assets/clips_index.csv` 的素材回归标定。
- 个体识别原型用整图/裁剪图与参考图直接比对，参考图偏场景照时相似度会偏低；阈值未标定前保持 `identity.enabled: false`。
- 目前只实现 `resnet50` 外观特征模型；`osnet_x0_25` 等更轻量方案留待 P3 视效果决定。
- “猫碰倒物品”未做自动识别；进食/饮水只标记为疑似视觉事件，不确认实际摄入量。
- 多路摄像头压测、24h 稳定性、与后台/前端的端到端联调待 P4 执行。
