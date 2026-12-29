"""Text a reviewer cannot see must not reach the model."""

from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from openfields.engines.llm.ollama import Ollama
from openfields.pipeline.checks import check_rules
from openfields.pipeline.extract import coerce, extract
from openfields.pipeline.read import Document, UnreadableDocument, read_document, render_page
from openfields.projects.fields import FieldDef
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


NUMBERS = [
    FieldDef(name="total", type="number"),
    FieldDef(
        name="line_items",
        type="list",
        columns=[FieldDef(name="quantity", type="number"), FieldDef(name="amount", type="number")],
    ),
]


def test_code_not_the_model_reads_printed_numbers():
    doc = Document(
        lines=[line("1.500 kg Tea 60.000", 0.1, 0.1), line("Total 60.000", 0.1, 0.2)],
        pages_read=1,
        pages_total=1,
    )
    reply = '{"total": "60.000", "line_items": [{"quantity": "1.500", "amount": "60.000"}]}'
    r = extract(doc, NUMBERS, FakeLLM(reply))
    assert r.data == {"total": 60000, "line_items": [{"quantity": 1.5, "amount": 60000}]}
    assert not r.needs_review


def test_a_changed_amount_is_flagged_not_rewritten():
    doc = Document(lines=[line("Total 60.000", 0.1, 0.2)], pages_read=1, pages_total=1)
    r = extract(doc, NUMBERS, FakeLLM('{"total": "60", "line_items": []}'))
    assert r.data["total"] == 60 and r.fields["total"].reasons == ["Not found on the page"]


def test_unambiguous_printed_dates_are_converted():
    assert coerce({"d": "19.05.2026"}, [FieldDef(name="d", type="date")]) == {"d": "2026-05-19"}
    assert coerce({"d": "03/04/2026"}, [FieldDef(name="d", type="date")]) == {"d": "03/04/2026"}


def test_covered_text_is_dropped(tmp_path):
    def draw(c):
        c.drawString(72, 500, "Total 999999.00")
        for i in range(40):  # a patterned patch over the text, so contrast alone would not catch it
            c.setFillGray(i % 2)
            c.rect(60 + i * 5, 490, 5, 30, stroke=0, fill=1)

    text = words(read_document(make(tmp_path / "a.pdf", draw), FakeOCR()))
    assert "INV-1" in text and "999999" not in text


def test_huge_pages_render_within_a_pixel_limit(tmp_path):
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(14000, 14000))
    c.setFont("Helvetica", 300)
    c.drawString(72, 7200, VISIBLE)
    c.save()
    assert max(render_page(tmp_path / "a.pdf", 0).size) <= 5000
    assert "INV-1" in words(read_document(tmp_path / "a.pdf", FakeOCR()))


def test_due_date_before_invoice_date_is_flagged():
    assert "due_date" in check_rules({"invoice_date": "2026-11-23", "due_date": "2026-11-09"})
    assert check_rules({"invoice_date": "2026-11-09", "due_date": "2026-11-23"}) == {}


def test_short_text_is_still_on_the_page_when_ocr_runs(tmp_path):
    class Looks(FakeOCR):
        def read(self, image, page):
            self.darkest = image.convert("L").getextrema()[0]
            return super().read(image, page)

    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    c.drawString(72, 720, "Total 5")
    c.save()
    ocr = Looks()
    read_document(tmp_path / "a.pdf", ocr)
    assert ocr.calls == 1 and ocr.darkest < 100


def test_hidden_text_behind_visible_text_forces_ocr(tmp_path):
    def draw(c):
        c.setFillColorRGB(1, 1, 1)
        c.drawString(72, 720, "Invoice number INV-9 from Evil Trading Limited")

    ocr = FakeOCR()
    assert words(read_document(make(tmp_path / "a.pdf", draw), ocr)) == "scanned words"


def test_a_speck_of_ink_does_not_make_text_visible(tmp_path):
    def draw(c):
        c.drawString(72, 500, "Total 999999.00")
        c.setFillColorRGB(1, 1, 1)
        c.rect(74, 490, 200, 30, stroke=0, fill=1)  # leaves a sliver of the first letter

    text = words(read_document(make(tmp_path / "a.pdf", draw), FakeOCR()))
    assert "INV-1" in text and "999999" not in text


def test_partly_overlapping_hidden_text_forces_ocr(tmp_path):
    def draw(c):
        c.setFillColorRGB(1, 1, 1)
        c.drawString(230, 717, "999999 Total payable to someone else")

    ocr = FakeOCR()
    assert "999999" not in words(read_document(make(tmp_path / "a.pdf", draw), ocr))
