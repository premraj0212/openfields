from typer.testing import CliRunner

from docloop.cli import app

run = CliRunner().invoke


def test_refuses_to_share_without_a_password(monkeypatch):
    monkeypatch.delenv("DOCLOOP_PASSWORD", raising=False)
    r = run(app, ["start", "--host", "0.0.0.0"])
    assert r.exit_code == 2 and "DOCLOOP_PASSWORD" in r.output
    monkeypatch.setenv("DOCLOOP_PASSWORD", "short")
    assert run(app, ["start", "--host", "0.0.0.0"]).exit_code == 2


def test_doctor_says_how_to_fix_things(monkeypatch):
    monkeypatch.setattr(
        "docloop.engines.llm.installed", lambda: {"models": [], "problems": ["Ollama is off"]}
    )
    r = run(app, ["doctor"])
    assert r.exit_code == 1 and "Ollama is off" in r.output and "ollama pull" in r.output
