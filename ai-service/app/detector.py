from dataclasses import dataclass


@dataclass
class Detection:
    bbox: tuple[float, float, float, float]
    confidence: float
    track_id: int | None = None
    cat_id: str | None = None


class Detector:
    def __init__(self, model_path: str = "yolov8n.pt", device: str = "cuda"):
        self.model_path = model_path
        self.device = device
        self._model = None

    def load(self):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                "AI heavy dependencies are not installed. Install ai-service/requirements-heavy.txt first."
            ) from exc
        self._model = YOLO(self.model_path)
        return self._model

    def detect_cats(self, frame) -> list[Detection]:
        if self._model is None:
            self.load()
        results = self._model.predict(frame, conf=0.25, verbose=False)
        detections: list[Detection] = []
        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                if result.names.get(cls_id) != "cat":
                    continue
                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]
                detections.append(Detection(bbox=(x1, y1, x2, y2), confidence=float(box.conf[0])))
        return detections
