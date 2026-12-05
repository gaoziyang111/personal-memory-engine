from __future__ import annotations

import json
from pathlib import Path

import httpx

from memory_engine.config import Settings
from memory_engine.llm.client import LLMClient


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        llm_base_url="https://api.deepseek.com",
        llm_api_key="local-test-key",
        llm_model="deepseek-flash",
    )


def test_openai_compatible_chat_request_and_json_parsing(tmp_path: Path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers["Authorization"]
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '```json\n{"memories": []}\n```'}}]},
        )

    client = LLMClient(_settings(tmp_path), httpx.Client(transport=httpx.MockTransport(handler)))
    result = client.chat_json(system_prompt="system", user_prompt="user")
    assert result == {"memories": []}
    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["authorization"] == "Bearer local-test-key"
    assert seen["payload"]["response_format"] == {"type": "json_object"}


def test_provider_that_rejects_json_mode_is_retried_without_response_format(tmp_path: Path):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        if len(calls) == 1:
            return httpx.Response(400, json={"error": "response_format unsupported"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"memories": []}'}}]},
        )

    client = LLMClient(_settings(tmp_path), httpx.Client(transport=httpx.MockTransport(handler)))
    result = client.chat_json(system_prompt="system", user_prompt="user")
    assert result == {"memories": []}
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]
