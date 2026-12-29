"""Turn a PDF or image into positioned lines of text."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

RENDER_DPI = 200
MIN_TEXT_CHARS = 20
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


class UnreadableDocument(ValueError):
    """The file is damaged, password protected or not a supported type."""


class Line(BaseModel):
    text: str
    box: tuple[
        float, float, float, float
    ]  # x0, y0, x1, y1 as fractions of the page, top-left origin
    page: int
    confidence: float = 1.0


class Document(BaseModel):
    lines: list[Line]
    pages_read: int
    pages_total: int
    warnings: list[str] = Field(default_factory=list)


class OCREngine(Protocol):
    def read(self, image: Image.Image, page: int) -> list[Line]: ...


def read_document(path: str | Path, ocr: OCREngine, max_pages: int = 10) -> Document:
    path = Path(path)
    lines: list[Line] = []
    try:
        if path.suffix.lower() == ".pdf":
            with pdfium.PdfDocument(path) as pdf:
                total = len(pdf)
                for i in range(min(total, max_pages)):
                    page = pdf[i]
                    found = _embedded_lines(page, i)
                    lines += found if _usable(found) else ocr.read(_render(page), i)
        elif path.suffix.lower() in IMAGE_SUFFIXES:
            with Image.open(path) as im:
                total = getattr(im, "n_frames", 1)
                for i in range(min(total, max_pages)):
                    im.seek(i)
                    lines += ocr.read(ImageOps.exif_transpose(im).convert("RGB"), i)
        else:
            raise UnreadableDocument(f"Unsupported file type: {path.suffix or 'none'}")
    except (pdfium.PdfiumError, UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        if isinstance(e, FileNotFoundError):
            raise
        raise UnreadableDocument(f"Could not open {path.name}: {e}") from e
    count = min(total, max_pages)
    warnings = []
    if count < total:
        warnings.append(f"Only {count} of {total} pages were read (page limit).")
    return Document(lines=lines, pages_read=count, pages_total=total, warnings=warnings)


def render_page(path: str | Path, page: int, dpi: int = 130) -> Image.Image:
    """The page as people see it, for the review screen."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        with pdfium.PdfDocument(path) as pdf:
            return _render(pdf[page], dpi)
    with Image.open(path) as im:
        im.seek(page)
        return ImageOps.exif_transpose(im).convert("RGB")


def _render(page: pdfium.PdfPage, dpi: int = RENDER_DPI) -> Image.Image:
    # Cap the pixel size so a poster-sized page cannot exhaust memory.
    scale = min(dpi / 72, 5000 / max(page.get_size()))
    return page.render(scale=scale).to_pil().convert("RGB")


def _embedded_lines(page: pdfium.PdfPage, index: int) -> list[Line]:
    if page.get_rotation():
        return []  # embedded coordinates ignore rotation, so read the rendered page instead
    left, bottom, right, top = page.get_cropbox()
    width, height = right - left, top - bottom
    text = page.get_textpage()
    lines = []
    for i in range(text.count_rects()):
        x0, y0, x1, y1 = text.get_rect(i)
        content = " ".join(text.get_text_bounded(x0, y0, x1, y1).split())
        if content and width > 0 and height > 0:
            box = (
                (x0 - left) / width,
                (top - y1) / height,
                (x1 - left) / width,
                (top - y0) / height,
            )
            lines.append(
                Line(text=content, box=tuple(min(1.0, max(0.0, v)) for v in box), page=index)
            )
    return lines


def _usable(lines: list[Line]) -> bool:
    text = "".join(line.text for line in lines)
    readable = sum(ch.isalnum() for ch in text)
    broken = sum(ch == "\ufffd" or not ch.isprintable() for ch in text)
    return readable >= MIN_TEXT_CHARS and broken <= 0.05 * len(text)
