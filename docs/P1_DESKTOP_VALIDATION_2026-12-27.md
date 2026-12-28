# PurrWatch P1 桌面验证记录

日期：2026-12-27（本机时间）
历史记录：以下为旧 P1 草案（`purrwatch_p1_review`，分支 `integration/p1-mqtt-dual-runtime`，基线 `7b86d7c`）的桌面 AI dry-run 记录；其中后端/前端去称重改动已在 2026-12-28 范围收缩中撤回，当前范围见 `docs/P1_INTEGRATION.md` 与 `docs/P1_TEAM_HANDOFF_2026-12-28.md`。

## P1.1 — Windows 环境与模型检查

- Git 工作区检查时干净；`origin` 指向本地 `purrwatch_p1_integration.bundle`，不代表 GitHub 远端。
- 默认 `python` 是 `E:\python\3.12.8\python.exe`，没有 PyTorch/Ultralytics。未安装依赖，改用已有环境 `E:\miniconda3\envs\purrwatch\python.exe`。
- Python 3.12.16；PyTorch 2.14.1+cu126，`torch.cuda.is_available() == True`；GPU 为 NVIDIA GeForce RTX 4060 Laptop GPU。
- Ultralytics 8.4.253、OpenCV 5.1.0、PyYAML 6.0.5、Paho MQTT 均可导入。
- 原权重 `E:\English file\pet visual model\runs\cat_detection\yolo26n_coco\weights\best.pt` 存在，大小 5,451,909 bytes；Ultralytics 加载确认 `task=detect`、`names={0: 'cat'}`、单类别。
- `python -m app.main --config configs/p1_cam_bowls.yaml --check-config` 通过；模板仍使用占位权重 `weights/yolo26n_cat.pt`，未修改模板。

## P1.2 — 真实猫视频与桌面输出

使用独立本地配置 `ai-service/outputs/p1_local.yaml`，指向上述原权重及 `test_videos/test_mini.mp4`，身份关闭，离线 dry-run。运行命令：

```powershell
python -m app.main --config outputs/p1_local.yaml --source "E:\English file\pet visual model\test_videos\test_mini.mp4" --dry-run --jsonl outputs/p1_desktop_100f.jsonl --annotated-video outputs/p1_desktop_100f.mp4 --max-frames 100
```

实测结果：100 个处理帧、183 个检测、14 条区域消息、2 条业务事件（`suspected_eating` 和 `zone_intrusion`），运行耗时 9.0 秒；13 个 tracking 空帧也被发布。JSONL 共 116 行：100 tracking、14 zone、2 event。标注视频大小 6,573,343 bytes。

格式检查结果：所有时间戳为正整数 Unix 毫秒；所有检测 bbox 为归一化 xywh 且各值在 0–1；检测的 `cat_id=null`、`identity=uncertain`；事件 `weight_change_g=null`。本次有真实画面检测结果，但使用的是模板占位 ROI，业务事件只证明链路能运行，不代表 ROI 位置或行为判断准确率。

测试结果：

- `tests/test_p1_adapter.py` 与正式权重保护测试：7 passed。
- AI 全量回归：413 passed in 11.48s。

生成文件保留在 `ai-service/outputs/`，属于本机验证产物，不纳入 Git。

## 尚未完成（截至 2026-12-27 桌面验证时）

- P1.3：Pi 实板摄像头、LCD、NCNN 运行时及性能验证。本机不能代替树莓派实机。
- P1.4：组内 Broker/Backend/Frontend 网络端到端联调。当前 dry-run 没连接 MQTT Broker。
- P1.5：汇总各方实际签字和最终验收。

> 后续更新（2026-12-28）：Pi 实机功能验证及本机 Docker 本地栈联调曾在旧草案中补做，但旧的前端/后端去称重改动已撤回；当前范围收缩分支仍需在最新 main 环境重新完成端到端验收与签字，详见 `docs/P1_TEAM_HANDOFF_2026-12-28.md`。
