"""LLM client tests — provider chain, failover, config parsing. No network."""

import json

import httpx
import pytest

from app.services.ai import client as ai


def _response(content: str, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status,
        json={"choices": [{"message": {"content": content}}]},
        request=httpx.Request("POST", "http://x"),
    )


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("LLM_PROVIDERS", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)


class TestProviderConfig:
    def test_json_chain_order(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "local", "base_url": "http://a:1/v1", "model": "m1"},
                    {
                        "name": "remote",
                        "base_url": "https://b/v1",
                        "api_key": "k",
                        "model": "m2",
                    },
                ]
            ),
        )
        providers = ai.llm_providers()
        assert [p.name for p in providers] == ["local", "remote"]
        assert providers[1].chat_url == "https://b/v1/chat/completions"

    def test_single_provider_shorthand(self, monkeypatch) -> None:
        monkeypatch.setenv("LLM_BASE_URL", "http://a:1/v1")
        monkeypatch.setenv("LLM_MODEL", "m1")
        providers = ai.llm_providers()
        assert len(providers) == 1
        assert providers[0].model == "m1"

    def test_unconfigured(self) -> None:
        assert ai.llm_providers() == []
        assert not ai.llm_available()
        with pytest.raises(ai.LLMNotConfigured):
            ai.chat([{"role": "user", "content": "hi"}])

    def test_skips_incomplete_entries(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps([{"name": "bad"}, {"base_url": "http://a/v1", "model": "m"}]),
        )
        assert len(ai.llm_providers()) == 1


class TestChat:
    def test_first_provider_wins(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "a", "base_url": "http://a/v1", "model": "m"},
                    {"name": "b", "base_url": "http://b/v1", "model": "m"},
                ]
            ),
        )
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            return _response("ok")

        monkeypatch.setattr(ai.httpx, "post", fake_post)
        assert ai.chat([{"role": "user", "content": "hi"}]) == "ok"
        assert calls == ["http://a/v1/chat/completions"]

    def test_falls_back_on_5xx(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "a", "base_url": "http://a/v1", "model": "m"},
                    {"name": "b", "base_url": "http://b/v1", "model": "m"},
                ]
            ),
        )
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            if "a/v1" in url:
                return _response("err", status=503)
            return _response("fallback-ok")

        monkeypatch.setattr(ai.httpx, "post", fake_post)
        assert ai.chat([{"role": "user", "content": "hi"}]) == "fallback-ok"
        assert len(calls) == 2

    def test_falls_back_on_connect_error(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "a", "base_url": "http://a/v1", "model": "m"},
                    {"name": "b", "base_url": "http://b/v1", "model": "m"},
                ]
            ),
        )
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            if "a/v1" in url:
                raise httpx.ConnectError("refused")
            return _response("ok")

        monkeypatch.setattr(ai.httpx, "post", fake_post)
        assert ai.chat([{"role": "user", "content": "hi"}]) == "ok"

    def test_4xx_does_not_fall_back(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "a", "base_url": "http://a/v1", "model": "m"},
                    {"name": "b", "base_url": "http://b/v1", "model": "m"},
                ]
            ),
        )
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            return _response("bad request", status=400)

        monkeypatch.setattr(ai.httpx, "post", fake_post)
        with pytest.raises(ai.LLMError):
            ai.chat([{"role": "user", "content": "hi"}])
        assert len(calls) == 1

    def test_all_fail_raises(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps([{"name": "a", "base_url": "http://a/v1", "model": "m"}]),
        )
        monkeypatch.setattr(
            ai.httpx, "post", lambda *a, **k: _response("err", status=500)
        )
        with pytest.raises(ai.LLMError):
            ai.chat([{"role": "user", "content": "hi"}])

    def test_empty_content_falls_through(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {"name": "a", "base_url": "http://a/v1", "model": "m"},
                    {"name": "b", "base_url": "http://b/v1", "model": "m"},
                ]
            ),
        )

        def fake_post(url, **kwargs):
            if "a/v1" in url:
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "  "}}]},
                    request=httpx.Request("POST", "http://x"),
                )
            return _response("real")

        monkeypatch.setattr(ai.httpx, "post", fake_post)
        assert ai.chat([{"role": "user", "content": "hi"}]) == "real"
