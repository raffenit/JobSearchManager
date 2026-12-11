"""LLM provider settings API + DB-override tests."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import UserProfile
from app.services.ai import client as ai


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("LLM_PROVIDERS", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)


def _seed_profile(session: Session) -> None:
    session.add(UserProfile(email="a@b.c"))
    session.commit()


class TestLlmSettingsApi:
    def test_env_source_when_unset(self, client: TestClient, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            '[{"name":"gemini","base_url":"https://x/v1","api_key":"sk-abcdefghijklmnop","model":"m"}]',
        )
        resp = client.get("/api/profile/llm")
        assert resp.status_code == 200
        data = resp.json()
        assert data["source"] == "env"
        assert data["providers"][0]["key_set"] is True
        assert "sk-abc" in data["providers"][0]["api_key"]
        assert "mnop" in data["providers"][0]["api_key"]
        assert "abcdefghijklmnop" not in data["providers"][0]["api_key"]

    def test_put_then_get_custom(self, client: TestClient, session: Session) -> None:
        _seed_profile(session)
        resp = client.put(
            "/api/profile/llm",
            json={
                "providers": [
                    {
                        "name": "local",
                        "base_url": "http://host:8080/v1",
                        "api_key": "sk-local-1234567890",
                        "model": "qwen",
                    },
                    {
                        "name": "gemini",
                        "base_url": "https://g/v1",
                        "api_key": "",
                        "model": "gemini-x",
                    },
                ]
            },
        )
        assert resp.status_code == 200
        assert resp.json()["source"] == "custom"

        got = client.get("/api/profile/llm").json()
        assert got["providers"][0]["key_set"] is True
        # Empty key stays unset rather than inventing one.
        assert got["providers"][1]["key_set"] is False

    def test_masked_key_roundtrip_preserves_secret(
        self, client: TestClient, session: Session
    ) -> None:
        _seed_profile(session)
        client.put(
            "/api/profile/llm",
            json={
                "providers": [
                    {
                        "name": "gemini",
                        "base_url": "https://g/v1",
                        "api_key": "AIza-real-key-1234567890",
                        "model": "m",
                    }
                ]
            },
        )
        masked = client.get("/api/profile/llm").json()["providers"][0]["api_key"]
        # Echo the masked value back — stored key must survive.
        client.put(
            "/api/profile/llm",
            json={
                "providers": [
                    {
                        "name": "gemini",
                        "base_url": "https://g/v1",
                        "api_key": masked,
                        "model": "m2",
                    }
                ]
            },
        )
        profile = session.exec(select(UserProfile)).first()
        session.expire_all()
        profile = session.exec(select(UserProfile)).first()
        assert profile.llm_providers[0]["api_key"] == "AIza-real-key-1234567890"
        assert profile.llm_providers[0]["model"] == "m2"

    def test_empty_list_clears_override(self, client: TestClient, session: Session, monkeypatch) -> None:
        _seed_profile(session)
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            '[{"name":"env-p","base_url":"http://e/v1","model":"m"}]',
        )
        client.put(
            "/api/profile/llm",
            json={"providers": [{"name": "x", "base_url": "http://x/v1", "model": "m"}]},
        )
        assert client.get("/api/profile/llm").json()["source"] == "custom"
        client.put("/api/profile/llm", json={"providers": []})
        assert client.get("/api/profile/llm").json()["source"] == "env"

    def test_invalid_provider_rejected(self, client: TestClient, session: Session) -> None:
        _seed_profile(session)
        resp = client.put(
            "/api/profile/llm",
            json={"providers": [{"name": "", "base_url": "", "model": ""}]},
        )
        assert resp.status_code == 422


class TestDbProviderOverride:
    def test_db_wins_over_env(self, session: Session, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            '[{"name":"env","base_url":"http://e/v1","model":"env-model"}]',
        )
        session.add(
            UserProfile(
                email="a@b.c",
                llm_providers=[
                    {"name": "db", "base_url": "http://d/v1", "api_key": "k", "model": "db-model"}
                ],
            )
        )
        session.commit()
        providers = ai.llm_providers()
        assert [p.name for p in providers] == ["db"]

    def test_env_used_when_db_empty(self, session: Session, monkeypatch) -> None:
        monkeypatch.setenv(
            "LLM_PROVIDERS",
            '[{"name":"env","base_url":"http://e/v1","model":"env-model"}]',
        )
        session.add(UserProfile(email="a@b.c", llm_providers=None))
        session.commit()
        assert [p.name for p in ai.llm_providers()] == ["env"]
