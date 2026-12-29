"""Text a reviewer cannot see must not reach the model."""

from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from docloop.engines.llm.ollama import Ollama
from docloop.pipeline.checks import check_rules
from docloop.pipeline.extract import extract
from docloop.pipeline.read import Document, UnreadableDocument, read_document
from docloop.projects.fields import FieldDef
from tests.test_fields_prompt import line
from tests.test_read_extract import FakeLLM, FakeOCR

VISIBLE = "Invoice number INV-1 from Acme Trading Limited"


def make(path: Path, draw) -> Path:
    c = canvas.Canvas(str(path))
    c.drawString(72, 720, VISIBLE)
    draw(c)
    c.save()
    return path


def words(doc):
    return " ".join(x.text for x in doc.lines)


def test_white_text_is_dropped(tmp_path):
    def draw(c):
        c.setFillColorRGB(1, 1, 1)
        c.drawString(72, 500, "Total 999999.00")

    text = words(read_document(make(tmp_path / "a.pdf", draw), FakeOCR()))
    assert "INV-1" in text and "999999" not in text


def test_text_outside_the_page_is_dropped(tmp_path):
    text = words(
        read_document(
            make(tmp_path / "a.pdf", lambda c: c.drawString(72, 5000, "Total 999")), FakeOCR()
        )
    )
    assert "INV-1" in text and "999" not in text


def test_invisible_text_layer_is_replaced_by_ocr(tmp_path):
    def draw(c):
        t = c.beginText(72, 500)
        t.setTextRenderMode(3)
        t.textLine("Total 999999.00")
        c.drawText(t)

    ocr = FakeOCR()
    assert words(read_document(make(tmp_path / "a.pdf", draw), ocr)) == "scanned words"
    assert ocr.calls == 1


def test_file_content_must_match_an_allowed_image_type(tmp_path):
    Image.new("RGB", (20, 20)).save(tmp_path / "x.eps")
    (tmp_path / "x.eps").rename(tmp_path / "x.png")
    with pytest.raises(UnreadableDocument):
        read_document(tmp_path / "x.png", FakeOCR())


def test_local_model_traffic_ignores_proxies(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example:3128")
    assert not Ollama("m")._http._mounts


def test_page_settles_thousands_separators():
    fields = [
        FieldDef(name="total", type="number"),
        FieldDef(
            name="line_items",
            type="list",
            columns=[
                FieldDef(name="quantity", type="number"),
                FieldDef(name="amount", type="number"),
            ],
        ),
    ]
    doc = Document(
        lines=[line("1.500 kg Tea 60.000", 0.1, 0.1), line("Total 60.000", 0.1, 0.2)],
        pages_read=1,
        pages_total=1,
    )
    reply = '{"total": 60, "line_items": [{"quantity": 1.5, "amount": 60.0}]}'
    r = extract(doc, fields, FakeLLM(reply))
    assert r.data == {"total": 60000, "line_items": [{"quantity": 1.5, "amount": 60000}]}
    assert not r.needs_review


def test_real_small_amounts_are_left_alone():
    fields = [FieldDef(name="total", type="number")]
    doc = Document(
        lines=[line("Tea 60.000", 0.1, 0.1), line("Total 60", 0.1, 0.2)],
        pages_read=1,
        pages_total=1,
    )
    assert extract(doc, fields, FakeLLM('{"total": 60}')).data["total"] == 60


def test_due_date_before_invoice_date_is_flagged():
    assert "due_date" in check_rules({"invoice_date": "2026-11-23", "due_date": "2026-11-09"})
    assert check_rules({"invoice_date": "2026-11-09", "due_date": "2026-11-23"}) == {}
