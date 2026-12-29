"""PP-OCR models through RapidOCR and ONNX Runtime. Runs on CPU."""

from __future__ import annotations

import logging
import threading

import numpy as np
from PIL import Image

from openfields.pipeline.read import Line


class RapidOCREngine:
    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()

    def read(self, image: Image.Image, page: int) -> list[Line]:
        with self._lock:
            if self._engine is None:
                from rapidocr import RapidOCR  # slow import, so only when a scan needs it

                self._engine = RapidOCR()
                logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            # The orientation step turns short numbers upside down ("8,000" becomes "0008").
            result = self._engine(np.asarray(image)[:, :, ::-1], use_cls=False)  # expects BGR
        if result.boxes is None:
            return []
        return to_lines(result.boxes, result.txts, result.scores, image.size, page)


def to_lines(boxes, texts, scores, size: tuple[int, int], page: int) -> list[Line]:
    """Boxes stay where they are on the page; `row` is the height once the tilt is removed."""
    w, h = size
    slope = _tilt(boxes)
    lines = []
    for box, text, score in zip(boxes, texts, scores, strict=True):
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        lines.append(
            Line(
                text=text,
                box=(min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h),
                page=page,
                confidence=float(score),
                row=(sum(ys) / 4 - slope * sum(xs) / 4) / h,
            )
        )
    return lines


def _tilt(boxes) -> float:
    """The slope, up to about 3.5 degrees, at which pieces of text line up best in rows.

    Measuring each box's own angle is too noisy on receipts, where most pieces are short.
    """
    pts = np.asarray(boxes, dtype=float).reshape(-1, 4, 2)
    if len(pts) < 3:
        return 0.0
    x, y = pts[:, :, 0].mean(axis=1), pts[:, :, 1].mean(axis=1)
    left, right = pts[:, :, 0].min(axis=1), pts[:, :, 0].max(axis=1)
    height = np.median(np.linalg.norm(pts[:, 3] - pts[:, 0], axis=1)) or 1.0
    # Pairs side by side (not stacked) can share a row; stacked pairs cannot.
    i, j = np.triu_indices(len(pts), 1)
    beside = np.minimum(right[i], right[j]) <= np.maximum(left[i], left[j])
    dx, dy = (x[i] - x[j])[beside], (y[i] - y[j])[beside]
    if not len(dx):
        return 0.0
    slopes = np.linspace(-0.06, 0.06, 121)
    gaps = np.abs(dy[None, :] - slopes[:, None] * dx[None, :]) / height
    score = np.exp(-((gaps / 0.25) ** 2)).sum(axis=1) - 0.5 * np.abs(slopes) / 0.06
    return float(slopes[int(np.argmax(score))])
