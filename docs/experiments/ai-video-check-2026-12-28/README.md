# 本地素材 AI 识别实测（1–7.mp4 / eat.mp4）

用 `ai-service` 同一套链路（YOLO 猫检测 + ByteTrack + 归一化盆区锚点）对本地 8 个视频跑一遍，
验证前端回放里能看到「有没有猫 / 猫在喝水还是进食 / 有没有多只」。

## 脚本

| 文件 | 作用 |
|---|---|
| `detect_videos.py` | 逐视频 1 fps 采样，`YOLO11n`（COCO cat=15）+ `model.track`（ByteTrack），输出逐帧归一化框到 `out/*.json` |
| `analyze_zones.py` | 叠加人工标定的盆区 ROI，按 `ai-service/app/zones.py` 的锚点口径（bbox 底边中点，另加「盆区中心落入猫框」的兜底）判定每个视频的结论，输出 `out/behaviors.json` |

运行（需要 `ultralytics` + `opencv-python`）：

```bash
python detect_videos.py      # 约 25 秒（CPU）
python analyze_zones.py
```

## 结果

见 `out/behaviors.json`，汇总（判定口径与限制的完整说明在 `docs/P1_FRONTEND_FIX_2026-12-28.md` 第 2 节）：

- 1.mp4 / 2.mp4：多猫（3 只），只是出现，未进盆区
- 3.mp4：2 只，其中 1 只进过食盆区（10 帧）
- 4.mp4 / 5.mp4：没有猫（负样本，32 / 40 帧全零）
- 6.mp4：金毛犬素材，40 帧里 2 帧误检成猫（5%），需要帧级去抖
- 7.mp4：猫在水龙头出水口下方，水盆区命中 15 帧
- eat.mp4：近景进食，食盆区命中 136 帧

`out/*_zones.jpg`、`out/*_annot.jpg` 是带盆区 / 检测框的证据帧；`grid*.png` 是标定 ROI 时用的坐标网格截图。

这些 ROI 只服务这批素材，不代表产品默认 ROI（默认值在 `backend/app/seed.py`）。
