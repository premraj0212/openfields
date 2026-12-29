from __future__ import annotations

from typing import Any

import httpx

from openfields.engines.llm.base import LLMError

DEFAULT_URL = "http://127.0.0.1:11434"


class Ollama:
    def __init__(
        self, model: str, url: str = DEFAULT_URL, context: int = 16384, timeout: float = 300
    ):
        self.model, self.url, self.context = model, url.rstrip("/"), context
        self._http = httpx.Client(trust_env=False, timeout=httpx.Timeout(timeout, connect=5))
        self.last_usage: dict[str, int] = {}

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": self.context, "num_predict": 4096},
        }
        try:
            r = self._http.post(f"{self.url}/api/chat", json=body)
        except httpx.TimeoutException as e:
            raise LLMError(f"{self.model} took too long to answer.") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Cannot reach Ollama at {self.url}. Is it running?") from e
        if r.status_code == 404:
            raise LLMError(f"Model not installed. Run: ollama pull {self.model}")
        if r.is_error:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        reply = r.json()
        self.last_usage = {k: reply.get(k, 0) for k in ("prompt_eval_count", "eval_count")}
        # Ollama silently drops the start of a prompt that does not fit.
        if self.last_usage["prompt_eval_count"] >= self.context - 1:
            raise LLMError("This document is too long for the model's context window.")
        return reply["message"]["content"]
