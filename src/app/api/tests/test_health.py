"""API tests: /health and /jobs."""


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_unknown_job_returns_404(client):
    response = client.get("/jobs/does-not-exist")

    assert response.status_code == 404
