"""猫检测 + 多目标跟踪（Ultralytics YOLO + ByteTrack）。

- 默认保留 COCO 类别 cat（id=15）的检测框；单类别模型（如 YOLO26n COCO 猫模型，
  names={0: 'cat'}）通过 `classes=[0]` 使用
- 每路摄像头使用独立的 Detector / YOLO 实例，避免 ByteTrack 的 track_id 串台
- track_id 仅在单路摄像头、单次运行内有效；跨重启不保证一致
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

logger = logging.getLogger(__name__)

COCO_CAT_CLASS_ID = 15


@dataclass
class Detection:
    bbox: tuple[float, float, float, float]  # 原图像素坐标 x1, y1, x2, y2
    confidence: float
    track_id: int | None = None
    cat_id: str | None = None
    class_id: int | None = None
    class_name: str | None = None


class Detector:
    def __init__(
        self,
        weights: str | Path = "weights/yolo11n.pt",
        device: str | int = "cuda",
        imgsz: int = 640,
        conf: float = 0.30,
        iou: float = 0.50,
        max_det: int = 20,
        classes: Sequence[int] = (COCO_CAT_CLASS_ID,),
        min_box_px: float = 24,
        tracker: str = "bytetrack.yaml",
        class_names: Mapping[int, str] | None = None,
    ) -> None:
        self.weights = str(weights)
        self.device = self._normalize_device(device)
        self.imgsz = int(imgsz)
        self.conf = float(conf)
        self.iou = float(iou)
        self.max_det = int(max_det)
        self.classes = [int(c) for c in classes]
        self.min_box_px = float(min_box_px)
        self.tracker = tracker
        self._class_names = {int(k): str(v) for k, v in (class_names or {}).items()}
        self._model: Any = None

    @staticmethod
    def _normalize_device(device: str | int) -> int | str:
        if isinstance(device, int):
            return device
        if device == "cpu":
            return "cpu"
        if device == "cuda":
            return 0
        if device.startswith("cuda:"):
            return int(device.split(":", 1)[1])
        return device

    def _ensure_local_weights(self) -> None:
        """带目录的本地权重不存在时立即给出明确错误；裸文件名仍交由 Ultralytics 处理。"""
        path = Path(self.weights)
        looks_like_path = path.is_absolute() or "/" in self.weights or "\\" in self.weights
        if looks_like_path and not path.is_file():
            raise FileNotFoundError(f"模型权重文件不存在: {path}")

    def _class_name(self, model: Any, class_id: int | None) -> str | None:
        if class_id is None:
            return None
        if class_id in self._class_names:
            return self._class_names[class_id]
        names = getattr(model, "names", None)
        value: Any = None
        if isinstance(names, Mapping):
            value = names.get(class_id)
        elif isinstance(names, (list, tuple)) and 0 <= class_id < len(names):
            value = names[class_id]
        return str(value) if value is not None else None

    def _parse_detections(self, model: Any, results: Any) -> list[Detection]:
        detections: list[Detection] = []
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None or len(boxes) == 0:
                continue
            xyxy = boxes.xyxy.detach().cpu().numpy()
            confs = boxes.conf.detach().cpu().numpy()
            ids = boxes.id.detach().cpu().numpy().astype(int) if getattr(boxes, "id", None) is not None else None
            clss = boxes.cls.detach().cpu().numpy().astype(int) if getattr(boxes, "cls", None) is not None else None
            for i, (x1, y1, x2, y2) in enumerate(xyxy):
                if clss is not None:
                    class_id: int | None = int(clss[i])
                    if class_id not in self.classes:
                        continue
                else:
                    class_id = self.classes[0] if len(self.classes) == 1 else None
                width, height = float(x2 - x1), float(y2 - y1)
                if max(width, height) < self.min_box_px:
                    continue
                track_id = int(ids[i]) if ids is not None else None
                detections.append(
                    Detection(
                        bbox=(float(x1), float(y1), float(x2), float(y2)),
                        confidence=float(confs[i]),
                        track_id=track_id,
                        class_id=class_id,
                        class_name=self._class_name(model, class_id),
                    )
                )
        return detections

    def load(self) -> Any:
        if self._model is None:
            self._ensure_local_weights()
            try:
                from ultralytics import YOLO
            except ImportError as exc:
                raise RuntimeError(
                    "AI heavy dependencies are not installed. Install ai-service/requirements-heavy.txt first."
                ) from exc
            logger.info("加载 YOLO 权重: %s (device=%s)", self.weights, self.device)
            self._model = YOLO(self.weights)
        return self._model

    def track(self, frame: Any) -> list[Detection]:
        """对单帧做检测 + ByteTrack 跟踪，返回带 track_id 的猫检测框。"""
        model = self.load()
        results = model.track(
            frame,
            persist=True,
            classes=self.classes,
            conf=self.conf,
            iou=self.iou,
            imgsz=self.imgsz,
            max_det=self.max_det,
            device=self.device,
            tracker=self.tracker,
            verbose=False,
        )
        return self._parse_detections(model, results)

    def detect_cats(self, frame: Any) -> list[Detection]:
        """仅检测（不跟踪），保留给离线评测/调试使用。"""
        model = self.load()
        results = model.predict(
            frame,
            classes=self.classes,
            conf=self.conf,
            iou=self.iou,
            imgsz=self.imgsz,
            max_det=self.max_det,
            device=self.device,
            verbose=False,
        )
        return self._parse_detections(model, results)
