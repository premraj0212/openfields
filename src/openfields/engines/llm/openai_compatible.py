"""Any local server that speaks the OpenAI chat format, such as mlx_lm.server or vLLM."""

from __future__ import annotations

from typing import Any

import httpx

from openfields.engines.llm.base import LLMError


class OpenAICompatible:
    def __init__(self, model: str, url: str, key: str | None = None, timeout: float = 300):
        self.model, self.url = model, url.rstrip("/")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._http = httpx.Client(
            trust_env=False, headers=headers, timeout=httpx.Timeout(timeout, connect=5)
        )

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": 4096,
            # Read by mlx_lm.server, vLLM and llama.cpp; thinking models are slow without it.
            "chat_template_kwargs": {"enable_thinking": False},
            # Servers without schema support ignore this; replies are validated either way.
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "strict": True, "schema": schema},
            },
        }
        try:
            r = self._http.post(f"{self.url}/chat/completions", json=body)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as e:
            detail = f"{e.response.status_code}: {e.response.text[:300]}"
            raise LLMError(f"Model server error {detail}") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Cannot reach the model server at {self.url}") from e
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise LLMError("The model server sent an unexpected reply") from e
        if not content:
            raise LLMError("The model server replied without an answer")
        return content
