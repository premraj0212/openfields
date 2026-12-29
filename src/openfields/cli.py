from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Annotated

import typer

from openfields.engines.llm.base import LLMError
from openfields.pipeline.extract import extract as run_extract
from openfields.pipeline.read import UnreadableDocument, read_document
from openfields.projects.templates import TEMPLATES

DEFAULT_MODEL = "ollama/qwen3.5:4b"
DATA_FOLDER = Path.home() / ".openfields"

app = typer.Typer(no_args_is_help=True, help="Turn documents into a private extraction API.")


@app.callback()
def main() -> None:
    pass


@app.command()
def extract(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    template: Annotated[str, typer.Option(help="invoice or receipt")] = "invoice",
    model: Annotated[str, typer.Option(help="For example ollama/qwen3.5:4b")] = DEFAULT_MODEL,
    max_pages: int = 10,
) -> None:
    """Extract fields from one document and print JSON."""
    from openfields.engines.llm import connect
    from openfields.engines.ocr.rapid import RapidOCREngine

    if template not in TEMPLATES:
        raise typer.BadParameter(f"choose from {', '.join(TEMPLATES)}", param_hint="--template")
    try:
        document = read_document(file, RapidOCREngine(), max_pages)
        result = run_extract(document, TEMPLATES[template], connect(model))
    except (UnreadableDocument, LLMError) as e:
        typer.secho(str(e), fg="red", err=True)
        raise typer.Exit(1) from e
    typer.echo(result.model_dump_json(indent=2))


@app.command()
def start(
    host: Annotated[str, typer.Option(help="Use 0.0.0.0 to share on your network")] = "127.0.0.1",
    port: int = 8000,
    data: Annotated[Path, typer.Option(help="Where documents are kept")] = DATA_FOLDER,
    open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Start the web app and the API."""
    import threading
    import webbrowser

    import uvicorn

    from openfields.api.app import Settings, create_app

    password = os.environ.get("OPENFIELDS_PASSWORD") or None
    local = host in ("127.0.0.1", "localhost", "::1")
    if not local and not password:
        typer.secho(
            "Refusing to share your documents without a password. Set OPENFIELDS_PASSWORD first.",
            fg="red",
            err=True,
        )
        raise typer.Exit(2)
    if password and len(password) < 8:
        typer.secho("OPENFIELDS_PASSWORD must have at least 8 characters.", fg="red", err=True)
        raise typer.Exit(2)
    server = create_app(Settings(data=data, password=password))
    url = f"http://{'localhost' if local else host}:{port}"
    typer.echo(f"OpenFields is starting at {url}  (press Ctrl+C to stop)")
    if open_browser and local:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(server, host=host, port=port, log_level="warning")


@app.command()
def doctor() -> None:
    """Check that everything OpenFields needs is ready."""
    from openfields.engines.llm import installed

    found = installed()
    names = [m["id"] for m in found["models"]]
    free = shutil.disk_usage(Path.home()).free / 1e9
    checks = [
        (not found["problems"], "Model server", "; ".join(found["problems"]) or "answering"),
        (
            DEFAULT_MODEL in names,
            "Default model",
            "installed"
            if DEFAULT_MODEL in names
            else f"run: ollama pull {DEFAULT_MODEL.partition('/')[2]}",
        ),
        (free > 5, "Disk space", f"{free:.0f} GB free"),
    ]
    for ok, name, detail in checks:
        typer.secho(f"{'ok ' if ok else 'fix'}  {name}: {detail}", fg="green" if ok else "yellow")
    if not all(ok for ok, *_ in checks):
        raise typer.Exit(1)
