"""OpenRouter LLM service.

A thin async client around OpenRouter's OpenAI-compatible chat completions API
(via httpx). Exposes two helpers used by the summary service:

  * chat(): free-form completion.
  * chat_json(): forces a JSON object response and parses it.

Keeping all LLM access behind this one class means we can swap providers,
add retries, or add streaming in a single place.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import httpx

from app.infrastructure.config import get_settings
from app.infrastructure.utils.logger import get_logger

log = get_logger(__name__)


class OpenRouterError(RuntimeError):
    """Raised when the OpenRouter API call fails."""


class OpenRouterService:
    """Async wrapper over the OpenRouter chat completions endpoint."""

    def __init__(self) -> None:
        self._settings = get_settings()

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }

    async def chat(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        temperature: Optional[float] = None,
    ) -> str:
        """Send a chat completion request and return the assistant text."""
        if not self._settings.openrouter_api_key:
            raise OpenRouterError("OPENROUTER_API_KEY is not configured")

        payload: dict[str, Any] = {
            "model": self._settings.openrouter_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": self._settings.openrouter_max_tokens,
            "temperature": (
                temperature if temperature is not None else self._settings.openrouter_temperature
            ),
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        url = f"{self._settings.openrouter_base_url.rstrip('/')}/chat/completions"
        timeout = self._settings.openrouter_timeout_seconds
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=self._headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as exc:
            raise OpenRouterError(
                f"OpenRouter returned {exc.response.status_code}: {exc.response.text[:300]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise OpenRouterError(f"OpenRouter request failed: {exc}") from exc

        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise OpenRouterError(f"Unexpected OpenRouter response shape: {data}") from exc

    async def chat_json(self, system: str, user: str, *, temperature: Optional[float] = None) -> dict[str, Any]:
        """Chat completion that returns a parsed JSON object."""
        raw = await self.chat(system, user, json_mode=True, temperature=temperature)
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise OpenRouterError(f"Could not parse JSON from LLM: {raw[:300]}") from exc
