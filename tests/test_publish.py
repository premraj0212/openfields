import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from docloop.api.app import Settings, create_app
from tests.test_app import client, llm, project, upload, wait  # noqa: F401 - fixtures
from tests.test_read_extract import FakeOCR, pdf


@pytest.fixture
def live(client, tmp_path):  # noqa: F811
    slug = project(client)["slug"]
    assert client.post(f"/api/projects/{slug}/versions").status_code == 201
    key = client.post(f"/api/projects/{slug}/keys", json={"name": "erp"}).json()["key"]
    api = TestClient(
        client.app, base_url="http://127.0.0.1:8000", headers={"Authorization": f"Bearer {key}"}
    )
    return slug, api


def send(api, slug, path, query=""):
    return api.post(
        f"/v1/projects/{slug}/extract{query}", files={"file": (path.name, path.read_bytes())}
    )


def approve(c, slug, path, **changes):
    d = wait(c, upload(c, slug, path))
    return c.put(
        f"/api/documents/{d['id']}", json={"data": {**d["data"], **changes}, "approve": True}
    ).json()


def test_published_endpoint(live, tmp_path):
    slug, api = live
    r = send(api, slug, pdf(tmp_path / "a.pdf", 1))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "done" and body["version"] == 1
    assert body["data"]["total"] == 10 and body["needs_review"] is True
    assert body["review"] == {
        "total": ["Not found on the page"],
        "invoice_date": ["Required but missing"],
    }


def test_async_job_and_no_leftover_file(live, tmp_path, client):  # noqa: F811
    slug, api = live
    r = send(api, slug, pdf(tmp_path / "a.pdf", 1), "?async=true")
    assert r.status_code == 202
    for _ in range(200):
        job = api.get(f"/v1/jobs/{r.json()['id']}").json()
        if job["status"] == "done":
            break
        time.sleep(0.02)
    assert job["data"]["total"] == 10
    assert not list(client.app.state.store.files.iterdir())


def test_keys_are_required_scoped_and_revocable(live, tmp_path, client):  # noqa: F811
    slug, api = live
    file = pdf(tmp_path / "a.pdf", 1)
    job = send(api, slug, file).json()["id"]
    anonymous = TestClient(client.app, base_url="http://127.0.0.1:8000")
    assert send(anonymous, slug, file).status_code == 401
    other = project(client, name="Other")["slug"]
    client.post(f"/api/projects/{other}/versions")
    assert send(api, other, file).status_code == 401
    key = client.post(f"/api/projects/{other}/keys", json={"name": "x"}).json()
    stranger = TestClient(
        client.app,
        base_url="http://127.0.0.1:8000",
        headers={"Authorization": f"Bearer {key['key']}"},
    )
    assert stranger.get(f"/v1/jobs/{job}").status_code == 404
    listed = client.get(f"/api/projects/{slug}/keys").json()
    assert "key" not in listed[0] and "hash" not in listed[0]
    client.delete(f"/api/projects/{slug}/keys/{listed[0]['id']}")
    assert send(api, slug, file).status_code == 401
    assert key["key"].encode() not in (tmp_path / "data" / "docloop.db").read_bytes()


def test_a_version_never_changes(live, tmp_path, client, llm):  # noqa: F811
    slug, api = live
    client.patch(f"/api/projects/{slug}", json={"fields": [{"name": "claim_no"}]})
    assert "vendor" in send(api, slug, pdf(tmp_path / "a.pdf", 1)).json()["data"]
    assert "vendor" in llm.seen[-1][0]["content"]
    assert client.post(f"/api/projects/{slug}/versions").json()["number"] == 2
    assert list(send(api, slug, pdf(tmp_path / "a.pdf", 1)).json()["data"]) == ["claim_no"]
    client.post(f"/api/projects/{slug}/versions/1/activate")
    assert send(api, slug, pdf(tmp_path / "a.pdf", 1)).json()["version"] == 1


def test_unpublished_project_has_no_endpoint(client, tmp_path):  # noqa: F811
    slug = project(client)["slug"]
    key = client.post(f"/api/projects/{slug}/keys", json={"name": "x"}).json()["key"]
    api = TestClient(
        client.app, base_url="http://127.0.0.1:8000", headers={"Authorization": f"Bearer {key}"}
    )
    assert send(api, slug, pdf(tmp_path / "a.pdf", 1)).status_code == 409


def test_corrections_become_examples_for_other_documents(client, tmp_path, llm):  # noqa: F811
    slug = project(client)["slug"]
    done = approve(
        client, slug, pdf(tmp_path / "a.pdf", 1), vendor="Acme Trading Limited", total=77
    )
    assert len(llm.seen[-1]) == 2
    wait(client, upload(client, slug, pdf(tmp_path / "b.pdf", 1)))
    assert '"total": "77"' in llm.seen[-1][2]["content"]
    client.post(f"/api/documents/{done['id']}/retry")
    wait(client, done["id"])
    assert len(llm.seen[-1]) == 2  # never shown its own answer


def test_measure_before_and_after(client, tmp_path, llm):  # noqa: F811
    slug = project(client)["slug"]
    assert client.post(f"/api/projects/{slug}/evaluations").status_code == 409
    for n in "ab":
        approve(client, slug, pdf(tmp_path / f"{n}.pdf", 1), total=77)
    assert client.post(f"/api/projects/{slug}/evaluations").status_code == 202
    for _ in range(300):
        e = client.get(f"/api/projects/{slug}/evaluations").json()[0]
        if e["status"] == "done":
            break
        time.sleep(0.02)
    assert e["result"]["documents"] == 2
    assert e["result"]["plain"]["fields"]["total"] == {"right": 0, "of": 2}
    assert {"plain", "with_examples"} <= set(e["result"])
    sizes = [len(m) for m in llm.seen[-4:]]
    assert sorted(sizes) == [2, 2, 4, 4]


def test_export_download(client, tmp_path):  # noqa: F811
    slug = project(client)["slug"]
    assert client.get(f"/api/projects/{slug}/export").status_code == 409
    approve(client, slug, pdf(tmp_path / "a.pdf", 1))
    r = client.get(f"/api/projects/{slug}/export")
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert set(names) == {"train.jsonl", "valid.jsonl", "test.jsonl", "fields.json"}


def test_password_protects_the_ui_but_not_keyed_calls(tmp_path, llm):  # noqa: F811
    app = create_app(
        Settings(data=tmp_path / "d", password="hunter22"), ocr=FakeOCR(), llm_factory=lambda m: llm
    )
    c = TestClient(app, base_url="http://box.lan:8000")
    assert c.get("/api/projects").status_code == 401
    assert c.get("/api/projects", auth=("admin", "wrong")).status_code == 401
    assert c.get("/api/projects", auth=("admin", "hunter22")).status_code == 200
    assert c.get("/v1/jobs/x").json()["detail"] == "Invalid API key"


def test_api_with_examples_returns_only_what_is_in_the_callers_document(client, tmp_path, llm):  # noqa: F811
    slug = project(client)["slug"]
    approve(
        client,
        slug,
        pdf(tmp_path / "a.pdf", 1),
        customer="Private Customer Ltd",
        total=4321.5,
        due_date="2031-01-02",
    )
    client.post(f"/api/projects/{slug}/versions")
    key = client.post(f"/api/projects/{slug}/keys", json={"name": "x"}).json()["key"]
    api = TestClient(
        client.app, base_url="http://127.0.0.1:8000", headers={"Authorization": f"Bearer {key}"}
    )
    llm.reply = {
        **llm.reply,
        "customer": "Name: Private Customer Ltd",
        "total": "4321.5",
        "due_date": "2031-01-02",
        "line_items": [{"description": "Private Customer Ltd", "amount": "1"}],
    }
    body = send(api, slug, pdf(tmp_path / "b.pdf", 1)).json()
    assert not any(x in str(body) for x in ("Private Customer", "4321", "2031"))
    assert body["review"]["customer"] == ["Withheld: not found in this document"]
    assert body["data"]["vendor"] == "Acme Trading Limited"  # on the page, so fine to repeat


def test_publishing_without_examples(client, tmp_path):  # noqa: F811
    slug = project(client)["slug"]
    approve(client, slug, pdf(tmp_path / "a.pdf", 1))
    assert client.post(f"/api/projects/{slug}/versions").json()["examples"] == 1
    assert (
        client.post(f"/api/projects/{slug}/versions", json={"examples": False}).json()["examples"]
        == 0
    )


def test_api_errors_do_not_reveal_the_setup(live, tmp_path, llm):  # noqa: F811
    slug, api = live
    llm.error = "Cannot reach Ollama at http://10.0.0.5:11434"
    r = send(api, slug, pdf(tmp_path / "a.pdf", 1))
    assert r.status_code == 422 and "10.0.0.5" not in r.text
    assert "model" in r.json()["error"]


def test_files_of_abandoned_jobs_are_deleted(live, client):  # noqa: F811
    slug, _ = live
    store = client.app.state.store
    client.app.state.worker.stop()
    p = store.project(slug)
    job = store.add_job(p["id"], store.active_version(p["id"])["id"], "a.pdf", b"x")
    for _ in range(3):
        store.take_job()
        store.requeue_interrupted()
    assert store.job(job["id"], p["id"])["status"] == "failed"
    assert not list(store.files.iterdir())


def test_withheld_values_leave_no_trace_in_the_reasons():
    from docloop.pipeline.extract import assess
    from docloop.pipeline.read import Document
    from docloop.projects.examples import withhold_untraced
    from docloop.projects.fields import FieldDef
    from tests.test_fields_prompt import line

    fields = [
        FieldDef(name="invoice_date", type="date"),
        FieldDef(name="due_date", type="date"),
        FieldDef(name="currency"),
        FieldDef(name="code"),
    ]
    doc = Document(lines=[line("Due 2026-05-01", 0.1, 0.1)], pages_read=1, pages_total=1)
    data = {"invoice_date": "2026-06-01", "due_date": "2026-05-01", "currency": "EUR", "code": "X7"}
    r = withhold_untraced(assess(doc, fields, data), fields, doc)
    assert r.data == {
        "invoice_date": None,
        "due_date": "2026-05-01",
        "currency": "EUR",
        "code": None,
    }
    assert r.fields["due_date"].reasons == []


def test_api_reference_is_local_and_lists_only_the_public_api(client):  # noqa: F811
    assert all(p.startswith("/v1/") for p in client.get("/openapi.json").json()["paths"])
    page = client.get("/docs").text
    assert "https://" not in page
