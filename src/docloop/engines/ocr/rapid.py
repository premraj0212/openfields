"""PP-OCR models through RapidOCR and ONNX Runtime. Runs on CPU."""

from __future__ import annotations

import logging
import threading

import numpy as np
from PIL import Image

from docloop.pipeline.read import Line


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
        w, h = image.size
        lines = []
        for box, text, score in zip(result.boxes, result.txts, result.scores, strict=True):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            lines.append(
                Line(
                    text=text,
                    box=(min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h),
                    page=page,
                    confidence=float(score),
                )
            )
        return lines
