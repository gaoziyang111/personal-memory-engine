from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx

from ..config import Settings
from ..errors import LLMInvalidResponseError, LLMUnavailableError

logger = logging.getLogger(__name__)


def _strip_json_fences(value: str) -> str:
    value = value.strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.IGNORECASE)
        value = re.sub(r"\s*```$", "", value)
    return value.strip()


class LLMClient:
    """Small OpenAI-compatible chat client; no provider-specific behavior in callers."""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = http_client
        self._owns_client = http_client is None

    @property
    def configured(self) -> bool:
        return self.settings.llm_configured

    def close(self) -> None:
        if self._client is not None and self._owns_client:
            self._client.close()

    def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 2500,
    ) -> dict[str, Any]:
        if not self.settings.llm_configured:
            raise LLMUnavailableError(
                "LLM is not configured; set PME_LLM_BASE_URL, PME_LLM_API_KEY and PME_LLM_MODEL"
            )
        if not self.settings.llm_base_url:
            raise LLMUnavailableError("LLM base URL is empty")
        url = self.settings.llm_base_url.rstrip("/") + "/chat/completions"
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        if self.settings.llm_json_mode:
            payload["response_format"] = {"type": "json_object"}

        client = self._client or httpx.Client(timeout=self.settings.llm_timeout_seconds)
        try:
            response = self._request_with_retry(client, url, payload, self._auth_headers())
            if response.status_code == 400 and "response_format" in payload:
                logger.info(
                    "provider rejected response_format; retrying with prompt-only JSON mode"
                )
                payload.pop("response_format", None)
                response = self._request_with_retry(client, url, payload, self._auth_headers())
            if response.status_code >= 400:
                raise LLMUnavailableError(
                    "LLM request failed",
                    details={"status_code": response.status_code, "body": response.text[:500]},
                )
            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMInvalidResponseError(
                    "LLM response did not contain a chat completion"
                ) from exc
            if not isinstance(content, str) or not content.strip():
                raise LLMInvalidResponseError("LLM returned empty content")
            try:
                parsed = json.loads(_strip_json_fences(content))
            except json.JSONDecodeError as exc:
                raise LLMInvalidResponseError(
                    "LLM did not return valid JSON", details={"preview": content[:500]}
                ) from exc
            if not isinstance(parsed, dict):
                raise LLMInvalidResponseError("LLM JSON root must be an object")
            return parsed
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                "Unable to reach the configured LLM endpoint", details={"reason": str(exc)}
            ) from exc
        finally:
            if self._client is None:
                client.close()

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.llm_api_key}"}

    @staticmethod
    def _request_with_retry(
        client: httpx.Client,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> httpx.Response:
        last_response: httpx.Response | None = None
        for attempt in range(3):
            response = client.post(url, headers=headers, json=payload)
            last_response = response
            if response.status_code not in {429, 500, 502, 503, 504}:
                return response
            time.sleep(0.35 * (2**attempt))
        assert last_response is not None
        return last_response


class EmbeddingClient:
    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = http_client
        self._owns_client = http_client is None

    @property
    def configured(self) -> bool:
        return self.settings.embedding_configured

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.configured:
            raise LLMUnavailableError("Embedding provider is not configured")
        if not texts:
            return []
        url = (self.settings.embedding_base_url or "").rstrip("/") + "/embeddings"
        payload = {"model": self.settings.embedding_model, "input": texts}
        headers = {"Authorization": f"Bearer {self.settings.embedding_api_key}"}
        client = self._client or httpx.Client(timeout=self.settings.llm_timeout_seconds)
        try:
            response = client.post(url, headers=headers, json=payload)
            if response.status_code >= 400:
                raise LLMUnavailableError(
                    "Embedding request failed",
                    details={"status_code": response.status_code, "body": response.text[:500]},
                )
            data = response.json()
            vectors = [item["embedding"] for item in data["data"]]
            if len(vectors) != len(texts) or not all(
                isinstance(vector, list) for vector in vectors
            ):
                raise LLMInvalidResponseError("Embedding response shape is invalid")
            return [[float(value) for value in vector] for vector in vectors]
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                "Unable to reach the embedding endpoint", details={"reason": str(exc)}
            ) from exc
        finally:
            if self._client is None:
                client.close()
