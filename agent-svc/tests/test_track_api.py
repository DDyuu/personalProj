"""追踪 API 路由测试——FastAPI TestClient，monkeypatch TrackService。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app


TEST_TOKEN = "local-dev-token"


# ---------- fixtures ----------

@pytest.fixture
def client():
    return TestClient(app)


# ---------- 正常场景 ----------

def test_track_success_200(client, monkeypatch):
    """正常请求 → 200 + 报告 dict。"""
    fake_report = {
        "run_id": "test-run-001",
        "status": "traced",
        "target": {"type": "po", "ref": "PO-2024-0157"},
        "summary": "PO 已审批",
        "timeline": [],
        "blockers": [],
        "next_actions": [],
        "tool_call_history": [],
        "steps": 4,
    }

    def _fake_run(self, intent, target_ref=None, user_id=None, data_scope=None):
        return fake_report

    monkeypatch.setattr(
        "app.track.service.TrackService.run", _fake_run,
    )

    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": "PO-2024-0157 卡在哪了", "target_ref": "PO-2024-0157",
              "user_id": 42, "data_scope": "dept"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["run_id"] == "test-run-001"
    assert body["status"] == "traced"


# ---------- 403 token ----------

def test_track_forbidden_bad_token(client):
    """token 不对 → 403。"""
    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": "wrong-token"},
        json={"intent": "PO-X"},
    )
    assert resp.status_code == 403


def test_track_forbidden_no_token(client):
    """没有 token → 403。"""
    resp = client.post("/track", json={"intent": "PO-X"})
    assert resp.status_code == 403


# ---------- 400 空 intent ----------

def test_track_bad_request_empty_intent(client):
    """intent 空字符串 → 400。"""
    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": ""},
    )
    assert resp.status_code == 400
    assert "intent" in resp.json()["detail"].lower()


def test_track_bad_request_whitespace_intent(client):
    """intent 只有空格 → 400。"""
    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": "   "},
    )
    assert resp.status_code == 400


# ---------- 422 下游异常 ----------

def test_track_unprocessable_runtime_error(client, monkeypatch):
    """TrackService.run 抛 RuntimeError → 422。"""

    def _boom(self, intent, target_ref=None, user_id=None, data_scope=None):
        raise RuntimeError("子图执行超时")

    monkeypatch.setattr(
        "app.track.service.TrackService.run", _boom,
    )

    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": "PO-1"},
    )
    assert resp.status_code == 422
    assert "超时" in resp.json()["detail"]


def test_track_unprocessable_other_error(client, monkeypatch):
    """TrackService.run 抛普通 Exception → 422（兜底）。"""

    def _boom(self, intent, target_ref=None, user_id=None, data_scope=None):
        raise ValueError("某个参数有问题")

    monkeypatch.setattr(
        "app.track.service.TrackService.run", _boom,
    )

    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": "PO-1"},
    )
    assert resp.status_code == 422


# ---------- 可选 target_ref / user_id ----------

def test_track_optional_fields_not_required(client, monkeypatch):
    """target_ref、user_id、data_scope 都是可选的。"""
    fake_report = {"run_id": "r1", "status": "traced", "target": {"type": "po", "ref": None},
                  "summary": "", "timeline": [], "blockers": [], "next_actions": [],
                  "tool_call_history": [], "steps": 0}

    def _fake_run(self, intent, target_ref=None, user_id=None, data_scope=None):
        return fake_report

    monkeypatch.setattr("app.track.service.TrackService.run", _fake_run)

    # 只传 intent
    resp = client.post(
        "/track",
        headers={"X-ERP-Internal-Token": TEST_TOKEN},
        json={"intent": "PO-1"},
    )
    assert resp.status_code == 200
