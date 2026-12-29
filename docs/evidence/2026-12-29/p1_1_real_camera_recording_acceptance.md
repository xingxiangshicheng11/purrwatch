# P1.1 真实摄像头录像与自动登记验收证据（2026-12-29）

- 验收来源：用户 Windows P1.1 部署主机 + 真实树莓派摄像头实机复测反馈。
- 视频源：真实树莓派 **OV5647 摄像头** RTSP 流（MediaMTX `cam_bowls` 路径）。
- 说明：本文件仅保存脱敏后的文字验收记录，**不包含**录像 MP4、数据库文件、日志原文、密码或 Token。
- 历史基线说明：本证据记录的是合并 `team/main@c895cd9` 前、基于 `b23fc2d` 的 2026-12-29 实机测试结果，原事实与日期保持不变。合并后团队主干已实现连续自动录像、分段增量登记、当天回放与刷新（#54/#55/#56，属团队主干成果，见 `docs/test_report_2026-12-29.md`）；团队验证与 P1.1 新环境实机复验分开记录，不将全部实机项标记为通过。

## 1. 录像依赖与诊断

- Windows 初始缺少 FFmpeg、ffprobe；录像 Python 环境缺少 `httpx`。
- 安装 FFmpeg 后，`scripts/media_pipeline.py` 成功录制真实摄像头视频。
- 安装 `httpx` 后自动登记验证成功。
- Windows 录像依赖安装及诊断（`install.ps1 -WithRecording` / `diagnose.ps1 -WithRecording`）已通过相关检查。

## 2. 录制与登记结果

| 项目 | 观测结果 |
|---|---|
| 第一次录制 | 120 秒，生成 2 段 MP4；首次自动登记因缺少 `httpx` 失败，安装 `httpx` 后通过现有 `POST /api/recordings` API 手动补登记成功 |
| 第二次录制 | 30 秒，生成 1 段 MP4；脚本自动登记成功，输出 `recordings 入库 1/1 段` |
| `GET /api/recordings?camera_id=cam_bowls` | 返回 3 条记录，全部 `status=ready`、`available=true` |
| 合计 | 总录像时长 150 秒，总大小 29.79 MB |

## 3. 网络断联与自动恢复观测

- 网络断联后 launcher PID 保持 **6707**。
- 摄像头、FFmpeg、AI 及心跳均自动恢复。
- 观察到 **publisher 重启计数 96**；后续考虑长时间断网重试退避优化（本轮未修改 launcher）。

## 4. 当时尚未完成项（历史状态，基于 `b23fc2d`）

- 连续自动录像：当时（`b23fc2d`）待组员完善，仅支持手动运行 `scripts/media_pipeline.py` 并在录制结束后登记；同步 `team/main@c895cd9` 后已由团队主干 #56 实现（团队主干成果；P1.1 新环境实机复验待做，未直接标记实机通过）。
- 当天前端回放：当时（`b23fc2d`）未执行/待组员完善，不虚构结果；同步后已由团队主干 #50/#54/#55 实现（团队验证见 `docs/test_report_2026-12-29.md`；P1.1 新环境实机复验待做）。
