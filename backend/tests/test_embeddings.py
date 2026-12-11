"""Embedding provider tests — OpenAI-compat and Gemini batch paths."""

import json

import httpx
import pytest

from app.services.ai import embeddings as emb


def _ok(vectors):
    return httpx.Response(
        200, json={"embeddings": [{"values": v} for v in vectors]},
        request=httpx.Request("POST", "http://x"),
    )


class TestBatchGoogle:
    def test_uses_native_batch_endpoint(self, monkeypatch) -> None:
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return _ok([[1.0, 0.0], [0.0, 1.0]])

        monkeypatch.setattr(emb.httpx, "post", fake_post)
        provider = emb.LLMProvider(
            name="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key="k",
            model="gemini-3.5-flash",
            embedding_model="gemini-embedding-001",
            embedding_batch=True,
        )
        out = emb._embed_once(provider, ["a", "b"])
        assert out == [[1.0, 0.0], [0.0, 1.0]]
        url, kwargs = calls[0]
        assert url.endswith("/models/gemini-embedding-001:batchEmbedContents")
        assert "openai" not in url
        assert kwargs["headers"]["x-goog-api-key"] == "k"
        assert kwargs["json"]["requests"][0]["model"] == "models/gemini-embedding-001"

    def test_batch_flag_ignored_for_non_google(self, monkeypatch) -> None:
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            return httpx.Response(
                200,
                json={"data": [{"index": 0, "embedding": [1.0]}]},
                request=httpx.Request("POST", "http://x"),
            )

        monkeypatch.setattr(emb.httpx, "post", fake_post)
        provider = emb.LLMProvider(
            name="local",
            base_url="http://localhost:1234/v1",
            api_key="",
            model="local-model",
            embedding_batch=True,
        )
        emb._embed_once(provider, ["a"])
        assert calls[0].endswith("/v1/embeddings")


class TestProviderParsing:
    def test_embedding_fields_parse(self, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            json.dumps(
                [
                    {
                        "name": "g",
                        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                        "api_key": "k",
                        "model": "m",
                        "embedding_model": "gemini-embedding-2",
                        "embedding_batch": True,
                    }
                ]
            ),
        )
        from app.services.ai.client import llm_providers

        providers = llm_providers()
        # DB may override env in dev; parse entries directly instead.
        from app.services.ai.client import _parse_provider_entries

        parsed = _parse_provider_entries(
            json.loads(__import__("os").environ["LLM_PROVIDERS"])
        )
        assert parsed[0].embedding_model == "gemini-embedding-2"
        assert parsed[0].embedding_batch is True
        assert providers  # env chain still resolves


class TestEmbedCached:
    def test_unchanged_text_skips_api(self, monkeypatch) -> None:
        calls = []

        def fake_embed(texts):
            calls.append(len(texts))
            return [[1.0, 0.0] for _ in texts]

        monkeypatch.setattr(emb, "embed_texts", fake_embed)
        monkeypatch.setattr(emb, "_embedding_salt", lambda: "test-model")

        texts = ["job description one", "job description two"]
        vecs, refreshed, keys = emb.embed_texts_cached(texts, [None, None], [None, None])
        assert refreshed == {0, 1}
        assert calls == [2]

        # Second pass with stored keys+vectors → zero API calls.
        stored = [__import__("json").dumps(v) for v in vecs]
        vecs2, refreshed2, _ = emb.embed_texts_cached(texts, keys, stored)
        assert refreshed2 == set()
        assert calls == [2]
        assert vecs2 == vecs

    def test_changed_text_reembeds_only_that_item(self, monkeypatch) -> None:
        calls = []

        def fake_embed(texts):
            calls.append(list(texts))
            return [[float(len(t)), 0.0] for t in texts]

        monkeypatch.setattr(emb, "embed_texts", fake_embed)
        monkeypatch.setattr(emb, "_embedding_salt", lambda: "m")

        texts = ["same", "changed"]
        vecs, refreshed, keys = emb.embed_texts_cached(texts, [None, None], [None, None])
        stored = [__import__("json").dumps(v) for v in vecs]
        texts[1] = "changed v2"
        vecs2, refreshed2, keys2 = emb.embed_texts_cached(texts, keys, stored)
        assert refreshed2 == {1}
        assert calls[-1] == ["changed v2"]
