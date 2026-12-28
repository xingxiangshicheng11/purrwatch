"""对本地 1-7.mp4 / eat.mp4 跑 P1 的猫检测 + ByteTrack 跟踪，产出逐视频的
「有没有猫 / 最多几只 / 轨迹数量 / 每帧归一化框」结果，供前端回放页做演示与核对。

只做视觉检测与跟踪，不做身份识别（与 P1 口径一致：cat_id=null、identity=uncertain）。
用法：python detect_videos.py [--fps 1] [--limit N]
产物：out/<video>.json、out/summary.json、out/<video>_annot.jpg
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
from ultralytics import YOLO

ROOT = Path(r"D:\cat")
OUT = Path(__file__).resolve().parent / "out"
VIDEOS = ["1.mp4", "2.mp4", "3.mp4", "4.mp4", "5.mp4", "6.mp4", "7.mp4", "eat.mp4"]
COCO_CAT = 15


def run(video: str, fps: float, model: YOLO, imgsz: int = 640, conf: float = 0.25) -> dict:
    path = ROOT / video
    cap = cv2.VideoCapture(str(path))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    step = max(1, round(src_fps / fps))
    samples = []
    tracks: dict[int, dict] = {}
    frames = 0
    frames_with_cat = 0
    max_multi = 0
    annotated = False
    idx = 0
    t0 = time.time()
    while idx < total:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            break
        res = model.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=[COCO_CAT],
            conf=conf,
            imgsz=imgsz,
            verbose=False,
        )[0]
        frames += 1
        dets = []
        boxes = res.boxes
        if boxes is not None and len(boxes):
            xyxy = boxes.xyxy.cpu().numpy()
            cfs = boxes.conf.cpu().numpy()
            ids = boxes.id.cpu().numpy() if boxes.id is not None else [None] * len(xyxy)
            for (x1, y1, x2, y2), c, tid in zip(xyxy, cfs, ids):
                tid = int(tid) if tid is not None else None
                dets.append(
                    {
                        "track_id": tid,
                        "bbox": [
                            round(float(x1) / w, 4),
                            round(float(y1) / h, 4),
                            round(float(x2 - x1) / w, 4),
                            round(float(y2 - y1) / h, 4),
                        ],
                        "conf": round(float(c), 3),
                    }
                )
                if tid is not None:
                    tr = tracks.setdefault(tid, {"first_s": round(idx / src_fps, 1), "frames": 0, "best_conf": 0.0})
                    tr["frames"] += 1
                    tr["best_conf"] = max(tr["best_conf"], round(float(c), 3))
            if not annotated and len(dets) >= 2:
                ann = res.plot()
                cv2.imwrite(str(OUT / f"{video.split('.')[0]}_annot.jpg"), ann)
                annotated = True
        if dets:
            frames_with_cat += 1
            max_multi = max(max_multi, len(dets))
        samples.append({"t": round(idx / src_fps, 2), "n": len(dets), "det": dets})
        idx += step
    cap.release()
    return {
        "video": video,
        "size": [w, h],
        "src_fps": round(src_fps, 2),
        "duration_s": round(total / src_fps, 2) if src_fps else None,
        "sampled_frames": frames,
        "frames_with_cat": frames_with_cat,
        "cat_frame_ratio": round(frames_with_cat / frames, 3) if frames else 0.0,
        "max_cats_at_once": max_multi,
        "unique_tracks": len(tracks),
        "tracks": tracks,
        "elapsed_s": round(time.time() - t0, 1),
        "samples": samples,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 个视频，0 表示全部")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    model = YOLO("yolo11n.pt")
    videos = VIDEOS[: args.limit] if args.limit else VIDEOS
    summary = {}
    for v in videos:
        r = run(v, args.fps, model)
        (OUT / f"{v.split('.')[0]}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        summary[v] = {
            k: r[k]
            for k in (
                "size",
                "duration_s",
                "sampled_frames",
                "frames_with_cat",
                "cat_frame_ratio",
                "max_cats_at_once",
                "unique_tracks",
                "elapsed_s",
            )
        }
        print(v, summary[v], flush=True)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
