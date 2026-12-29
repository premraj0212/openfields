"""Models are written as provider/name, for example ollama/qwen3.5:4b."""

import os

from docloop.engines.llm.base import LLM, LLMError
from docloop.engines.llm.ollama import DEFAULT_URL, Ollama


def connect(model: str) -> LLM:
    provider, _, name = model.partition("/")
    if provider == "ollama" and name:
        return Ollama(name, os.environ.get("OLLAMA_URL", DEFAULT_URL))
    raise LLMError(f"Unknown model: {model}")
