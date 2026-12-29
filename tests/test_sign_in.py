import pytest
from fastapi.testclient import TestClient

from openfields.api import session
from openfields.api.app import Settings, create_app
from tests.test_read_extract import FakeOCR

PASSWORD = "hunter22"


@pytest.fixture
def client(tmp_path):
    app = create_app(
        Settings(data=tmp_path / "d", password=PASSWORD), ocr=FakeOCR(), llm_factory=lambda m: None
    )
    with TestClient(app, base_url="http://docs.example", headers={"X-OpenFields": "1"}) as c:
        yield c


def sign_in(c, password=PASSWORD):
    return c.post("/api/session", json={"password": password})


def test_signing_in_and_out(client):
    assert client.get("/api/session").json() == {"required": True, "signed_in": False}
    r = client.get("/api/projects")
    assert r.status_code == 401 and "www-authenticate" not in r.headers  # no browser pop-up
    assert sign_in(client, "wrong").status_code == 401
    assert client.get("/api/projects").status_code == 401

    r = sign_in(client)
    assert r.status_code == 200 and PASSWORD not in r.headers["set-cookie"]
    assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=strict" in r.headers["set-cookie"]
    assert client.get("/api/projects").status_code == 200
    assert client.get("/api/session").json() == {"required": True, "signed_in": True}

    old = client.cookies["openfields_session"]
    client.delete("/api/session")
    client.cookies.set("openfields_session", old)
    assert client.get("/api/projects").status_code == 401  # a copied cookie stops working too


def test_only_the_sign_in_page_is_open(client):
    assert client.get("/").status_code in (200, 404)  # 404 when the web app is not built
    for path in ("/docs", "/openapi.json"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.get("/assets/../api/projects").status_code != 200
    assert client.get("/assets/%2e%2e/api/projects").status_code != 200


def test_a_made_up_host_does_not_get_past_the_password(client):
    for host in ("x/v1/?", "x/v1/#", "x/assets/?", "x/api/session?"):
        assert client.get("/api/projects", headers={"Host": host}).status_code == 401


def test_guessing_is_slowed_down(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(session.time, "monotonic", lambda: now[0])
    assert [sign_in(client, "wrong").status_code for _ in range(11)] == [401] * 10 + [429]
    assert sign_in(client).status_code == 429
    now[0] += 61
    assert sign_in(client).status_code == 200


def test_one_guesser_does_not_lock_out_the_others():
    s = session.Sessions(PASSWORD)
    for i in range(10):
        s.start("wrong", f"2001:db8::{i}")
    with pytest.raises(session.HTTPException):
        s.start(PASSWORD, "2001:db8::ffff")  # same network
    assert s.start(PASSWORD, "192.168.1.5")


def test_many_addresses_do_not_get_many_guesses(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(session.time, "monotonic", lambda: now[0])
    s, tried = session.Sessions(PASSWORD), 0
    for i in range(5000):  # 100 a second for 50 seconds, each from a new address
        now[0] += 0.01
        try:
            s.start("wrong", f"10.0.{i // 250}.{i % 250}")
            tried += 1
        except session.HTTPException:
            pass
    assert tried < 360 and len(s._wrong) == tried
    now[0] += 1
    assert s.start(PASSWORD, "192.168.1.5")  # the owner can still get in


def test_sessions_end_after_a_week(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(session.time, "monotonic", lambda: now[0])
    sign_in(client)
    now[0] += 7 * 24 * 3600 + 1
    assert client.get("/api/projects").status_code == 401


def test_other_websites_cannot_sign_you_in(client):
    del client.headers["X-OpenFields"]
    assert client.post("/api/session", json={"password": PASSWORD}).status_code == 403


def test_no_password_means_no_sign_in(tmp_path):
    app = create_app(Settings(data=tmp_path / "d"), ocr=FakeOCR(), llm_factory=lambda m: None)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        assert c.get("/api/session").json() == {"required": False, "signed_in": True}
