from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from docloop.engines.llm.base import LLMError
from docloop.pipeline.extract import extract as run_extract
from docloop.pipeline.read import UnreadableDocument, read_document
from docloop.projects.templates import TEMPLATES

DEFAULT_MODEL = "qwen3.5:4b"

app = typer.Typer(no_args_is_help=True, help="Turn documents into a private extraction API.")


@app.callback()
def main() -> None:
    pass


@app.command()
def extract(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    template: Annotated[str, typer.Option(help="invoice or receipt")] = "invoice",
    model: Annotated[str, typer.Option(help="Ollama model name")] = DEFAULT_MODEL,
    max_pages: int = 10,
) -> None:
    """Extract fields from one document and print JSON."""
    from docloop.engines.llm.ollama import Ollama
    from docloop.engines.ocr.rapid import RapidOCREngine

    if template not in TEMPLATES:
        raise typer.BadParameter(f"choose from {', '.join(TEMPLATES)}", param_hint="--template")
    try:
        document = read_document(file, RapidOCREngine(), max_pages)
        result = run_extract(document, TEMPLATES[template], Ollama(model))
    except (UnreadableDocument, LLMError) as e:
        typer.secho(str(e), fg="red", err=True)
        raise typer.Exit(1) from e
    typer.echo(result.model_dump_json(indent=2))
