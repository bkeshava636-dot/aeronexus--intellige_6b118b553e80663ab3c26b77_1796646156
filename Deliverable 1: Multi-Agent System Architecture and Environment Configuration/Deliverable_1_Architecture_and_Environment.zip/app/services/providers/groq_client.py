"""Groq LLM client wrapper with primary and ordered fallback model support."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.config import GroqConfig
from app.services.providers.base import ProviderError, ProviderResult, mask_secret

logger = logging.getLogger(__name__)


class GroqClient:
    """Client for Groq OpenAI-compatible chat completions with model fallback."""

    def __init__(
        self,
        config: GroqConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport

    def _build_client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.config.base_url,
            timeout=self.config.timeout_seconds,
            transport=self._transport,
        )

    def generate_structured(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = True,
        require_live: bool = False,
    ) -> ProviderResult:
        """Call Groq chat completions, falling back across configured models."""
        if not self.config.is_configured:
            if require_live:
                raise ProviderError(
                    "GROQ_NOT_CONFIGURED",
                    "GROQ_API_KEY is not set in environment.",
                )
            mock_payload = {
                "summary": "Mock recovery plan generated because GROQ_API_KEY is not configured.",
                "recommended_actions": [
                    "Hold connecting passengers on standby gate",
                    "Notify affected passengers via WhatsApp sandbox",
                ],
                "confidence": "mock",
            }
            return ProviderResult(
                data=mock_payload if json_mode else json.dumps(mock_payload),
                data_source="mock",
                provider="groq",
                model=self.config.primary_model,
                attempts=({"model": self.config.primary_model, "status": "mock"},),
            )

        attempts: list[dict[str, Any]] = []
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        with self._build_client() as client:
            for model in self.config.ordered_models:
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}

                try:
                    response = client.post("/chat/completions", json=payload, headers=headers)
                except httpx.TimeoutException as exc:
                    attempts.append({"model": model, "status": "timeout", "error": str(exc)})
                    logger.warning("Groq timeout on model=%s (%s)", model, mask_secret(self.config.api_key))
                    continue
                except httpx.RequestError as exc:
                    attempts.append({"model": model, "status": "request_error", "error": str(exc)})
                    logger.warning("Groq request error on model=%s", model)
                    continue

                if response.status_code == 429:
                    attempts.append({"model": model, "status": "rate_limited", "http_status": 429})
                    logger.warning("Groq rate limit (429) on model=%s; trying fallback", model)
                    continue

                if response.status_code >= 500:
                    attempts.append(
                        {"model": model, "status": "server_error", "http_status": response.status_code}
                    )
                    logger.warning(
                        "Groq server error (%s) on model=%s; trying fallback",
                        response.status_code,
                        model,
                    )
                    continue

                if response.status_code in (400, 404):
                    attempts.append(
                        {
                            "model": model,
                            "status": "model_or_request_error",
                            "http_status": response.status_code,
                        }
                    )
                    logger.warning(
                        "Groq rejected model=%s with status=%s; trying fallback",
                        model,
                        response.status_code,
                    )
                    continue

                if response.status_code in (401, 403):
                    raise ProviderError(
                        "GROQ_AUTH_ERROR",
                        f"Groq authentication failed with HTTP {response.status_code}.",
                        status_code=response.status_code,
                        retryable=False,
                    )

                if response.status_code != 200:
                    attempts.append(
                        {"model": model, "status": "http_error", "http_status": response.status_code}
                    )
                    continue

                try:
                    body = response.json()
                    content = body["choices"][0]["message"]["content"]
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    attempts.append({"model": model, "status": "malformed_response", "error": str(exc)})
                    continue

                if json_mode:
                    try:
                        parsed = json.loads(content)
                    except (ValueError, TypeError) as exc:
                        attempts.append({"model": model, "status": "invalid_json", "error": str(exc)})
                        continue
                    attempts.append({"model": model, "status": "success"})
                    return ProviderResult(
                        data=parsed,
                        data_source="live",
                        provider="groq",
                        model=model,
                        attempts=tuple(attempts),
                    )

                attempts.append({"model": model, "status": "success"})
                return ProviderResult(
                    data=content,
                    data_source="live",
                    provider="groq",
                    model=model,
                    attempts=tuple(attempts),
                )

        raise ProviderError(
            "GROQ_ALL_MODELS_FAILED",
            f"All configured Groq models failed: {', '.join(self.config.ordered_models)}",
            retryable=True,
        )

    def health_check(self) -> ProviderResult:
        """Run a minimal connectivity check against Groq (or mock when unconfigured)."""
        return self.generate_structured(
            [
                {"role": "system", "content": "Reply with valid JSON containing status='ok'."},
                {"role": "user", "content": '{"ping": true}'},
            ],
            temperature=0.0,
            max_tokens=256,
            json_mode=True,
        )
