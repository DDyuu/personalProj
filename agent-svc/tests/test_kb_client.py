from app.kb.client import KbClient


class RecordingAudit:
    def __init__(self):
        self.calls = []

    def tool_call(self, run_id, user_id, seq, tool_name, args, duration_ms, ok,
                  mode="interactive"):
        self.calls.append((tool_name, ok, mode))


def test_kb_client_records_audit_on_error():
    audit = RecordingAudit()
    client = KbClient("http://127.0.0.1:1", "t", audit)

    # 端口 1 不可达，异常在 client 内部被捕获并落审计
    data = client.call("11111111-1111-1111-1111-111111111111", "search_policy",
                       {"query": "呆滞"})
    assert "error" in data
    assert audit.calls and audit.calls[0][0] == "kb.search_policy"
    assert audit.calls[0][1] is False
    assert audit.calls[0][2] == "scheduled"
