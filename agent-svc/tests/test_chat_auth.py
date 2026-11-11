from fastapi.testclient import TestClient

from app.main import app


def test_chat_rejects_without_internal_token() -> None:
    client = TestClient(app)

    response = client.post("/chat", json={"question": "库存有多少", "user_id": 1})

    assert response.status_code == 403


def test_chat_rejects_wrong_internal_token() -> None:
    client = TestClient(app)

    response = client.post("/chat", json={"question": "库存有多少", "user_id": 1},
                           headers={"X-ERP-Internal-Token": "wrong"})

    assert response.status_code == 403


def test_chat_rejects_missing_user_id() -> None:
    from app.config import settings

    client = TestClient(app)

    response = client.post("/chat", json={"question": "库存有多少"},
                           headers={"X-ERP-Internal-Token": settings.erp_internal_token})

    assert response.status_code == 400
