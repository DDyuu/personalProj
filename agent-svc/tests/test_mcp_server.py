from fastapi.testclient import TestClient

from app.main import app
from app.mcp.principal import Principal

DEMO_KEY = "erp_demo_buyer_key_0001"


def test_mcp_rejects_without_api_key() -> None:
    client = TestClient(app)

    response = client.post("/mcp", json={})

    assert response.status_code == 401


def test_mcp_accepts_bearer_api_key(monkeypatch) -> None:
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2], data_scope="dept")
    monkeypatch.setattr("app.mcp.auth.resolve_principal", lambda api_key: principal)

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "0"},
        },
    }
    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json=payload,
            headers={
                "Authorization": f"Bearer {DEMO_KEY}",
                "Accept": "application/json, text/event-stream",
            },
        )
        assert response.status_code == 200
        assert "erp-mcp" in response.text

        listed = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers={
                "Authorization": f"Bearer {DEMO_KEY}",
                "Accept": "application/json, text/event-stream",
            },
        )

    assert listed.status_code == 200
    assert "query_semantic" in listed.text
    assert "create_receipt_draft" in listed.text
