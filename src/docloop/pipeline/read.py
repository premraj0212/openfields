"""Turn a PDF or image into positioned lines of text."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

RENDER_DPI = 200
MIN_TEXT_CHARS = 20
MIN_CONTRAST = 24  # out of 255; below this, people cannot see the text
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "TIFF", "BMP")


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
            with pdfium.PdfDocument(path) as pdf:
                total = len(pdf)
                for i in range(min(total, max_pages)):
                    page = pdf[i]
                    found = _embedded_lines(page, i)
                    lines += found if _usable(found) else ocr.read(_render(page), i)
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
    if path.suffix.lower() == ".pdf":
        with pdfium.PdfDocument(path) as pdf:
            return _render(pdf[page], dpi)
    with Image.open(path, formats=IMAGE_FORMATS) as im:
        im.seek(page)
        return ImageOps.exif_transpose(im).convert("RGB")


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
    ink = _visible_ink(page) if found else None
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
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]):
        pdfium_c.FPDFTextObj_SetTextRenderMode(obj.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
    return ImageChops.difference(shown, _render(page, 108).convert("L"))


def _visible(ink: Image.Image, box: tuple[float, float, float, float]) -> bool:
    w, h = ink.size
    x0, y0 = int(box[0] * w), int(box[1] * h)
    area = (x0, y0, max(x0 + 1, int(box[2] * w) + 1), max(y0 + 1, int(box[3] * h) + 1))
    return ink.crop(area).getextrema()[1] >= MIN_CONTRAST


def _usable(lines: list[Line]) -> bool:
    text = "".join(line.text for line in lines)
    readable = sum(ch.isalnum() for ch in text)
    broken = sum(ch == "\ufffd" or not ch.isprintable() for ch in text)
    return readable >= MIN_TEXT_CHARS and broken <= 0.05 * len(text)
