from typing import Any, Protocol


class LLMError(RuntimeError):
    """The model server is unreachable or refused the request. The message is safe to show."""


class LLM(Protocol):
    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str: ...
