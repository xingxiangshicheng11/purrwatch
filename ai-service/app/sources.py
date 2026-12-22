from pathlib import Path
from typing import Iterator


class VideoSource:
    def __init__(self, source: str):
        self.source = source

    @property
    def is_rtsp(self) -> bool:
        return self.source.startswith("rtsp://")

    @property
    def is_file(self) -> bool:
        return Path(self.source).exists()

    def frames(self) -> Iterator:
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError(
                "OpenCV is not installed. Install ai-service/requirements-heavy.txt first."
            ) from exc
        capture = cv2.VideoCapture(self.source)
        if not capture.isOpened():
            raise RuntimeError(f"cannot open video source: {self.source}")
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                yield frame
        finally:
            capture.release()
