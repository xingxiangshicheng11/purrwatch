# AI 服务骨架

当前提供可运行的事件 demo 与区域判断工具，用于对齐 MQTT 事件契约。

第一版识别范围：**只检测并跟踪“猫”**，支持多只猫同框时分别输出检测框和临时 `track_id`，但不做多猫个体身份识别；`cat_id` 固定为 `null`、`identity` 固定为 `uncertain`，前端标签显示“猫”或“猫 #track_id”。参考图特征比对/个体识别为后续扩展，不进入第一版验收。

后续接入真实视频时：

1. 使用 `sources.py` 抽象视频文件/RTSP 读取
2. 在 `detector.py` 接入 YOLO 猫检测与 ByteTrack 跟踪（只输出类别“猫”、检测框与 `track_id`）
3. 在 `zones.py` 配置食盆、水盆、禁入区域 ROI
4. 将区域进入/离开与以下事件通过 MQTT 发布：
   - `pet/ai/{camera}/zone`
   - `pet/ai/{camera}/event`
   - `pet/ai/{camera}/tracking`（实时检测框与 `track_id`）

运行 demo：

```powershell
..\.venv\Scripts\python.exe ai-service\app\demo.py --camera cam_bowls
```

重型依赖（OpenCV、Ultralytics、PyTorch）当前未安装，`requirements-heavy.txt` 中列出供后续接入时使用。
