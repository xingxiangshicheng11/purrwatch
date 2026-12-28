"""P1 Raspberry Pi entry: existing Pi detector/tracker, shared desktop pipeline.
No ORT, torch or identity model is imported or initialized by this entry.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .config import load_config
from .pipeline import run
from .sources import FramePacket
from .zones import zone_polygons


class PiDetector:
    def __init__(self, model_dir, cfg, threads):
        import pi_runtime.tracker_standalone as tracker_module
        import yaml
        from pi_runtime.detector_ncnn import NcnnYolo26Detector
        from pi_runtime.tracker_standalone import StandaloneByteTrack, load_bytetrack_args

        metadata = yaml.safe_load((model_dir / "metadata.yaml").read_text())
        size = metadata.get("imgsz")
        if size not in (640, [640, 640], [640]):
            raise ValueError("P1 requires matching static 640 NCNN export")
        self.detector = NcnnYolo26Detector(
            model_dir,
            input_size=640,
            conf=cfg.model.conf,
            iou=cfg.model.iou,
            max_det=cfg.model.max_det,
            min_box_px=0.0,
            num_threads=threads,
        )
        args = load_bytetrack_args(Path(tracker_module.__file__).parent / "tracker" / "bytetrack.yaml")
        self.tracker = StandaloneByteTrack(args=args)
        self.min_box = cfg.model.min_box_px

    def track(self, frame):
        from pi_runtime.tracker_standalone import DetectionInput

        raw = self.detector.detect(frame)
        tracked = self.tracker.update([DetectionInput(d.bbox, d.confidence, d.class_id) for d in raw], frame.shape[:2])
        return [
            d for d in tracked if d.class_id == 0 and max(d.bbox[2] - d.bbox[0], d.bbox[3] - d.bbox[1]) >= self.min_box
        ]


class PiSource:
    def __init__(self, width=640, height=480):
        self.size = (width, height)

    def frames(self):
        from pi_runtime.camera_producer import Picamera2Producer
        from pi_runtime.latest_frame import LatestFrameSlot

        slot = LatestFrameSlot()
        producer = Picamera2Producer(slot, size=self.size, pixel_format="RGB888")
        # Picamera2 RGB888 is BGR byte order in memory; no extra RGB swap.
        epoch_offset = time.time() - time.monotonic()
        producer.start()
        deadline = time.monotonic() + 10
        first_capture = None
        try:
            while True:
                packet = slot.get(timeout=1.0)
                if packet is None:
                    if producer.error:
                        raise RuntimeError(producer.error)
                    if slot.closed:
                        return
                    if time.monotonic() > deadline:
                        raise RuntimeError("Camera frame timeout")
                    continue
                deadline = time.monotonic() + 10
                if first_capture is None:
                    first_capture = packet.capture_monotonic_s
                yield FramePacket(
                    packet.frame,
                    int((epoch_offset + packet.capture_monotonic_s) * 1000),
                    packet.seq,
                    packet.capture_monotonic_s - first_capture,
                )
        finally:
            producer.stop()
            producer.join(timeout=10)
            if producer.is_alive():
                raise RuntimeError("Camera producer failed to stop")


class FramebufferDisplay:
    def __init__(self, device):
        self.fd = os.open(device, os.O_WRONLY)

    def __call__(self, frame, observations, zones):
        import cv2
        import numpy as np

        canvas = frame.copy()
        h, w = frame.shape[:2]
        for name, poly in ((name, p) for name, value in zones.items() for p in zone_polygons(value)):
            points = np.array([(int(x * w), int(y * h)) for x, y in poly], dtype=np.int32)
            cv2.polylines(canvas, [points], True, (0, 200, 255), 1)
            cv2.putText(canvas, name, tuple(points[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 200, 255), 1)
        for obs in observations:
            x1, y1, x2, y2 = map(int, obs.bbox)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(
                canvas, f"Cat #{obs.track_id}", (x1, max(15, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1
            )
        rgb = cv2.cvtColor(cv2.resize(canvas, (480, 320)), cv2.COLOR_BGR2RGB).astype(np.uint16)
        data = memoryview(
            ((rgb[:, :, 0] >> 3) << 11 | (rgb[:, :, 1] >> 2) << 5 | rgb[:, :, 2] >> 3).astype("<u2").tobytes()
        )
        os.lseek(self.fd, 0, os.SEEK_SET)
        while data:
            n = os.write(self.fd, data)
            if n <= 0:
                raise OSError("framebuffer write failed")
            data = data[n:]

    def close(self):
        os.close(self.fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--runtime-src", required=True, type=Path)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4, choices=range(1, 5))
    parser.add_argument("--max-frames", type=int)
    parser.add_argument("--jsonl")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--display", action="store_true")
    parser.add_argument("--framebuffer", default="/dev/fb1")
    args = parser.parse_args()
    if args.max_frames is not None and args.max_frames <= 0:
        parser.error("--max-frames must be positive")
    if not (args.runtime_src / "pi_runtime" / "camera_producer.py").is_file():
        parser.error("--runtime-src must point to existing Pi C.7 src directory")
    sys.path.insert(0, str(args.runtime_src.resolve()))
    cfg = load_config(args.config)
    detector = PiDetector(args.model_dir, cfg, args.threads)
    display = FramebufferDisplay(args.framebuffer) if args.display else None
    try:
        result = run(
            cfg,
            frame_source=PiSource(),
            detector_backend=detector,
            display=display,
            dry_run=args.dry_run,
            jsonl_path=args.jsonl,
            max_frames=args.max_frames,
        )
        print(json.dumps(result.as_dict(), ensure_ascii=False))
    except KeyboardInterrupt:
        return 130
    finally:
        if display:
            display.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
