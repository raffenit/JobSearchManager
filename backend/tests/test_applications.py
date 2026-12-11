from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_and_list_application(client: TestClient) -> None:
    created = client.post(
        "/api/applications",
        json={"company": "Acme", "role": "Engineer", "source": "linkedin"},
    )
    assert created.status_code == 201
    application = created.json()
    assert application["stage"] == "saved"
    assert application["company"] == "Acme"

    listed = client.get("/api/applications")
    assert listed.status_code == 200
    assert [a["id"] for a in listed.json()] == [application["id"]]


def test_update_stage_and_filter(client: TestClient) -> None:
    application_id = client.post(
        "/api/applications", json={"company": "Beta", "role": "Designer"}
    ).json()["id"]

    updated = client.patch(
        f"/api/applications/{application_id}", json={"stage": "interview"}
    )
    assert updated.status_code == 200
    assert updated.json()["stage"] == "interview"

    interviews = client.get("/api/applications", params={"stage": "interview"})
    assert [a["id"] for a in interviews.json()] == [application_id]
    saved = client.get("/api/applications", params={"stage": "saved"})
    assert saved.json() == []


def test_search_and_404(client: TestClient) -> None:
    client.post("/api/applications", json={"company": "Gamma Corp", "role": "PM"})

    results = client.get("/api/applications", params={"q": "gamma"})
    assert len(results.json()) == 1

    assert client.get("/api/applications/9999").status_code == 404
    assert client.delete("/api/applications/9999").status_code == 404


def test_application_kind_staffing(client) -> None:
    """Staffing engagements are applications with kind='staffing' — same
    linking spine, filterable separately from job applications."""
    resp = client.post(
        "/api/applications",
        json={"company": "Actalent", "role": "Data Scientist", "kind": "staffing"},
    )
    assert resp.status_code == 201
    app_id = resp.json()["id"]
    assert resp.json()["kind"] == "staffing"

    staffing = client.get("/api/applications?kind=staffing").json()
    assert [a["id"] for a in staffing] == [app_id]
    jobs = client.get("/api/applications?kind=job").json()
    assert all(a["id"] != app_id for a in jobs)

    # Default kind is job.
    default = client.post(
        "/api/applications", json={"company": "Acme", "role": "Engineer"}
    )
    assert default.json()["kind"] == "job"
