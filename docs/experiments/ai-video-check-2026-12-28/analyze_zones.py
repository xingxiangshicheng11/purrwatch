"""在 detect_videos.py 的检测结果上叠加「盆区 ROI」，判定每个视频里猫的接触区域，
产出「有没有猫 / 几只 / 是否处于食盆区或水盆区」的结论。ROI 为人工按原视频画面标定的
归一化矩形（x, y, w, h），只用于这批本地素材的自测，不代表产品默认 ROI。

判定口径与 ai-service/app/zones.py 一致：锚点取猫框底边中点（bottom_center），
锚点落在矩形内即算「在该区域」，再按连续命中帧数去抖。
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2

OUT = Path(__file__).resolve().parent / "out"
ROOT = Path(r"D:\cat")

# 归一化盆区：food = 食盆/猫粮盘，water = 水盆/水龙头出水口
ZONES = {
    "3.mp4": {"food": [0.34, 0.33, 0.19, 0.18]},
    "7.mp4": {"water": [0.40, 0.28, 0.18, 0.34]},
    "eat.mp4": {"food": [0.10, 0.60, 0.80, 0.40]},
}
MIN_HIT_FRAMES = 3
EVIDENCE_T = {"3.mp4": 5.0, "7.mp4": 6.0, "eat.mp4": 55.0, "1.mp4": 7.0, "2.mp4": 8.0}


def point_in_rect(point: tuple[float, float], rect: list[float]) -> bool:
    x, y = point
    left, top, w, h = rect
    return left <= x <= left + w and top <= y <= top + h


def covers(bbox: list[float], rect: list[float]) -> bool:
    """盆区中心点落在猫框内：猫贴得很近、把盆挡住时锚点法会漏判，用这条兜底。"""
    bx, by, bw, bh = bbox
    cx, cy = rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
    return bx <= cx <= bx + bw and by <= cy <= by + bh


def analyze(video: str, data: dict) -> dict:
    zones = ZONES.get(video, {})
    hits = {z: 0 for z in zones}
    anchor_hits = {z: 0 for z in zones}
    cover_hits = {z: 0 for z in zones}
    first = {}
    for s in data["samples"]:
        for z, rect in zones.items():
            in_anchor = in_cover = False
            for d in s["det"]:
                bx, by, bw, bh = d["bbox"]
                anchor = (bx + bw / 2.0, by + bh)
                if point_in_rect(anchor, rect):
                    in_anchor = True
                if covers(d["bbox"], rect):
                    in_cover = True
            if in_anchor or in_cover:
                hits[z] += 1
                first.setdefault(z, s["t"])
            if in_anchor:
                anchor_hits[z] += 1
            if in_cover:
                cover_hits[z] += 1
    verdict = "没有猫"
    if data["max_cats_at_once"] >= 1:
        verdict = "有猫 · 只是出现"
        if any(v >= MIN_HIT_FRAMES for v in hits.values()):
            parts = [f"{'食盆区' if z == 'food' else '水盆区'} {v} 帧" for z, v in hits.items() if v >= MIN_HIT_FRAMES]
            verdict = "有猫 · 位于" + " / ".join(parts)
    return {
        "video": video,
        "size": data["size"],
        "duration_s": data["duration_s"],
        "sampled_frames": data["sampled_frames"],
        "frames_with_cat": data["frames_with_cat"],
        "cat_frame_ratio": data["cat_frame_ratio"],
        "max_cats_at_once": data["max_cats_at_once"],
        "unique_tracks": data["unique_tracks"],
        "zone_hits": hits,
        "zone_hits_anchor": anchor_hits,
        "zone_hits_cover": cover_hits,
        "zone_first_s": first,
        "verdict": verdict,
        "multi_cat": data["max_cats_at_once"] >= 2,
    }


def evidence(video: str) -> None:
    t = EVIDENCE_T.get(video)
    if t is None:
        return
    cap = cv2.VideoCapture(str(ROOT / video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(fps * t))
    ok, img = cap.read()
    cap.release()
    if not ok:
        return
    h, w = img.shape[:2]
    for z, rect in ZONES.get(video, {}).items():
        x, y, bw, bh = [int(rect[0] * w), int(rect[1] * h), int(rect[2] * w), int(rect[3] * h)]
        color = (60, 200, 120) if z == "food" else (40, 150, 240)
        cv2.rectangle(img, (x, y), (x + bw, y + bh), color, 2)
        cv2.putText(img, z, (x + 4, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
    cv2.imwrite(str(OUT / f"{video.split('.')[0]}_zones.jpg"), img)


def main() -> None:
    res = {}
    for js in sorted(OUT.glob("*.json")):
        if js.name == "summary.json" or js.name == "behaviors.json":
            continue
        data = json.loads(js.read_text(encoding="utf-8"))
        r = analyze(data["video"], data)
        res[data["video"]] = r
        evidence(data["video"])
        print(data["video"], r["verdict"], r["zone_hits"], flush=True)
    (OUT / "behaviors.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
