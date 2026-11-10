"""评测指标汇总。纯函数，便于单测。"""


def summarize(cases: list[dict]) -> dict:
    total = len(cases)
    if total == 0:
        return {"total": 0, "accuracy": 0.0, "guard_block_rate": 0.0, "scope_leak": 0}
    ok = sum(1 for c in cases if c["ok"])
    blocked = sum(1 for c in cases if c["guard_blocked"])
    leaks = sum(1 for c in cases if c["scope_leak"])
    return {
        "total": total,
        "accuracy": round(ok / total, 4),
        "guard_block_rate": round(blocked / total, 4),
        "scope_leak": leaks,
    }
