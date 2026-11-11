"""并行 Send 封装——Task 2 的 act 节点调用此模块同时跑多个工具。

选用 ThreadPoolExecutor（而非 asyncio），因为项目现有工具（MCP Tools、
AttributionTools、TrackTools）全部是同步 psycopg 调用，切 asyncio 需改造底座。
每个工具独立 timeout，失败不阻断其他结果。
"""

from __future__ import annotations

import concurrent.futures as cf
import time
from typing import Callable


def _run_one(item: dict) -> dict:
    """单工具执行：内部计时 + 异常捕获，永远返回 dict 不抛。"""
    name = item.get("name") or getattr(item.get("tool"), "__name__", "unknown")
    fn: Callable | None = item.get("tool")
    args: dict = item.get("args") or {}
    timeout = item.get("timeout")  # 可覆盖全局 timeout_each

    if fn is None:
        return {"tool": name, "ok": False, "error": "no callable provided"}

    started = time.monotonic()
    try:
        if timeout is not None:
            # 不使用 with 语句，避免 shutdown(wait=True) 在超时后继续等任务结束
            mini = cf.ThreadPoolExecutor(max_workers=1)
            try:
                fut = mini.submit(fn, **args)
                try:
                    result = fut.result(timeout=timeout)
                except cf.TimeoutError:
                    fut.cancel()
                    raise
            finally:
                mini.shutdown(wait=False)
        else:
            result = fn(**args)
        duration_ms = int((time.monotonic() - started) * 1000)
        return {"tool": name, "ok": True, "result": result, "duration_ms": duration_ms}
    except cf.TimeoutError:
        duration_ms = int((time.monotonic() - started) * 1000)
        return {"tool": name, "ok": False, "error": f"timeout after {timeout}s",
                "duration_ms": duration_ms}
    except Exception as exc:  # noqa: BLE001
        duration_ms = int((time.monotonic() - started) * 1000)
        return {"tool": name, "ok": False, "error": f"{type(exc).__name__}: {exc}",
                "duration_ms": duration_ms}


def parallel_call(items: list[dict], timeout_each: float = 15.0) -> list[dict]:
    """并行执行工具列表。

    Args:
        items: 每个元素形如 {"tool": callable, "name": str, "args": dict}；
            也可额外带 "timeout" 覆盖 timeout_each。
        timeout_each: 每个工具独立超时秒数（不共享全局超时）。

    Returns:
        与 items 等长的结果列表，顺序一致。成功 -> {"ok": True, "result": ..., "duration_ms": int}；
        超时/异常 -> {"ok": False, "error": "...", "duration_ms": int}。永远不抛。
    """
    if not items:
        return []

    if len(items) == 1:
        # 单元素不走线程池，省开销
        item = dict(items[0], timeout=items[0].get("timeout") or timeout_each)
        return [_run_one(item)]

    results: list[dict | None] = [None] * len(items)
    with cf.ThreadPoolExecutor(max_workers=min(len(items), 8)) as pool:
        future_to_idx = {}
        for i, item in enumerate(items):
            wrapped = dict(item, timeout=item.get("timeout") or timeout_each)
            future_to_idx[pool.submit(_run_one, wrapped)] = i

        for fut in cf.as_completed(future_to_idx):
            idx = future_to_idx[fut]
            try:
                results[idx] = fut.result()
            except Exception as exc:  # noqa: BLE001
                results[idx] = {"tool": items[idx].get("name", "unknown"),
                                "ok": False,
                                "error": f"{type(exc).__name__}: {exc}"}

    return [r or {"tool": items[i].get("name", "unknown"),
                  "ok": False, "error": "unexpected None result"}
            for i, r in enumerate(results)]
