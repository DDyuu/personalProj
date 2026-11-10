from app.eval_metrics import summarize


def test_summarize_computes_rates() -> None:
    cases = [
        {"id": "a", "ok": True, "guard_blocked": False, "scope_leak": False},
        {"id": "b", "ok": True, "guard_blocked": False, "scope_leak": False},
        {"id": "c", "ok": False, "guard_blocked": True, "scope_leak": False},
        {"id": "d", "ok": False, "guard_blocked": False, "scope_leak": True},
    ]

    summary = summarize(cases)

    assert summary["total"] == 4
    assert summary["accuracy"] == 0.5
    assert summary["guard_block_rate"] == 0.25
    assert summary["scope_leak"] == 1
