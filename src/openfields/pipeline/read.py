"""Turn a PDF or image into positioned lines of text."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Protocol

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

RENDER_DPI = 200
MIN_TEXT_CHARS = 20
MIN_CONTRAST = 24  # out of 255; below this, people cannot see the text
MAX_LINES = 1500  # more pieces of text than this on one page is not a normal document
MAX_OVERLAP = 0.1
MIN_INK = 0.05  # share of a text box that must carry visible ink
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "TIFF", "BMP")
PDFIUM = threading.Lock()  # PDFium crashes the whole process if two threads use it at once


class UnreadableDocument(ValueError):
    """The file is damaged, password protected or not a supported type."""


class Line(BaseModel):
    text: str
    box: tuple[
        float, float, float, float
    ]  # x0, y0, x1, y1 as fractions of the page, top-left origin
    page: int
    confidence: float = 1.0
    row: float | None = None  # vertical centre after removing scan tilt, when known

    @property
    def middle(self) -> float:
        return self.row if self.row is not None else (self.box[1] + self.box[3]) / 2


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
            with PDFIUM:
                pdf = pdfium.PdfDocument(path)
                total = len(pdf)
            try:
                for i in range(min(total, max_pages)):
                    with PDFIUM:
                        page = pdf[i]
                        found = _embedded_lines(page, i)
                        scan = None if _usable(found) else _render(page)
                        page.close()
                    # OCR takes seconds, so it runs without holding up other PDF work
                    lines += found if scan is None else ocr.read(scan, i)
            finally:
                with PDFIUM:
                    pdf.close()
        elif path.suffix.lower() in IMAGE_SUFFIXES:
            with Image.open(path, formats=IMAGE_FORMATS) as im:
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
    if page < 0:
        raise UnreadableDocument("No such page")
    try:
        if path.suffix.lower() == ".pdf":
            with PDFIUM, pdfium.PdfDocument(path) as pdf:
                return _render(pdf[page], dpi)
        with Image.open(path, formats=IMAGE_FORMATS) as im:
            im.seek(page)
            return ImageOps.exif_transpose(im).convert("RGB")
    except (pdfium.PdfiumError, IndexError, EOFError, UnidentifiedImageError) as e:
        raise UnreadableDocument("No such page") from e


def _render(page: pdfium.PdfPage, dpi: int = RENDER_DPI) -> Image.Image:
    # Cap the pixel size so a poster-sized page cannot exhaust memory.
    scale = min(dpi / 72, 5000 / max(page.get_size()))
    return page.render(scale=scale).to_pil().convert("RGB")


def _embedded_lines(page: pdfium.PdfPage, index: int) -> list[Line]:
    """The PDF's own text, limited to what a reader can see. Empty means: use OCR instead."""
    if page.get_rotation() or _has_invisible_text(page):
        return []  # rotated coordinates do not line up, and invisible text cannot be trusted
    left, bottom, right, top = page.get_cropbox()
    width, height = right - left, top - bottom
    if width <= 0 or height <= 0:
        return []
    text = page.get_textpage()
    if text.count_rects() > MAX_LINES:
        return []
    found = []
    for i in range(text.count_rects()):
        x0, y0, x1, y1 = text.get_rect(i)
        content = " ".join(text.get_text_bounded(x0, y0, x1, y1).split())
        box = (
            (x0 - left) / width,
            (top - y1) / height,
            (x1 - left) / width,
            (top - y0) / height,
        )
        if not content or min(box) < -0.01 or max(box) > 1.01:
            continue  # empty, or outside the visible page
        box = tuple(min(1.0, max(0.0, v)) for v in box)
        found.append(Line(text=content, box=box, page=index))
    if not found or _stacked(found):
        return []
    ink = _visible_ink(page)
    return [line for line in found if _visible(ink, line.box)]


def _has_invisible_text(page: pdfium.PdfPage) -> bool:
    return any(
        pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw)
        in (pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium_c.FPDF_TEXTRENDERMODE_CLIP)
        for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT])
    )


def _visible_ink(page: pdfium.PdfPage) -> Image.Image:
    """What the text adds to the picture. Hidden, covered or blank-on-blank text adds nothing."""
    shown = _render(page, 108).convert("L")
    objects = list(page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]))
    modes = [pdfium_c.FPDFTextObj_GetTextRenderMode(o.raw) for o in objects]
    try:
        for o in objects:
            pdfium_c.FPDFTextObj_SetTextRenderMode(o.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
        return ImageChops.difference(shown, _render(page, 108).convert("L"))
    finally:  # OCR may still need this page as it was
        for o, mode in zip(objects, modes, strict=True):
            pdfium_c.FPDFTextObj_SetTextRenderMode(o.raw, mode)


def _visible(ink: Image.Image, box: tuple[float, float, float, float]) -> bool:
    w, h = ink.size
    x0, y0 = int(box[0] * w), int(box[1] * h)
    area = (x0, y0, max(x0 + 1, int(box[2] * w) + 1), max(y0 + 1, int(box[3] * h) + 1))
    counts = ink.crop(area).histogram()
    return sum(counts[MIN_CONTRAST:]) >= MIN_INK * sum(counts)


def _stacked(lines: list[Line]) -> bool:
    """Text printed over other text: the ink cannot show which of the two people see."""
    x0, y0, x1, y1 = np.array([line.box for line in lines]).T
    wide = np.minimum.outer(x1, x1) - np.maximum.outer(x0, x0)
    high = np.minimum.outer(y1, y1) - np.maximum.outer(y0, y0)
    area = (x1 - x0) * (y1 - y0)
    shared = np.clip(wide, 0, None) * np.clip(high, 0, None)
    np.fill_diagonal(shared, 0)
    # Letters cover under half of their box, so below this share all the neighbours together
    # cannot lift hidden text over MIN_INK.
    return bool((shared.sum(axis=1) > MAX_OVERLAP * area).any())


def _usable(lines: list[Line]) -> bool:
    text = "".join(line.text for line in lines)
    readable = sum(ch.isalnum() for ch in text)
    broken = sum(ch == "\ufffd" or not ch.isprintable() for ch in text)
    return readable >= MIN_TEXT_CHARS and broken <= 0.05 * len(text)
