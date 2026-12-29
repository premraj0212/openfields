import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from openfields.pipeline.extract import extract
from openfields.pipeline.read import Document, UnreadableDocument, read_document, render_page
from tests.test_fields_prompt import FIELDS, line


class FakeOCR:
    calls = 0

    def read(self, image, page):
        self.calls += 1
        return [line("scanned words", 0.1, 0.1, page=page, conf=0.9)]


class FakeLLM:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages, schema):
        self.seen.append(messages)
        return self.replies.pop(0)


def pdf(path, pages, text=True):
    c = canvas.Canvas(str(path))
    for i in range(pages):
        if text:
            c.drawString(72, 720, f"Invoice number INV-{i} from Acme Trading Limited")
        else:
            buf = io.BytesIO()
            Image.new("RGB", (50, 50), "white").save(buf, "PNG")
            c.rect(50, 50, 100, 100)
        c.showPage()
    c.save()
    return path


def test_digital_pdf_uses_embedded_text(tmp_path):
    ocr = FakeOCR()
    d = read_document(pdf(tmp_path / "a.pdf", 1), ocr)
    assert ocr.calls == 0
    assert "INV-0" in d.lines[0].text
    x0, y0, x1, y1 = d.lines[0].box
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 0.2


def test_scanned_pdf_falls_back_to_ocr(tmp_path):
    ocr = FakeOCR()
    d = read_document(pdf(tmp_path / "a.pdf", 1, text=False), ocr)
    assert ocr.calls == 1 and d.lines[0].text == "scanned words"


def test_page_limit_is_reported(tmp_path):
    d = read_document(pdf(tmp_path / "a.pdf", 3), FakeOCR(), max_pages=2)
    assert (d.pages_read, d.pages_total) == (2, 3)
    assert "2 of 3 pages" in d.warnings[0]


def test_image_and_garbage(tmp_path):
    Image.new("RGB", (100, 100)).save(tmp_path / "a.png")
    assert read_document(tmp_path / "a.png", FakeOCR()).pages_total == 1
    (tmp_path / "b.pdf").write_bytes(b"nope")
    with pytest.raises(UnreadableDocument):
        read_document(tmp_path / "b.pdf", FakeOCR())


DOC = Document(
    lines=[line("Acme", 0.1, 0.1), line("Total 5.00", 0.1, 0.2)], pages_read=1, pages_total=1
)
GOOD = json.dumps({"vendor": "Acme", "total": 5, "items": []})


def test_extract_traces_values():
    r = extract(DOC, FIELDS, FakeLLM(GOOD))
    assert r.data == {"vendor": "Acme", "total": 5, "items": []}
    assert r.fields["total"].lines == [1] and not r.needs_review


def test_bad_reply_is_retried_once():
    llm = FakeLLM("not json", GOOD)
    assert extract(DOC, FIELDS, llm).data["vendor"] == "Acme"
    assert len(llm.seen) == 2


def test_two_bad_replies_go_to_review_not_crash():
    r = extract(DOC, FIELDS, FakeLLM("no", "still no"))
    assert r.needs_review and r.data == {"vendor": None, "total": None, "items": []} and r.error


def test_blank_document_skips_the_model():
    r = extract(Document(lines=[], pages_read=1, pages_total=1), FIELDS, FakeLLM())
    assert r.needs_review and "No text" in r.error


def test_reading_and_showing_pdfs_at_the_same_time_does_not_crash():
    """PDFium is not thread-safe. In a separate process, because a failure kills the interpreter."""
    code = """
import sys
from concurrent.futures import ThreadPoolExecutor
from openfields.pipeline.read import read_document, render_page
path = sys.argv[1]
with ThreadPoolExecutor(6) as pool:
    jobs = [pool.submit(read_document, path, None) for _ in range(15)]
    jobs += [pool.submit(render_page, path, 0) for _ in range(45)]
    for job in jobs:
        job.result()
"""
    sample = Path(__file__).parent.parent / "samples" / "invoice-00.pdf"
    done = subprocess.run([sys.executable, "-c", code, str(sample)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def test_ocr_does_not_block_other_pdf_work(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from reportlab.pdfgen.canvas import Canvas

    blank = tmp_path / "blank.pdf"
    canvas = Canvas(str(blank))
    canvas.showPage()
    canvas.save()

    class ShowsAPageMeanwhile:
        def read(self, image, page):
            with ThreadPoolExecutor(1) as pool:
                pool.submit(render_page, blank, 0).result(timeout=5)
            return []

    assert read_document(blank, ShowsAPageMeanwhile()).pages_read == 1
