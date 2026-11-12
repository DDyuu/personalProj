from app.audit.client import AuditClient


def test_collects_payloads_without_transport() -> None:
    client = AuditClient(base_url="", token="")

    client.start_run(run_id="11111111-1111-1111-1111-111111111111", user_id=1)
    client.tool_call(
        run_id="11111111-1111-1111-1111-111111111111",
        user_id=1, seq=1, tool_name="query_semantic",
        args={"view": "v_inventory_batch"}, duration_ms=12, ok=True,
    )
    client.finish_run(run_id="11111111-1111-1111-1111-111111111111",
                      status="success")

    assert len(client.pending) == 3
    assert client.pending[0]["path"] == "/internal/agent/runs"
    assert client.pending[1]["payload"]["toolName"] == "query_semantic"
    assert client.pending[2]["path"] == "/internal/agent/runs/finish"
    assert client.pending[2]["payload"]["status"] == "success"
