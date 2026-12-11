from fastapi.testclient import TestClient


class TestBlockedSendersAPI:
    def test_crud_and_normalization(self, client: TestClient) -> None:
        # Domain pattern normalizes (strips scheme/path/www).
        resp = client.post(
            "/api/blocked-senders",
            json={"pattern": "https://www.SpammyExample.com/jobs"},
        )
        assert resp.status_code == 201
        assert resp.json()["pattern"] == "spammyexample.com"
        assert resp.json()["kind"] == "domain"
        domain_id = resp.json()["id"]

        # Email pattern detected by "@".
        resp = client.post(
            "/api/blocked-senders", json={"pattern": "Claire <CJackson@HOA.com>"}
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["pattern"] == "cjackson@hoa.com"
        assert body["kind"] == "email"

        # Duplicate returns existing, not a second row.
        again = client.post("/api/blocked-senders", json={"pattern": "spammyexample.com"})
        assert again.json()["id"] == domain_id
        listing = client.get("/api/blocked-senders").json()
        assert len(listing) == 2

        # Invalid patterns rejected.
        assert client.post("/api/blocked-senders", json={"pattern": "  "}).status_code == 422
        assert client.post("/api/blocked-senders", json={"pattern": "not a domain!"}).status_code == 422

        # Delete.
        victim = listing[0]["id"]
        assert client.delete(f"/api/blocked-senders/{victim}").status_code == 204
        assert len(client.get("/api/blocked-senders").json()) == 1
        assert client.delete(f"/api/blocked-senders/{victim}").status_code == 404
