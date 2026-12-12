"""Unit tests for Groq primary and ordered fallback model handling (Tasks 1.1.1, 1.2.2)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import load_config
from app.services.providers import GroqClient, ProviderError


def _make_groq_config(**overrides: str):
    env = {
        "GROQ_API_KEY": "gsk_test_dummy_key_value",
        "GROQ_PRIMARY_MODEL": "llama-3.3-70b-versatile",
        "GROQ_FALLBACK_MODELS": "llama-3.1-8b-instant,llama3-70b-8192",
    }
    env.update(overrides)
    return load_config(env, load_dotenv_file=False).groq


def test_groq_mock_mode_when_key_missing():
    cfg = load_config({}, load_dotenv_file=False).groq
    client = GroqClient(cfg)

    result = client.health_check()
    assert result.data_source == "mock"
    assert result.provider == "groq"
    assert result.model == "llama-3.3-70b-versatile"
    assert isinstance(result.data, dict)


def test_groq_primary_model_order_and_success():
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_models.append(body["model"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": json.dumps({"status": "ok", "plan": "hold gate"})}}
                ]
            },
        )

    cfg = _make_groq_config()
    assert cfg.ordered_models == (
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "llama3-70b-8192",
    )

    client = GroqClient(cfg, transport=httpx.MockTransport(handler))
    result = client.generate_structured([{"role": "user", "content": "test"}])

    assert seen_models == ["llama-3.3-70b-versatile"]
    assert result.data_source == "live"
    assert result.model == "llama-3.3-70b-versatile"
    assert result.data == {"status": "ok", "plan": "hold gate"}


def test_groq_falls_back_on_rate_limit_and_invalid_json():
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        seen_models.append(model)
        if model == "llama-3.3-70b-versatile":
            return httpx.Response(429, json={"error": {"message": "Rate limit reached"}})
        if model == "llama-3.1-8b-instant":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "not valid json"}}]},
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps({"recovered": True})}}]},
        )

    cfg = _make_groq_config()
    client = GroqClient(cfg, transport=httpx.MockTransport(handler))
    result = client.generate_structured([{"role": "user", "content": "recover"}])

    assert seen_models == [
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "llama3-70b-8192",
    ]
    assert result.model == "llama3-70b-8192"
    assert result.data == {"recovered": True}
    assert len(result.attempts) == 3
    assert result.attempts[0]["status"] == "rate_limited"
    assert result.attempts[1]["status"] == "invalid_json"
    assert result.attempts[2]["status"] == "success"


def test_groq_falls_back_on_timeout():
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        seen_models.append(model)
        if model == "llama-3.3-70b-versatile":
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps({"ok": True})}}]},
        )

    cfg = _make_groq_config()
    client = GroqClient(cfg, transport=httpx.MockTransport(handler))
    result = client.generate_structured([{"role": "user", "content": "ping"}])

    assert seen_models == ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
    assert result.model == "llama-3.1-8b-instant"


def test_groq_raises_when_all_models_fail():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "Service unavailable"}})

    cfg = _make_groq_config()
    client = GroqClient(cfg, transport=httpx.MockTransport(handler))

    with pytest.raises(ProviderError) as exc_info:
        client.generate_structured([{"role": "user", "content": "fail"}])

    assert exc_info.value.code == "GROQ_ALL_MODELS_FAILED"
