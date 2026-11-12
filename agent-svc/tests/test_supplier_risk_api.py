from fastapi.testclient import TestClient

from app.api import supplier_risk as api
from app.config import settings
from app.main import app

TOKEN = settings.erp_internal_token


class StubService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def list_suppliers(self, days, limit):
        self.calls.append(("suppliers", days, limit))
        return [{"supplierCode": "S-001", "riskLevel": "warn"}]

    def review(self, code, days, user_id=0, force=False):
        self.calls.append(("review", code, days, user_id, force))
        if self.error:
            raise self.error
        return {"report": {"finding": "ok"}, "reused": False}

    def review_high_risk(self, days, limit, min_level, user_id=0, force=False):
        self.calls.append(("batch", days, limit, min_level, user_id, force))
        return {"count": 1, "reviewed": 1, "failed": 0, "results": []}

    def list_reports(self, role, limit):
        self.calls.append(("reports", role, limit))
        return []


def _stub(monkeypatch, service):
    monkeypatch.setattr(api, "build_service", lambda: service)


def _headers():
    return {"X-ERP-Internal-Token": TOKEN}


def test_rejects_without_internal_token():
    response = TestClient(app).get("/supplier/risk/suppliers?role=admin")
    assert response.status_code == 403


def test_rejects_non_review_role(monkeypatch):
    _stub(monkeypatch, StubService())
    response = TestClient(app).get(
        "/supplier/risk/suppliers?role=buyer", headers=_headers())
    assert response.status_code == 403


def test_lists_suppliers(monkeypatch):
    stub = StubService()
    _stub(monkeypatch, stub)

    response = TestClient(app).get(
        "/supplier/risk/suppliers?days=180&limit=10&role=admin",
        headers=_headers())

    assert response.status_code == 200
    assert response.json()["suppliers"][0]["supplierCode"] == "S-001"
    assert stub.calls[0] == ("suppliers", 180, 10)


def test_review_forwards_request(monkeypatch):
    stub = StubService()
    _stub(monkeypatch, stub)

    response = TestClient(app).post(
        "/supplier/risk/review",
        json={"supplier_code": "S-001", "period_days": 90,
              "user_id": 1, "roles": ["admin"]},
        headers=_headers())

    assert response.status_code == 200
    assert stub.calls[0] == ("review", "S-001", 90, 1, False)


def test_review_forwards_force(monkeypatch):
    stub = StubService()
    _stub(monkeypatch, stub)

    response = TestClient(app).post(
        "/supplier/risk/review",
        json={"supplier_code": "S-001", "user_id": 1, "roles": ["admin"],
              "force": True},
        headers=_headers())

    assert response.status_code == 200
    assert stub.calls[0] == ("review", "S-001", 180, 1, True)


def test_batch_review_forwards_request(monkeypatch):
    stub = StubService()
    _stub(monkeypatch, stub)

    response = TestClient(app).post(
        "/supplier/risk/review-high-risk",
        json={"period_days": 90, "limit": 3, "min_level": "warn",
              "user_id": 1, "roles": ["admin"], "force": True},
        headers=_headers())

    assert response.status_code == 200
    assert stub.calls[0] == ("batch", 90, 3, "warn", 1, True)


def test_batch_review_rejects_unknown_level(monkeypatch):
    _stub(monkeypatch, StubService())

    response = TestClient(app).post(
        "/supplier/risk/review-high-risk",
        json={"min_level": "info", "roles": ["admin"]},
        headers=_headers())

    assert response.status_code == 400


def test_review_maps_value_error_to_400(monkeypatch):
    _stub(monkeypatch, StubService(ValueError("没有采购记录")))

    response = TestClient(app).post(
        "/supplier/risk/review",
        json={"supplier_code": "S-001", "user_id": 1, "roles": ["admin"]},
        headers=_headers())

    assert response.status_code == 400


def test_lists_reports(monkeypatch):
    stub = StubService()
    _stub(monkeypatch, stub)

    response = TestClient(app).get(
        "/supplier/risk/reports?role=admin&limit=5", headers=_headers())

    assert response.status_code == 200
    assert stub.calls[0] == ("reports", "admin", 5)
