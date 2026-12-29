"""Models are written as provider/name, for example ollama/qwen3.5:4b."""

from __future__ import annotations

import os
from typing import Any

import httpx

from openfields.engines.llm.base import LLM, LLMError
from openfields.engines.llm.ollama import DEFAULT_URL, Ollama
from openfields.engines.llm.openai_compatible import OpenAICompatible


def _ollama_url() -> str:
    return os.environ.get("OPENFIELDS_OLLAMA_URL", DEFAULT_URL).rstrip("/")


def _openai() -> tuple[str | None, str | None]:
    return os.environ.get("OPENFIELDS_OPENAI_URL"), os.environ.get("OPENFIELDS_OPENAI_KEY")


def connect(model: str) -> LLM:
    provider, _, name = model.partition("/")
    if provider == "ollama" and name:
        return Ollama(name, _ollama_url())
    if provider == "openai" and name:
        url, key = _openai()
        if not url:
            raise LLMError("Set OPENFIELDS_OPENAI_URL to use this model")
        return OpenAICompatible(name, url, key)
    raise LLMError(f"Unknown model: {model}")


def installed() -> dict[str, Any]:
    """Models that can be chosen now, and what is wrong if a server does not answer."""
    models, problems = [], []
    with httpx.Client(trust_env=False, timeout=4) as http:
        try:
            for m in http.get(f"{_ollama_url()}/api/tags").raise_for_status().json()["models"]:
                models.append(
                    {"id": f"ollama/{m['name']}", "digest": m["digest"], "size": m["size"]}
                )
        except (httpx.HTTPError, KeyError, ValueError):
            problems.append(f"Ollama is not answering at {_ollama_url()}")
        url, key = _openai()
        if url:
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            try:
                r = http.get(f"{url.rstrip('/')}/models", headers=headers).raise_for_status()
                models += [{"id": f"openai/{m['id']}", "digest": None} for m in r.json()["data"]]
            except (httpx.HTTPError, KeyError, ValueError):
                problems.append(f"The model server is not answering at {url}")
    return {"models": models, "problems": problems}


def digest(model: str) -> str | None:
    """Fingerprint of an Ollama model, so a published version can notice a changed model."""
    return next((m["digest"] for m in installed()["models"] if m["id"] == model), None)
