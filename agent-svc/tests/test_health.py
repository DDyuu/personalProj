from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_ok() -> None:
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_reports_llm_not_configured_by_default() -> None:
    client = TestClient(app)
    body = client.get("/health").json()

    assert body["llm_configured"] is False
