"""LLM access for Job Search Manager.

Any OpenAI-compatible chat-completions endpoint works (local llama.cpp /
LM Studio / Strata, or remote Gemini's OpenAI-compat endpoint, OpenRouter,
etc.). Providers are an ordered failover chain configured entirely by env:

    # Ordered chain — first healthy provider wins; local or remote, any mix.
    LLM_PROVIDERS='[
      {"name": "local",  "base_url": "http://host:8080/v1",
       "api_key": "sk-...", "model": "qwen4-35b"},
      {"name": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
       "api_key": "...", "model": "gemini-2.5-flash"}
    ]'

    # Single-provider shorthand:
    LLM_BASE_URL=http://host:8080/v1
    LLM_API_KEY=sk-...
    LLM_MODEL=qwen4-35b

chat() tries providers in order. It falls through on connect errors,
timeouts, and 5xx responses; a 4xx raises immediately because a malformed
request will fail identically everywhere. With no providers configured,
chat() raises LLMNotConfigured — callers should check llm_available()
first and degrade gracefully (features stay usable without an LLM).
"""

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

log = logging.getLogger(__name__)


class LLMNotConfigured(RuntimeError):
    """No usable LLM provider is configured."""


class LLMError(RuntimeError):
    """All providers failed, or a provider returned a client error."""


@dataclass(frozen=True)
class LLMProvider:
    name: str
    base_url: str
    api_key: str
    model: str
    embedding_model: str = ""
    # Opt-in: use the provider's native batch embeddings endpoint
    # (Gemini batchEmbedContents) for higher throughput on paid tiers.
    embedding_batch: bool = False

    @property
    def chat_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/chat/completions"


def _parse_provider_entries(entries: Any) -> list[LLMProvider]:
    providers: list[LLMProvider] = []
    if not isinstance(entries, list):
        return providers
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        base_url = str(entry.get("base_url") or "").strip()
        model = str(entry.get("model") or "").strip()
        if not base_url or not model:
            continue
        providers.append(
            LLMProvider(
                name=str(entry.get("name") or f"provider-{i}"),
                base_url=base_url,
                api_key=str(entry.get("api_key") or ""),
                model=model,
                embedding_model=str(entry.get("embedding_model") or ""),
                embedding_batch=bool(entry.get("embedding_batch") or False),
            )
        )
    return providers


def _providers_from_env() -> list[LLMProvider]:
    raw = os.environ.get("LLM_PROVIDERS", "").strip()
    if raw:
        try:
            entries = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMNotConfigured(f"LLM_PROVIDERS is not valid JSON: {exc}") from exc
        providers = _parse_provider_entries(entries)
        if providers:
            return providers
    # Single-provider shorthand.
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if base_url and model:
        return [
            LLMProvider(
                name=os.environ.get("LLM_PROVIDER_NAME", "default"),
                base_url=base_url,
                api_key=os.environ.get("LLM_API_KEY", ""),
                model=model,
            )
        ]
    return []


def _providers_from_db() -> list[LLMProvider]:
    """UI-managed provider chain stored on UserProfile. DB wins over env."""
    try:
        from sqlmodel import Session, select

        from app.db import engine
        from app.models import UserProfile

        with Session(engine) as session:
            profile = session.exec(select(UserProfile)).first()
        if profile is None or not profile.llm_providers:
            return []
        return _parse_provider_entries(profile.llm_providers)
    except Exception:
        # DB unavailable or table missing (e.g. early startup) — env fallback.
        return []


def llm_providers() -> list[LLMProvider]:
    """Configured providers in failover order: UI settings, then env."""
    return _providers_from_db() or _providers_from_env()


def llm_available() -> bool:
    return bool(llm_providers())


def _chat_once(
    provider: LLMProvider, messages: list[dict[str, str]], **kwargs: Any
) -> str:
    timeout = float(kwargs.pop("timeout", 180.0))
    headers = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    payload: dict[str, Any] = {
        "model": provider.model,
        "messages": messages,
        **kwargs,
    }
    response = httpx.post(
        provider.chat_url,
        headers=headers,
        json=payload,
        timeout=timeout,
    )
    if response.status_code == 429:
        # Rate limit — brief backoff then one retry before failing over.
        time.sleep(20)
        response = httpx.post(
            provider.chat_url,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    if response.status_code == 429:
        raise _ProviderUnavailable(f"{provider.name}: HTTP 429")
    if response.status_code >= 500:
        raise _ProviderUnavailable(f"{provider.name}: HTTP {response.status_code}")
    response.raise_for_status()
    data = response.json()
    message = (data.get("choices") or [{}])[0].get("message") or {}
    content = message.get("content")
    # Some providers return content as a list of parts.
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return content if isinstance(content, str) else ""


class _ProviderUnavailable(RuntimeError):
    """Internal: try the next provider in the chain."""


def chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    timeout: float = 180.0,
) -> str:
    """Chat completion against the first healthy configured provider.

    `messages` is the standard OpenAI chat format:
    [{"role": "system"|"user"|"assistant", "content": "..."}, ...]
    """
    providers = llm_providers()
    if not providers:
        raise LLMNotConfigured("no LLM providers configured (set LLM_PROVIDERS or LLM_BASE_URL)")
    kwargs: dict[str, Any] = {"temperature": temperature}
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    last_error: Exception | None = None
    for provider in providers:
        try:
            text = _chat_once(provider, messages, timeout=timeout, **kwargs)
        except _ProviderUnavailable as exc:
            log.warning("LLM provider %s unavailable: %s", provider.name, exc)
            last_error = exc
            continue
        except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as exc:
            log.warning("LLM provider %s unreachable: %s", provider.name, exc)
            last_error = exc
            continue
        except httpx.HTTPStatusError as exc:
            # 4xx — same request fails everywhere; don't waste fallbacks.
            raise LLMError(
                f"LLM provider {provider.name} rejected request: HTTP {exc.response.status_code}"
            ) from exc
        if not isinstance(text, str) or not text.strip():
            last_error = LLMError(f"LLM provider {provider.name} returned empty content")
            continue
        return text
    raise LLMError(f"all LLM providers failed: {last_error}")
