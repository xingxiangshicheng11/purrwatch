"""猫个体识别原型（外观特征 + 参考图库比对）。

设计原则：
- 预训练模型，不从零训练；参考图目录 assets/refs/{cat_id}/ 只读加载
- 同一 track 多帧特征 EMA 平滑 + 累计有效帧数达到 min_frames 才允许确认
- 必须同时满足 top1 >= top1_threshold 且 top1 - top2 >= margin，否则输出 unknown/uncertain
- 框过小、图像模糊时不做判定，直接保持 unknown
- 任何异常（依赖缺失、参考图库为空、权重下载失败）都降级为关闭识别，不影响主链路
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .zones import Observation

logger = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


@dataclass
class IdentityResult:
    cat_id: str = "unknown"
    identity: str = "uncertain"
    confidence: float = 0.0


DEFAULT_UNKNOWN = IdentityResult()


@dataclass
class _TrackIdentity:
    emb: Any = None
    count: int = 0
    last_seen_ts: int = 0


class IdentityRecognizer:
    def __init__(
        self,
        gallery_dir: str | Path,
        *,
        enabled: bool = False,
        model_name: str = "resnet50",
        top1_threshold: float = 0.75,
        margin: float = 0.08,
        min_frames: int = 5,
        ema_alpha: float = 0.3,
        min_box_px: float = 48,
        blur_laplacian_min: float = 40.0,
        stale_ms: int = 5000,
        device: str = "cuda",
    ) -> None:
        self.gallery_dir = Path(gallery_dir)
        self.requested_enabled = bool(enabled)
        self.enabled = False
        self.model_name = model_name
        self.top1_threshold = float(top1_threshold)
        self.margin = float(margin)
        self.min_frames = int(min_frames)
        self.ema_alpha = float(ema_alpha)
        self.min_box_px = float(min_box_px)
        self.blur_laplacian_min = float(blur_laplacian_min)
        self.stale_ms = int(stale_ms)
        self.device_pref = device

        self._model: Any = None
        self._transform: Any = None
        self._torch: Any = None
        self._device: Any = None
        self._gallery: dict[str, list[Any]] = {}  # cat_id -> list[np.ndarray]
        self._tracks: dict[int, _TrackIdentity] = {}

        if self.requested_enabled:
            try:
                self._init_backend()
            except Exception as exc:  # noqa: BLE001 - 原型降级，不能拖垮主链路
                logger.warning("个体识别初始化失败，已降级为 unknown: %s", exc)
                self.enabled = False

    # ------------------------------------------------------------------
    def _load_gallery_images(self) -> dict[str, list[Path]]:
        result: dict[str, list[Path]] = {}
        if not self.gallery_dir.is_dir():
            return result
        for cat_dir in sorted(self.gallery_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            images = sorted(p for p in cat_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
            if images:
                result[cat_dir.name] = images
        return result

    def _init_backend(self) -> None:
        images_by_cat = self._load_gallery_images()
        if not images_by_cat:
            logger.warning("个体识别已启用但 %s 下没有参考图（{cat_id}/*.jpg），保持关闭", self.gallery_dir)
            return
        if self.model_name != "resnet50":
            logger.warning("不支持的识别模型 %s，保持关闭", self.model_name)
            return

        import numpy as np
        import torch
        from torch import nn
        from torchvision import models
        from torchvision.models import ResNet50_Weights

        use_cuda = self.device_pref != "cpu" and torch.cuda.is_available()
        self._device = torch.device("cuda" if use_cuda else "cpu")
        logger.info("加载个体识别模型 resnet50（device=%s）", self._device)

        weights = ResNet50_Weights.IMAGENET1K_V2
        model = models.resnet50(weights=weights)
        model.fc = nn.Identity()
        model.eval()
        model.to(self._device)

        self._torch = torch
        self._model = model
        self._transform = weights.transforms()

        from PIL import Image

        gallery: dict[str, list[Any]] = {}
        with torch.inference_mode():
            for cat_id, paths in images_by_cat.items():
                vectors = []
                for path in paths:
                    with Image.open(path) as img:
                        tensor = self._transform(img.convert("RGB")).unsqueeze(0).to(self._device)
                    emb = model(tensor)[0].detach().cpu().numpy().astype("float32")
                    norm = float(np.linalg.norm(emb))
                    if norm > 1e-8:
                        vectors.append(emb / norm)
                if vectors:
                    gallery[cat_id] = vectors
        if not gallery:
            logger.warning("参考图库为空或全部图片读取失败，个体识别保持关闭")
            return
        self._gallery = gallery
        self.enabled = True
        logger.info("个体识别已启用：参考图库 %s", {k: len(v) for k, v in gallery.items()})

    # ------------------------------------------------------------------
    def _embed(self, crop_bgr: Any) -> Any:
        """把 BGR 裁剪图转成单位 L2 范数特征向量。"""
        import cv2
        import numpy as np
        from PIL import Image

        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
        tensor = self._transform(Image.fromarray(rgb)).unsqueeze(0).to(self._device)
        with self._torch.inference_mode():
            emb = self._model(tensor)[0].detach().cpu().numpy().astype("float32")
        norm = float(np.linalg.norm(emb))
        return emb / max(norm, 1e-8)

    def update(self, frame: Any, observations: Iterable[Observation], ts_ms: int) -> None:
        """用本帧观测更新各 track 的外观特征。识别关闭时直接返回。"""
        if not self.enabled:
            return
        import cv2

        frame_h, frame_w = frame.shape[:2]
        present: set[int] = set()
        for obs in observations:
            present.add(obs.track_id)
            x1, y1, x2, y2 = obs.bbox
            w, h = x2 - x1, y2 - y1
            if max(w, h) < self.min_box_px:
                continue
            pad_x, pad_y = w * 0.05, h * 0.05
            ix1 = max(0, int(round(x1 - pad_x)))
            iy1 = max(0, int(round(y1 - pad_y)))
            ix2 = min(frame_w, int(round(x2 + pad_x)))
            iy2 = min(frame_h, int(round(y2 + pad_y)))
            if ix2 - ix1 < 8 or iy2 - iy1 < 8:
                continue
            crop = frame[iy1:iy2, ix1:ix2]
            if crop.size == 0:
                continue
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if sharpness < self.blur_laplacian_min:
                continue
            try:
                emb = self._embed(crop)
            except Exception as exc:  # noqa: BLE001
                logger.debug("特征提取失败 track=%d: %s", obs.track_id, exc)
                continue
            state = self._tracks.get(obs.track_id)
            if state is None:
                state = _TrackIdentity(emb=emb, count=1, last_seen_ts=ts_ms)
                self._tracks[obs.track_id] = state
            else:
                alpha = self.ema_alpha
                state.emb = alpha * emb + (1.0 - alpha) * state.emb
                norm = float((state.emb * state.emb).sum() ** 0.5)
                if norm > 1e-8:
                    state.emb = state.emb / norm
                state.count += 1
                state.last_seen_ts = ts_ms

        # 清理长时间未出现的 track 状态
        for tid in [
            t for t, st in self._tracks.items() if t not in present and ts_ms - st.last_seen_ts > self.stale_ms
        ]:
            self._tracks.pop(tid, None)

    def result(self, track_id: int) -> IdentityResult:
        """返回某 track 当前的身份判定。"""
        if not self.enabled:
            return DEFAULT_UNKNOWN
        state = self._tracks.get(track_id)
        if state is None or state.emb is None or state.count < self.min_frames:
            return DEFAULT_UNKNOWN

        sims: list[tuple[str, float]] = []
        for cat_id, vectors in self._gallery.items():
            best = max(float((state.emb * vec).sum()) for vec in vectors)
            sims.append((cat_id, best))
        sims.sort(key=lambda item: item[1], reverse=True)
        top1_cat, top1 = sims[0]
        top2 = sims[1][1] if len(sims) > 1 else 0.0
        if top1 >= self.top1_threshold and (top1 - top2) >= self.margin:
            return IdentityResult(cat_id=top1_cat, identity="confirmed", confidence=round(top1, 3))
        return IdentityResult(cat_id="unknown", identity="uncertain", confidence=round(top1, 3))

    def reset(self) -> None:
        self._tracks.clear()
