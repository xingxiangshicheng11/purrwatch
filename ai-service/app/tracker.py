"""Ultralytics ByteTrack 跟踪封装（独立视频跟踪入口使用）。

- 复用 `Detector` 的模型加载与 `model.track(persist=True, tracker="bytetrack.yaml")`
- 同一个 Tracker 实例必须连续处理同一视频的所有帧，禁止每帧重新创建模型/跟踪器
- track_id 只在单次运行、单路视频内有效，不代表永久身份；遮挡后可能变化
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .detector import Detector


@dataclass(frozen=True)
class TrackedObject:
    """单帧中的一个跟踪目标。"""

    bbox: tuple[float, float, float, float]  # 原图像素坐标 x1, y1, x2, y2
    confidence: float
    class_id: int
    class_name: str
    track_id: int | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "bbox": [round(v, 2) for v in self.bbox],
            "confidence": round(self.confidence, 4),
            "class_id": self.class_id,
            "class_name": self.class_name,
            "track_id": self.track_id,
        }


class ByteTrackTracker:
    """封装一个 `Detector` 实例，输出统一格式的跟踪结果。"""

    def __init__(
        self,
        weights: str | Path | None = None,
        *,
        device: str | int = "cuda",
        imgsz: int = 640,
        conf: float = 0.25,
        iou: float = 0.7,
        classes: Sequence[int] = (0,),
        tracker: str = "bytetrack.yaml",
        max_det: int = 100,
        min_box_px: float = 0.0,
        class_names: Mapping[int, str] | None = None,
        detector: Detector | None = None,
    ) -> None:
        if detector is None:
            if weights is None:
                raise ValueError("weights 不能为空")
            detector = Detector(
                weights=weights,
                device=device,
                imgsz=imgsz,
                conf=conf,
                iou=iou,
                max_det=max_det,
                classes=classes,
                min_box_px=min_box_px,
                tracker=tracker,
                class_names=class_names,
            )
        self.detector = detector
        self._class_names = {0: "cat"}
        if class_names:
            self._class_names.update({int(k): str(v) for k, v in class_names.items()})

    @property
    def tracker_config(self) -> str:
        return self.detector.tracker

    def load(self) -> Any:
        """加载并缓存 YOLO 模型；重复调用返回同一个模型实例。"""
        return self.detector.load()

    def track(self, frame: Any) -> list[TrackedObject]:
        """对一帧做检测 + ByteTrack 跟踪；没有检测结果时返回空列表。"""
        detections = self.detector.track(frame)
        objects: list[TrackedObject] = []
        fallback_class_id = self.detector.classes[0] if len(self.detector.classes) == 1 else 0
        for det in detections:
            class_id = det.class_id if det.class_id is not None else fallback_class_id
            class_name = det.class_name or self._class_names.get(class_id, str(class_id))
            objects.append(
                TrackedObject(
                    bbox=det.bbox,
                    confidence=det.confidence,
                    class_id=int(class_id),
                    class_name=class_name,
                    track_id=det.track_id,
                )
            )
        return objects
