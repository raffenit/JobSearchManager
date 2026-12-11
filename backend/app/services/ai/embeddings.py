"""Text embeddings over the same provider chain as chat completions.

Used for semantic resume↔job similarity — far better discrimination than
keyword coverage (catches synonyms and concept overlap). Any provider
that serves OpenAI-style POST {base_url}/embeddings works; the model is
`embedding_model` on the provider entry, or a sensible per-host default.

Providers without a working embeddings endpoint are skipped silently —
callers fall back to keyword scoring.
"""

import hashlib
import json
import logging
import math
import re
import time
from typing import Any

import httpx

from app.services.ai.client import LLMProvider, llm_providers

log = logging.getLogger(__name__)

_DEFAULT_EMBEDDING_MODELS = {
    "generativelanguage.googleapis.com": "gemini-embedding-001",
}


def _embedding_model(provider: LLMProvider) -> str:
    if provider.embedding_model:
        return provider.embedding_model
    for host, model in _DEFAULT_EMBEDDING_MODELS.items():
        if host in provider.base_url:
            return model
    # llama.cpp / LM Studio expose the chat model's embeddings too.
    return provider.model


def _embed_batch_google(provider: LLMProvider, texts: list[str]) -> list[list[float]]:
    """Gemini-native batchEmbedContents — higher throughput on paid tiers.

    Opt-in via provider.embedding_batch; uses the native v1beta endpoint
    (not the OpenAI-compat shim) so it needs a generativelanguage host.
    """
    model = _embedding_model(provider)
    # .../v1beta/openai/ → .../v1beta  (native REST root)
    native = re.sub(r"/openai/?$", "", provider.base_url.rstrip("/"))
    url = f"{native}/models/{model}:batchEmbedContents"
    headers = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["x-goog-api-key"] = provider.api_key
    payload = {
        "requests": [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": t}]},
            }
            for t in texts
        ]
    }
    response = httpx.post(url, headers=headers, json=payload, timeout=120.0)
    for wait in (20.0, 45.0):
        if response.status_code != 429:
            break
        time.sleep(wait)
        response = httpx.post(url, headers=headers, json=payload, timeout=120.0)
    if response.status_code == 429:
        raise RuntimeError(f"{provider.name}: HTTP 429")
    if response.status_code >= 500:
        raise RuntimeError(f"{provider.name}: HTTP {response.status_code}")
    response.raise_for_status()
    rows = response.json().get("embeddings") or []
    vectors = [r.get("values") or r.get("embedding") for r in rows]
    if len(vectors) != len(texts) or any(not isinstance(v, list) for v in vectors):
        raise RuntimeError(f"{provider.name}: malformed batch embeddings response")
    return vectors


def _embed_once(provider: LLMProvider, texts: list[str]) -> list[list[float]]:
    if provider.embedding_batch and "generativelanguage.googleapis.com" in provider.base_url:
        return _embed_batch_google(provider, texts)
    url = f"{provider.base_url.rstrip('/')}/embeddings"
    headers = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    payload: dict[str, Any] = {
        "model": _embedding_model(provider),
        "input": texts,
    }
    response = httpx.post(url, headers=headers, json=payload, timeout=60.0)
    # 429s are per-minute quota — back off progressively, up to ~3 tries.
    for wait in (20.0, 45.0):
        if response.status_code != 429:
            break
        time.sleep(wait)
        response = httpx.post(url, headers=headers, json=payload, timeout=60.0)
    if response.status_code == 429:
        raise RuntimeError(f"{provider.name}: HTTP 429")
    if response.status_code >= 500:
        raise RuntimeError(f"{provider.name}: HTTP {response.status_code}")
    response.raise_for_status()
    data = response.json()
    rows = data.get("data") or []
    # OpenAI shape: [{"index": i, "embedding": [...]}, ...] — sort by index.
    rows = sorted(rows, key=lambda r: r.get("index", 0))
    vectors = [r.get("embedding") for r in rows]
    if len(vectors) != len(texts) or any(not isinstance(v, list) for v in vectors):
        raise RuntimeError(f"{provider.name}: malformed embeddings response")
    return vectors


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed texts via the first provider with a working embeddings API.

    Raises LLMError-style RuntimeError when every provider fails; callers
    should treat embeddings as best-effort and fall back to keyword scores.
    """
    providers = llm_providers()
    if not providers:
        raise RuntimeError("no LLM providers configured")
    last_error: Exception | None = None
    for provider in providers:
        try:
            # Chunk by character budget — providers cap tokens per request,
            # and ~50k chars stays well under typical embedding limits.
            out: list[list[float]] = []
            batch: list[str] = []
            batch_chars = 0
            for text in texts:
                clipped = text[:8000]
                if batch and batch_chars + len(clipped) > 50_000:
                    out.extend(_embed_once(provider, batch))
                    batch, batch_chars = [], 0
                    time.sleep(1.0)  # stay under per-minute rate limits
                batch.append(clipped)
                batch_chars += len(clipped)
            if batch:
                out.extend(_embed_once(provider, batch))
            return out
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            log.warning("embeddings provider %s failed: %s", provider.name, exc)
            last_error = exc
            continue
    raise RuntimeError(f"all embedding providers failed: {last_error}")


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def content_hash(text: str) -> str:
    """Stable hash of the exact string sent to the embedding API."""
    return hashlib.sha256(text[:8000].encode("utf-8", "replace")).hexdigest()[:24]


def _parse_vector(raw: str | None) -> list[float] | None:
    if not raw:
        return None
    try:
        vec = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    return vec if isinstance(vec, list) and vec and isinstance(vec[0], (int, float)) else None


def _embedding_salt() -> str:
    """Model identity folded into cache keys — switching embedding_model
    invalidates stored vectors automatically."""
    try:
        providers = llm_providers()
        return _embedding_model(providers[0]) if providers else ""
    except Exception:
        return ""


def _cache_key(text: str, salt: str) -> str:
    return f"{salt}:{content_hash(text)}"


def embed_texts_cached(
    texts: list[str],
    cached_keys: list[str | None],
    cached_vectors: list[str | None],
) -> tuple[list[list[float]], set[int], list[str]]:
    """Embed only texts whose content changed; reuse stored vectors.

    Paid embedding APIs bill per token — re-embedding an unchanged job
    description on every rescore wastes quota. `cached_keys` /
    `cached_vectors` are the stored embedding_hash / embedding JSON per
    text. Returns (vectors, refreshed_indices, cache_keys); callers
    persist vectors + keys for the refreshed indices.
    """
    salt = _embedding_salt()
    keys = [_cache_key(t, salt) for t in texts]
    vectors: list[list[float] | None] = [None] * len(texts)
    todo: list[int] = []
    for i, text in enumerate(texts):
        vec = (
            _parse_vector(cached_vectors[i])
            if cached_keys[i] == keys[i]
            else None
        )
        if vec is None:
            todo.append(i)
        else:
            vectors[i] = vec
    if todo:
        fresh = embed_texts([texts[i] for i in todo])
        for i, vec in zip(todo, fresh):
            vectors[i] = vec
    assert all(v is not None for v in vectors)
    return vectors, set(todo), keys  # type: ignore[return-value]


def similarity_scores(reference: str, texts: list[str]) -> list[float] | None:
    """Cosine similarity ×100 of each text vs the reference embedding.

    Returns None when embeddings are unavailable — callers should fall
    back to keyword scoring. One batched API call for the whole list.
    """
    if not texts:
        return []
    # Truncate — embedding models cap input tokens; ~8k chars is safely
    # inside limits for job descriptions and resumes alike.
    all_texts = [reference[:8000], *[t[:8000] for t in texts]]
    try:
        vectors = embed_texts(all_texts)
    except Exception as exc:
        log.warning("embedding similarity failed: %s", exc)
        return None
    ref = vectors[0]
    return [round(100 * cosine(ref, vec), 1) for vec in vectors[1:]]
