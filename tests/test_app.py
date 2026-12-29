import json
import time

import pytest
from fastapi.testclient import TestClient

from openfields.api.app import Settings, create_app
from openfields.engines.llm.base import LLMError
from tests.test_read_extract import FakeOCR, pdf

ANSWER = {"vendor": "Acme Trading Limited", "invoice_number": "INV-0", "total": "10.00"}


class ScriptedLLM:
    """Stands in for every model; records what it was asked."""

    def __init__(self):
        self.reply, self.seen, self.error = dict(ANSWER), [], None

    def complete(self, messages, schema):
        self.seen.append(messages)
        if self.error:
            raise LLMError(self.error)
        return json.dumps(self.reply)


@pytest.fixture
def llm():
    return ScriptedLLM()


@pytest.fixture
def client(tmp_path, llm):
    app = create_app(Settings(data=tmp_path / "data"), ocr=FakeOCR(), llm_factory=lambda model: llm)
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-OpenFields": "1"}) as c:
        yield c


def project(c, **kw):
    r = c.post(
        "/api/projects",
        json={"name": "My invoices", "template": "invoice", "model": "ollama/m", **kw},
    )
    assert r.status_code == 201, r.text
    return r.json()


def upload(c, slug, path):
    r = c.post(f"/api/projects/{slug}/documents", files=[("files", (path.name, path.read_bytes()))])
    assert r.status_code == 201, r.text
    return r.json()[0]["id"]


def wait(c, doc_id):
    for _ in range(200):
        d = c.get(f"/api/documents/{doc_id}").json()
        if d["status"] not in ("queued", "processing"):
            return d
        time.sleep(0.02)
    raise AssertionError("never finished")


def test_upload_predict_correct_approve(client, tmp_path):
    p = project(client)
    assert p["slug"] == "my-invoices"
    d = wait(client, upload(client, p["slug"], pdf(tmp_path / "a.pdf", 1)))
    assert d["status"] == "review"
    assert d["data"]["total"] == 10 and d["fields"]["total"]["reasons"] == ["Not found on the page"]
    assert d["fields"]["vendor"]["lines"] == [0] and d["lines"][0]["box"]

    fixed = {**d["data"], "total": 12.5, "vendor": "Acme"}
    r = client.put(f"/api/documents/{d['id']}", json={"data": fixed, "approve": True}).json()
    assert r["status"] == "approved" and r["data"]["total"] == 12.5
    assert r["predicted"]["total"] == 10  # what the model said is kept, for measuring accuracy


def test_duplicate_names_get_their_own_address(client):
    assert [project(client)["slug"], project(client)["slug"]] == ["my-invoices", "my-invoices-2"]


def test_page_image(client, tmp_path):
    d = upload(client, project(client)["slug"], pdf(tmp_path / "a.pdf", 1))
    r = client.get(f"/api/documents/{d}/pages/0")
    assert r.headers["content-type"] == "image/png"
    assert client.get(f"/api/documents/{d}/pages/9").status_code == 404


def test_bad_files_are_refused_or_reported(client, tmp_path):
    slug = project(client)["slug"]
    r = client.post(f"/api/projects/{slug}/documents", files=[("files", ("x.exe", b"MZ"))])
    assert r.status_code == 415
    (tmp_path / "bad.pdf").write_bytes(b"nope")
    d = wait(client, upload(client, slug, tmp_path / "bad.pdf"))
    assert d["status"] == "failed" and "Could not open" in d["error"]


def test_model_failure_is_reported_and_can_be_retried(client, tmp_path, llm):
    llm.error = "Cannot reach Ollama"
    d = wait(client, upload(client, project(client)["slug"], pdf(tmp_path / "a.pdf", 1)))
    assert d["status"] == "failed" and d["error"] == "Cannot reach Ollama"
    llm.error = None
    client.post(f"/api/documents/{d['id']}/retry")
    assert wait(client, d["id"])["status"] == "review"


def test_work_left_over_from_a_crash_is_finished(tmp_path, llm):
    settings = Settings(data=tmp_path / "data")
    first = create_app(settings, ocr=FakeOCR(), llm_factory=lambda m: llm)
    c = TestClient(
        first, base_url="http://127.0.0.1:8000", headers={"X-OpenFields": "1"}
    )  # worker not started
    d = upload(c, project(c)["slug"], pdf(tmp_path / "a.pdf", 1))
    first.state.store.set_status(d, "processing")  # as if killed half way
    with TestClient(
        create_app(settings, ocr=FakeOCR(), llm_factory=lambda m: llm),
        base_url="http://127.0.0.1:8000",
        headers={"X-OpenFields": "1"},
    ) as again:
        assert wait(again, d)["status"] == "review"


def test_other_websites_cannot_use_the_local_server(client):
    body = {"name": "x", "template": "invoice", "model": "ollama/m"}
    assert client.get("/api/projects", headers={"Host": "evil.example"}).status_code == 400
    plain = TestClient(client.app, base_url="http://127.0.0.1:8000")
    assert plain.post("/api/projects", json=body).status_code == 403


def test_editing_fields_validates_them(client):
    slug = project(client)["slug"]
    ok = [{"name": "claim_no"}, {"name": "amount", "type": "number"}]
    assert client.patch(f"/api/projects/{slug}", json={"fields": ok}).status_code == 200
    twice = [{"name": "a"}, {"name": "a"}]
    assert client.patch(f"/api/projects/{slug}", json={"fields": twice}).status_code == 422
    assert client.patch(f"/api/projects/{slug}", json={"fields": []}).status_code == 422


def test_delete_document_removes_the_file(client, tmp_path):
    d = upload(client, project(client)["slug"], pdf(tmp_path / "a.pdf", 1))
    wait(client, d)
    assert len(list((tmp_path / "data" / "files").iterdir())) == 1
    assert client.delete(f"/api/documents/{d}").status_code == 204
    assert client.get(f"/api/documents/{d}").status_code == 404
    assert not list((tmp_path / "data" / "files").iterdir())


def test_a_document_that_keeps_crashing_the_server_is_given_up_on(tmp_path):
    from openfields.db import Store

    store = Store(tmp_path / "d")
    p = store.add_project("x", [{"name": "a"}], "ollama/m")
    d = store.add_document(p["id"], "a.pdf", b"")["id"]
    for _ in range(3):
        assert store.take_next()["id"] == d
        store.requeue_interrupted()
    assert store.take_next() is None and "crashes" in store.document(d)["error"]


def test_the_document_list_shows_values_but_not_tables(client, tmp_path):
    p = project(client)
    d = wait(client, upload(client, p["slug"], pdf(tmp_path / "a.pdf", 1)))
    row = client.get(f"/api/projects/{p['slug']}/documents").json()[0]
    assert row["values"]["total"] == d["data"]["total"]
    assert not any(isinstance(v, list) for v in row["values"].values()) and "lines" not in row
