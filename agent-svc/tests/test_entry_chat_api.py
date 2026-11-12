from fastapi.testclient import TestClient

from app.api import entry as entry_api
from app.config import settings
from app.entry.chat import ChatSessionError
from app.entry.schema import ExtractionError
from app.main import app

TOKEN = settings.erp_internal_token


class StubChat:
    def __init__(self, result=None, error=None):
        self.result = result or {}
        self.error = error
        self.calls = []

    def start(self, command):
        self.calls.append(("start", command))
        if self.error:
            raise self.error
        return self.result

    def answer(self, session, answers, command):
        self.calls.append(("answer", session, answers, command))
        if self.error:
            raise self.error
        return self.result


def _headers():
    return {"X-ERP-Internal-Token": TOKEN}


def _start_payload(**overrides):
    payload = {
        "action": "start",
        "user_id": 9,
        "data_scope": "dept",
        "dept_ids": [1, 2],
        "file_name": "delivery.txt",
        "content_type": "text/plain",
        "content_b64": "5L2g5aW9",
    }
    payload.update(overrides)
    return payload


def test_rejects_without_internal_token():
    response = TestClient(app).post("/entry/chat", json=_start_payload())
    assert response.status_code == 403


def test_start_requires_file_content():
    response = TestClient(app).post(
        "/entry/chat", json=_start_payload(content_b64=""), headers=_headers())
    assert response.status_code == 400


def test_answer_requires_session():
    response = TestClient(app).post(
        "/entry/chat",
        json={"action": "answer", "user_id": 9, "answers": {}},
        headers=_headers())
    assert response.status_code == 400


def test_start_returns_stub_result(monkeypatch):
    stub = StubChat({"stage": "collect", "questions": []})
    monkeypatch.setattr(entry_api, "build_chat_service", lambda: stub)

    response = TestClient(app).post(
        "/entry/chat", json=_start_payload(), headers=_headers())

    assert response.status_code == 200
    assert response.json()["stage"] == "collect"
    assert stub.calls[0][0] == "start"


def test_answer_forwards_session_and_answers(monkeypatch):
    stub = StubChat({"stage": "created", "actionId": 88})
    monkeypatch.setattr(entry_api, "build_chat_service", lambda: stub)
    session = {"sessionId": "s1", "idempotencyKey": "k1"}

    response = TestClient(app).post(
        "/entry/chat",
        json={"action": "answer", "user_id": 9, "session": session,
              "answers": {"header.po_no": "PO-1"}},
        headers=_headers())

    assert response.status_code == 200
    assert stub.calls[0][1] == session
    assert stub.calls[0][2] == {"header.po_no": "PO-1"}


def test_session_error_maps_to_400(monkeypatch):
    stub = StubChat(error=ChatSessionError("未知问题"))
    monkeypatch.setattr(entry_api, "build_chat_service", lambda: stub)

    response = TestClient(app).post(
        "/entry/chat",
        json={"action": "answer", "user_id": 9,
              "session": {"sessionId": "s1"}, "answers": {}},
        headers=_headers())

    assert response.status_code == 400


def test_extraction_error_maps_to_422(monkeypatch):
    stub = StubChat(error=ExtractionError("文档正文为空"))
    monkeypatch.setattr(entry_api, "build_chat_service", lambda: stub)

    response = TestClient(app).post(
        "/entry/chat", json=_start_payload(), headers=_headers())

    assert response.status_code == 422
