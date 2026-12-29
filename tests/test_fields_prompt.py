import pytest
from pydantic import ValidationError

from openfields.pipeline.prompt import build_messages, render_text
from openfields.pipeline.read import Line
from openfields.projects.fields import FieldDef, json_schema

FIELDS = [
    FieldDef(name="vendor", description="Seller name"),
    FieldDef(name="total", type="number"),
    FieldDef(
        name="items",
        type="list",
        columns=[FieldDef(name="name"), FieldDef(name="price", type="number")],
    ),
]


def line(text, x, y, w=0.2, h=0.02, page=0, conf=1.0):
    return Line(text=text, box=(x, y, x + w, y + h), page=page, confidence=conf)


def test_schema_requires_every_key_but_allows_null():
    s = json_schema(FIELDS)
    assert s["required"] == ["vendor", "total", "items"]
    assert s["additionalProperties"] is False
    assert s["properties"]["total"]["type"] == ["number", "null"]
    assert s["properties"]["items"]["items"]["required"] == ["name", "price"]


def test_bad_field_definitions_are_rejected():
    with pytest.raises(ValidationError):
        FieldDef(name="Has Space")
    with pytest.raises(ValidationError):
        FieldDef(name="items", type="list")
    with pytest.raises(ValidationError):
        FieldDef(
            name="a",
            type="list",
            columns=[FieldDef(name="b", type="list", columns=[FieldDef(name="c")])],
        )


def test_render_keeps_rows_together_in_reading_order():
    text = render_text([line("5.00", 0.8, 0.101), line("Second", 0.1, 0.2), line("Tea", 0.1, 0.1)])
    rows = text.splitlines()
    assert rows[0].split() == ["Tea", "5.00"]
    assert rows[1].strip() == "Second"


def test_examples_become_turns_between_instruction_and_document():
    m = build_messages(FIELDS, "DOC", [("EX", {"vendor": "A", "total": 1, "items": []})])
    assert [x["role"] for x in m] == ["system", "user", "assistant", "user"]
    assert "Seller name" in m[0]["content"]
    assert m[-1]["content"] == "DOC"


def test_prompt_and_reply_schema_agree_that_numbers_are_strings():
    system = build_messages(FIELDS, "DOC")[0]["content"]
    assert "total (string" in system and "(number)" not in system
    assert json_schema(FIELDS, printed=True)["properties"]["total"]["type"] == ["string", "null"]


def test_tilted_scan_keeps_rows_together():
    """At 1.2 degrees, text on the right sits a full row lower than text on the left."""
    from openfields.engines.ocr.rapid import to_lines

    slope, boxes, texts = 0.021, [], []
    for r in range(6):
        for x, w, t in ((100, 300, f"item{r}"), (900, 80, f"qty{r}"), (1400, 200, f"amount{r}")):
            y = 200 + r * 32
            boxes.append(
                [
                    [x, y + x * slope],
                    [x + w, y + (x + w) * slope],
                    [x + w, y + 22 + (x + w) * slope],
                    [x, y + 22 + x * slope],
                ]
            )
            texts.append(t)
    lines = to_lines(boxes, texts, [0.99] * len(texts), (1700, 2200), page=0)
    got = [row.split() for row in render_text(lines).splitlines()]
    assert got == [[f"item{r}", f"qty{r}", f"amount{r}"] for r in range(6)]
