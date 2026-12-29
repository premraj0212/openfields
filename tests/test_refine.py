import json

from openfields.evaluate import same, summarise
from openfields.export import training_files
from openfields.pipeline.extract import coerce
from openfields.projects.examples import as_printed, choose
from openfields.projects.fields import FieldDef
from tests.test_fields_prompt import line

FIELDS = [
    FieldDef(name="vendor"),
    FieldDef(name="total", type="number"),
    FieldDef(
        name="items",
        type="list",
        columns=[FieldDef(name="name"), FieldDef(name="amount", type="number")],
    ),
]
LINES = [
    line("Acme", 0.1, 0.1),
    line("Tea", 0.1, 0.2),
    line("Rp 45.500", 0.8, 0.2),
    line("Total 45.500", 0.1, 0.3),
]
DATA = {"vendor": "Acme", "total": 45500, "items": [{"name": "Tea", "amount": 45500}]}


def test_examples_show_amounts_the_way_the_page_does():
    printed = as_printed(DATA, FIELDS, LINES)
    assert printed == {
        "vendor": "Acme",
        "total": "45.500",
        "items": [{"name": "Tea", "amount": "45.500"}],
    }
    assert coerce(printed, FIELDS) == DATA


def test_a_typed_amount_that_is_not_printed_still_round_trips():
    for value in (12.5, 45500, 1234.567, -3):
        printed = as_printed({"vendor": None, "total": value, "items": []}, FIELDS, LINES)
        assert coerce(printed, FIELDS)["total"] == value, printed


def test_most_similar_examples_win_within_the_budget():
    pool = [
        ("a", "coffee shop receipt latte", {}),
        ("b", "freight invoice pallet delivery", {}),
        ("c", "pallet delivery freight zone " + "x " * 9000, {}),
    ]
    assert [
        e[0] for e in choose("pallet delivery freight zone two", pool, limit=2, budget=1000)
    ] == ["b", "a"]
    assert choose("anything", [], limit=2) == []


def test_same_ignores_case_and_spacing_but_not_content():
    assert same("ACME  Ltd.", "acme ltd") and same(None, "") and same(5, 5.0)
    assert not same(5, 50) and not same("Acme", None) and not same(True, 1)
    assert same([{"a": 1}], [{"a": 1.0}]) and not same([{"a": 1}], [])


def test_summary_uses_counts():
    s = summarise(FIELDS, [(DATA, DATA), (DATA, {**DATA, "total": 45})])
    assert s["fields"]["total"] == {"right": 1, "of": 2} and s["right"] == 5 and s["of"] == 6


def test_export_is_chat_lines_split_by_document():
    docs = [
        {
            "id": f"{i:032x}",
            "document": {"lines": [x.model_dump() for x in LINES]},
            "result": {"data": DATA},
        }
        for i in range(20)
    ]
    files = training_files(FIELDS, docs)
    rows = {
        k: [json.loads(x) for x in v.splitlines()] for k, v in files.items() if k.endswith("jsonl")
    }
    assert sum(len(v) for v in rows.values()) == 20 and all(rows.values())
    first = rows["train.jsonl"][0]["messages"]
    assert [m["role"] for m in first] == ["system", "user", "assistant"]
    assert json.loads(first[2]["content"])["total"] == "45.500"
    assert files == training_files(FIELDS, docs)
