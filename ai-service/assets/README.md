# AI 视觉测试素材目录说明

本目录存放 AI 视觉服务的本地测试素材。**视频、图片等大文件不入库**（见根目录 `.gitignore`），只提交目录占位文件、`clips_index.csv` 与本说明。

```text
assets/
├─ README.md                  # 本说明
├─ clips_index.csv            # 素材索引模板（待采集清单，逐行补全）
├─ clips_index.example.csv    # 填写示例（只读参考，不参与评测）
├─ videos/                    # 原始测试视频（完整片段，按 clip_id 命名）
├─ clips/                     # 从原视频剪出的单事件短片 / 演示剪辑
└─ refs/                      # 个体识别参考图，每只猫一个子目录
   ├─ cat_a/                  # 目录名必须与后台猫档案的 cat_id 一致
   │  └─ 01_front.jpg         # 建议命名：01_front / 02_left / 03_right / 04_top / 05_back
   └─ cat_b/
```

## 1. 采集要求

- 视频格式：MP4（H.264），横屏 1280×720 及以上，15～25 FPS，单段 30～60 秒
- 机位固定、不要手持晃动；画面需同时拍到猫和食盆/水盆（或禁入区）
- 每段只放一个主事件，事件前留 5 秒、事件后留 5 秒，方便评测时间戳
- 白天与夜间红外分开采集；夜间视频在 `lighting` 列填 `night_ir`
- 命名规则：`C{编号}_{场景}.mp4`，编号与 `clips_index.csv` 的 `clip_id` 对应

## 2. 场景覆盖清单（与 clips_index.csv 的 todo 行一一对应）

| 场景代码 `scene` | 内容 | 主要用途 |
|---|---|---|
| `single_cat_eat` | 单猫在食盆区进食 ≥10s | 区域事件、进食候选、身份 |
| `single_cat_drink` | 单猫在水盆区饮水 ≥10s | 区域事件、饮水候选、身份 |
| `multi_cat_same_frame` | 两只猫同框但不在碗边 | 多目标跟踪、身份 |
| `shared_bowl` | 两只猫共用同一个碗 | 身份不确定策略 |
| `occlusion` | 猫在区域内被遮挡 1～3s | 防抖、不重复 enter/leave |
| `night_ir_eat` | 夜间红外下进食 | 夜间检测召回 |
| `empty_or_human` | 空画面或只有人经过 | 负样本，不应产生事件 |
| `forbidden_zone` | 猫进入禁入区 | `zone_intrusion` |
| `cat_conflict` | 两只猫近距离追逐/对峙 | `cat_conflict` |
| `strenuous_activity` | 单猫剧烈跑动 | `abnormal_activity` |
| `prolonged_stay` | 猫在小范围长时间趴卧不动 | `prolonged_stay`（可用短于阈值的视频配合测试） |
| `short_walkby` | 猫从碗区快速路过，停留 < 5s | 负样本，不应产生进食/饮水事件 |

## 3. 参考图要求（`refs/{cat_id}/`）

- 每只猫 3～5 张：正面、左侧、右侧、俯视、背面（至少包含正面与侧面）
- 单张只出现一只猫，光线充足、无遮挡、主体占画面 1/3 以上，JPG/PNG
- 目录名即 `cat_id`，与后端猫档案保持一致；改档案后只需增删图片
- P3 开放个体识别后，`configs/*.yaml` 中 `identity.enabled: true` 即读取本目录

## 4. clips_index.csv 字段说明

| 字段 | 说明 | 示例 |
|---|---|---|
| `clip_id` | 素材唯一编号，同时用于文件名 | `C001` |
| `file` | 相对 `ai-service/` 的路径 | `assets/videos/C001_single_cat_eat.mp4` |
| `camera_id` | 摄像头编号，与契约一致 | `cam_bowls` |
| `scene` | 场景代码，见上表 | `single_cat_eat` |
| `lighting` | `day` / `low_light` / `night_ir` | `day` |
| `width` / `height` / `fps` / `duration_s` | ffprobe 读取的视频参数，录制后补全 | `1280` / `720` / `25` / `42.5` |
| `cat_count` | 画面中猫的数量 | `1` |
| `cat_truth` | 真实身份，多只用 `;` 分隔，无猫填 `none` | `cat_a;cat_b` |
| `expected_events` | 期望事件，多个用 `;` 分隔。区域事件格式 `zone_enter:<zone>` / `zone_leave:<zone>`，业务事件用契约 event_type，无事件填 `none` | `zone_enter:food;zone_leave:food;suspected_eating` |
| `event_start_s` / `event_end_s` | 主事件在视频内的起止秒数（相对片段起点） | `12.0` / `30.5` |
| `usable_for` | 适用评测项，`;` 分隔：`zone` / `feeding` / `identity` / `anomaly` / `negative` / `night` / `multi_cat` / `robustness` | `zone;feeding;identity` |
| `status` | `todo`（计划采集）→ `recorded`（已录制/下载）→ `indexed`（参数和标注已填）→ `verified`（复核通过） | `indexed` |
| `notes` | 备注（机位、干扰、特殊说明） | `事件前留 5s` |

> 用法：先按 `clips_index.csv` 的 12 条计划逐行采集；录好后把视频放进 `videos/`，用 ffprobe 补齐参数、填上事件起止秒，把 `status` 改为 `indexed`。评测脚本（P2/P3 实现）只读取 `status=verified/indexed` 且 `usable_for` 匹配的行。
