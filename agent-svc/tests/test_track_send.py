"""parallel_call 正常/超时/异常/空列表/单元素。"""

import time

import pytest

from app.track.send_utils import parallel_call


def _ok(v=1):
    return lambda **kw: {"value": v, "args": kw}


def _boom(msg="boom"):
    def _inner(**kw):
        raise RuntimeError(msg)
    return _inner


def _sleepy(seconds):
    def _inner(**kw):
        time.sleep(seconds)
        return {"slept": seconds}
    return _inner


def test_empty_list_returns_empty():
    assert parallel_call([]) == []


def test_single_runs_synchronously():
    items = [{"tool": _ok(42), "name": "t1", "args": {}}]
    results = parallel_call(items)
    assert len(results) == 1
    assert results[0]["ok"] is True
    assert results[0]["result"]["value"] == 42
    assert results[0]["duration_ms"] >= 0


def test_two_tools_both_ok():
    items = [
        {"tool": _ok(1), "name": "a", "args": {}},
        {"tool": _ok(2), "name": "b", "args": {}},
    ]
    results = parallel_call(items, timeout_each=5.0)
    assert [r["ok"] for r in results] == [True, True]
    assert [r["result"]["value"] for r in results] == [1, 2]


def test_one_failure_does_not_block_others():
    items = [
        {"tool": _ok(1), "name": "ok1", "args": {}},
        {"tool": _boom("nope"), "name": "bad", "args": {}},
        {"tool": _ok(3), "name": "ok3", "args": {}},
    ]
    results = parallel_call(items, timeout_each=5.0)
    assert [r["ok"] for r in results] == [True, False, True]
    assert "RuntimeError" in results[1]["error"]
    assert "nope" in results[1]["error"]


def test_timeout_each_kills_slow_tool():
    items = [
        {"tool": _sleepy(3.0), "name": "slow", "args": {}},
        {"tool": _ok(1), "name": "fast", "args": {}},
    ]
    t0 = time.monotonic()
    results = parallel_call(items, timeout_each=0.3)
    elapsed = time.monotonic() - t0
    # 不应等满 3s——timeout 后就返回
    assert elapsed < 2.0
    assert results[0]["ok"] is False
    assert "timeout" in results[0]["error"].lower()
    assert results[1]["ok"] is True


def test_item_level_timeout_overrides_global():
    items = [
        {"tool": _sleepy(2.0), "name": "medium", "args": {}, "timeout": 0.2},
    ]
    t0 = time.monotonic()
    results = parallel_call(items, timeout_each=15.0)  # 全局给很大
    elapsed = time.monotonic() - t0
    assert elapsed < 1.5
    assert results[0]["ok"] is False
    assert "timeout" in results[0]["error"].lower()


def test_duration_ms_is_recorded():
    items = [{"tool": _sleepy(0.05), "name": "s", "args": {}}]
    results = parallel_call(items, timeout_each=5.0)
    assert results[0]["ok"] is True
    assert results[0]["duration_ms"] >= 40


def test_no_callable_returns_error():
    items = [{"name": "oops", "args": {}}]
    results = parallel_call(items)
    assert results[0]["ok"] is False
    assert "no callable" in results[0]["error"].lower()


def test_results_preserve_input_order():
    # 故意让后一个更慢，证明返回顺序跟输入一致
    def fast(**kw):
        return {"label": "fast"}

    def slow(**kw):
        time.sleep(0.2)
        return {"label": "slow"}

    items = [
        {"tool": slow, "name": "s", "args": {}},
        {"tool": fast, "name": "f", "args": {}},
    ]
    results = parallel_call(items, timeout_each=5.0)
    assert results[0]["result"]["label"] == "slow"
    assert results[1]["result"]["label"] == "fast"


def test_many_tools_run_in_parallel():
    # 5 个各睡 0.1s，全局 0.25s 应该能跑完
    items = [{"tool": _sleepy(0.1), "name": f"t{i}", "args": {}} for i in range(5)]
    t0 = time.monotonic()
    results = parallel_call(items, timeout_each=1.0)
    elapsed = time.monotonic() - t0
    all_ok = all(r["ok"] for r in results)
    # 串行需 ~0.5s，并行应 < 0.3s
    assert all_ok
    assert elapsed < 0.3, f"并行度不足，耗时 {elapsed:.2f}s"
