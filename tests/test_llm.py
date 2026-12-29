import json

import httpx
import pytest

from openfields.engines.llm.base import LLMError
from openfields.engines.llm.openai_compatible import OpenAICompatible


def server(reply, seen):
    def answer(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": reply}]})

    llm = OpenAICompatible("tuned", "http://models.test/v1/")
    llm._http = httpx.Client(transport=httpx.MockTransport(answer))
    return llm


def test_openai_compatible_servers_are_asked_not_to_think():
    """Otherwise Qwen spends the whole reply thinking and never answers."""
    seen = []
    llm = server({"content": '{"a": 1}'}, seen)
    assert llm.complete([{"role": "user", "content": "x"}], {"type": "object"}) == '{"a": 1}'
    assert seen[0]["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_reply_with_only_thinking_is_explained():
    with pytest.raises(LLMError, match="without an answer"):
        server({"content": None, "reasoning": "Let me see"}, []).complete([], {})
