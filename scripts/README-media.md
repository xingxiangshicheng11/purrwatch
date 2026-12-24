# 录像 / 事件片段 / 录像清理脚本（FFmpeg）

`scripts/media_pipeline.py` 负责三件后端没有进程去做的事：**分段录像**、**按事件时间截片段**、**清超期录像**。
目录和命名严格按 `docs/contracts/storage_layout.md`：

```
storage/recordings/{camera_id}/{YYYY-MM-DD}/{camera_id}_{YYYYMMDD_HHMMSS}.mp4   # 普通录像，1~2 分钟一段，留 7 天
storage/clips/{event_id}.mp4                                                   # 事件片段，不随录像清理删除
```

本文所有命令和数字都是 2026-12-24 在本机实测（Windows 11 + Python 3.13.16 + ffmpeg 9.1 Gyan build + Mosquitto 2.1.x）。

---

## 0. 前置：FFmpeg

本机原本没有 ffmpeg，装法（已装好，重装才需要）：

```powershell
winget install --id Gyan.FFmpeg -e --silent
```

装完 **PATH 只对新开终端生效**。旧终端里 `ffmpeg` 仍是"找不到"，所以脚本里做了兜底：`PATH` 找不到时会自动去
`%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_*\ffmpeg-*\bin\` 找。也可以显式指定：

```powershell
python scripts\media_pipeline.py --ffmpeg "C:\Users\er202\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin\ffmpeg.exe" list
```

验证：

```powershell
ffmpeg -version      # 新终端里应打印 9.1-full_build
```

---

## 1. 造一段测试视频（没有摄像头时用）

```powershell
python scripts\media_pipeline.py testvideo --out storage\test\pattern.mp4 --duration 120
```

实测输出：`[ok] 测试视频：...\pattern.mp4  时长 120.0s`（640×360、25fps、h264，约 10.5 MB）。

---

## 2. 分段录制

```powershell
# 文件源：按 120 倍速读完，得到"已经录好的 90 秒、3 段"
python scripts\media_pipeline.py record --source storage\test\pattern.mp4 --camera-id cam_bowls --segment 30 --duration 90

# 文件源想当"实时摄像头"用：加 --realtime，墙钟时间和录像时间才对得上（演示录制事件必须加）
python scripts\media_pipeline.py record --source storage\test\pattern.mp4 --camera-id cam_bowls --segment 30 --duration 120 --realtime

# 真摄像头（RTSP）：录到 Ctrl+C 为止，每 60 秒一段
python scripts\media_pipeline.py record --source rtsp://192.168.1.20:554/stream1 --camera-id cam_living --segment 60
```

参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--source` | 必填 | 本地文件路径或 `rtsp://` 地址 |
| `--camera-id` | `cam_bowls` | 目录名里的摄像头编号，契约里的 camera_id |
| `--segment` | 60 | 每段秒数，契约建议 60~120 |
| `--duration` | 0 | 总时长，0 = 录到源结束或 Ctrl+C |
| `--realtime` | 关 | 文件源按实时速度读（`-re`），墙钟≈录像时间 |

实测输出（每次录制都会打印可入库的行）：

```json
{"file_path": "storage/recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123453.mp4", "start_ts_ms": 1798086893207, "end_ts_ms": 1798086923207, "duration_s": 30.0, "size_mb": 2.51}
{"file_path": "storage/recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123523.mp4", "start_ts_ms": 1798086923207, "end_ts_ms": 1798086953207, "duration_s": 30.0, "size_mb": 2.53}
```

`file_path` 是相对 `storage/` 的路径，正好是 `recordings` 表 `file_path` 字段该填的值。

### 侧车文件 `segments.csv`（重要）

每录完一次，会在当天的目录里追加一段记录。**时间以它为准，不靠猜文件 mtime**：

```
#run,1798086893207,30
cam_bowls_20261224_123453.mp4,1798086893207,1798086923207
cam_bowls_20261224_123523.mp4,1798086923207,1798086953207
```

- `#run` 行 = 一次录制（起始毫秒 + 分段秒数）。同一天录好几次时，靠它把不同次的段分开；
- 后面每行 = 该段的绝对起止时间。

### 坑：`-strftime 1` 在这个 ffmpeg 上不能用

最初按常规写法用 `-strftime 1` 让 ffmpeg 直接吐出 `{camera_id}_{YYYYMMDD_HHMMSS}.mp4`，结果**只生成一个 0.08 秒的空壳文件**（2 帧、19 KB），复现三次都一样。对照组（顺序命名 + `-segment_time 30`）正常出 3 段。
所以现在改成：先用 `.tmp_seg_%03d.mp4` 顺序命名录制，同时让 ffmpeg 写 `-segment_list csv` 拿到每段真实起止秒数，录完再按契约改名。改代码时不要退回到 `-strftime`。

---

## 3. 按事件时间截片段

后台给的事件里有 `start_ts_ms`，直接拿来截：

```powershell
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id evt-cd4fcb3c78 --start-ts-ms 1798086905423 --duration 60
```

实测输出：

```json
{"event_id": "evt-cd4fcb3c78", "range_start_ts_ms": 1798086905423, "range_end_ts_ms": 1798086965423,
 "segments_used": ["cam_bowls_20261224_123453.mp4", "cam_bowls_20261224_123523.mp4", "cam_bowls_20261224_123553.mp4"],
 "clip_path": "storage/clips/evt-cd4fcb3c78.mp4", "clip_duration_s": 62.32, "size_mb": 5.24}
```

三件它自己处理掉的事：

1. **跨段拼接**：事件 60 秒，横跨 3 个分段，脚本先逐段 `-ss/-t` 切好，再用 concat 拼成一条（同源同参数，`-c copy` 不掉画质）。早期版本只截单段，会被分段边界截断成 30 秒。
2. **同一次录制**：同一天录了多次、时间上互相穿插时，靠 `segments.csv` 的 `#run` 标记只挑覆盖该时间的那一次，不会把两次录制的画面拼在一起。
3. **范围不足会明说**：录像只覆盖了一部分时打印
   `[!] 录像只覆盖了 47.1s / 60.0s，片段会短一些`，不会假装成功。

不给 `--start-ts-ms` 时用最后一段 + `--offset-s`（默认 0）：

```powershell
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id evt-demo --duration 15
```

---

## 4. 清理超期录像

默认是**演练**，只列不删；加 `--apply` 才真删：

```powershell
python scripts\media_pipeline.py cleanup --days 7            # 演练
python scripts\media_pipeline.py cleanup --days 7 --apply    # 真删
```

实测（把一段录像的 mtime 改成 9 天前）：

```
保留 7 天，找到 1 个超期录像，合计 2.51 MB
  - storage\test\iso\recordings\cam_bowls\2026-12-24\cam_bowls_20261224_123416_817.mp4
[dry-run] 未删除。确认真删加 --apply
```

加 `--apply` 后：`[ok] 已删除 1/1 个文件；clips/、snapshots/、reference_images/ 未动`。
删完会顺手清掉 `segments.csv` 里对应的行、以及变空的日期目录。

规则与后台 `recording_manager.cleanup_expired_recordings` 一致：**只看 `storage/recordings/**/*.mp4` 的 mtime**，`clips/`、`snapshots/`、`reference_images/` 一律不碰。保留天数要和后台设置 `recording_retention_days`（默认 7，环境变量 `PURRWATCH_RECORDING_RETENTION_DAYS`）保持一致。

真跑起来建议挂计划任务（每小时一次）：

```powershell
schtasks /create /tn "PurrWatch-录像清理" /tr "python D:\cat\purrwatch\scripts\media_pipeline.py cleanup --days 7 --apply" /sc hourly
```

> 这条命令本机**没实测**过（涉及改系统计划任务），要用请自己确认后再执行。

---

## 5. 看一眼存了什么

```powershell
python scripts\media_pipeline.py list
```

实测输出（清理后的真实 storage）：

```
录像（4 个）
  recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123453.mp4     2.51 MB  30.0s
  recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123523.mp4     2.53 MB  30.0s
  recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123553.mp4     2.51 MB  30.0s
  recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123623.mp4     2.53 MB  30.0s

事件片段（3 个）
  clips/evt-cd4fcb3c78.mp4                                         5.24 MB  62.32s
```

---

## 6. 和后台串起来（实测过的端到端）

跑通链路一共四步，全程真进程、真 MQTT、真 HTTP：

```powershell
# 终端 1：后台（只读库、开 MQTT 订阅）
$env:PURRWATCH_MQTT_ENABLED="true"; cd backend; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 终端 2：先实时录 120 秒（后台在旁边跑着）
python scripts\media_pipeline.py record --source storage\test\pattern.mp4 --camera-id cam_bowls --segment 30 --duration 120 --realtime

# 终端 2（另开）：录制进行到约 70 秒时发一条异常事件
python simulator\ai_event_sim.py --scenario anomaly --event-type anomaly_cat_conflict --step-delay 0.2

# 查最新事件，拿到 id 和 start_ts_ms，再截片段
curl "http://127.0.0.1:8000/api/events?camera_id=cam_bowls"
python scripts\media_pipeline.py clip --camera-id cam_bowls --event-id <事件id> --start-ts-ms <该事件的start_ts_ms> --duration 60
```

实测结果（事件 `evt-cd4fcb3c78`）：

| 请求 | 结果 |
| --- | --- |
| `GET /api/events/evt-cd4fcb3c78/clip` | `{"available":true,"clip_url":"/api/events/evt-cd4fcb3c78/clip/file","message":"clip ready"}` |
| `GET /api/events/evt-cd4fcb3c78/clip/file` | HTTP 200，`video/mp4`，5 494 815 字节 |

也就是说：事件入库 → 截片段落盘 → 前端/接口能播，这条链路是通的。

注意事件时间关系：`ai_event_sim` 造的异常事件时长 60 秒，`start_ts_ms = 发送时刻 - 60s`。
所以录制必须**早于发送 60 秒以上**开始，并且用 `--realtime`；不加 `--realtime` 时文件秒秒读完，墙钟和录像时间对不上，`start_ts_ms` 会落在录像范围外（脚本会直接报错说明范围和目标值）。

---

## 7. 单测

```powershell
python -m pytest scripts\tests -q --no-header -p no:cacheprovider
```

实测 `16 passed in 0.06s`。覆盖：文件名时间解析（含同秒重录的 `_817` 后缀）、`segments.csv` 的 run 标记、跨次录制的分组、run 覆盖度择优、超期筛选（只删 recordings 不碰 clips）、`collect_segments` 读侧车。

---

## 8. 已知限制（如实写，别当成 bug 修）

1. **`-c copy` 按关键帧切**，片段起点可能比请求时间早 0~2 秒（实测 60 秒请求得到 62.32 秒）。为了不掉画质没做重编码；真要帧级准确得改成 `-c:v libx264` 重编码，代价是慢和体积变大。
2. **本脚本只写文件，不写 `recordings` 表**。库里 `recordings` 的 `file_path`/`start_ts_ms`/`end_ts_ms` 现在只有种子数据，真实录制产生的行需要后台（录制服务）来接：脚本已经把该入库的字段按 JSON 打出来了，接的时候照抄即可。这块属于 backend 模块，我没动。
3. **没有磁盘水位保护**：写满磁盘前不会自动删。答辩/演示够用，长期跑要加阈值判断。
4. **RTSP 断流不自动重连**。ffmpeg 进程会退出（退出码 1），脚本打印已录到的段就返回；重连得靠外层循环或计划任务重拉。

---

## 9. 排错

| 现象 | 原因 / 处理 |
| --- | --- |
| `找不到 ffmpeg` | 新开终端，或用 `--ffmpeg <完整路径>`；winget 装的是 9.1 |
| 只生成一个 0.08 秒的空壳 mp4 | 用了 `-strftime 1`，改回顺序命名 + `-segment_list csv`（脚本已改好，别退回去） |
| `时间戳 ... 不在任何录像段内` | 事件时间落在录像范围外：检查录制是否 `--realtime`、是否早于事件发送 60 秒以上 |
| `[!] 录像只覆盖了 x/y s，片段会短一些` | 正常提示：录像本来就短于请求时长 |
| concat 报 `Impossible to open ...` | concat 列表里用了相对路径；脚本已改成绝对路径，自己改写时注意 |
| `pytest` 卡住不动 | 这是早年 `test_subscribe.py` 顶层 `loop_forever()` 的老问题，测试目录别放常驻脚本 |
