import asyncio
import json
import threading
from datetime import datetime
from uuid import uuid4

from app.events.consumer import make_async_handler, make_handler
from app.events.envelope import EventEnvelope


def make_envelope():
    return EventEnvelope(uuid4(), "erp.stock.snapshot", datetime.now(),
                         "erp-stock", "2026-11-11", 1, {})


def serialize(env):
    return json.dumps({
        "event_id": str(env.event_id), "event_type": env.event_type,
        "occurred_at": env.occurred_at.isoformat(), "source": env.source,
        "aggregate_id": env.aggregate_id, "version": env.version,
        "payload": env.payload,
    }).encode()


def test_first_failure_requeues():
    handler = make_handler(lambda env: False)
    assert handler(serialize(make_envelope()), redelivered=False) == "requeue"


def test_redelivered_failure_requeues():
    """可重试失败不因重投次数丢弃：ack 掉会让已落库的报告永久缺失后续步骤。"""
    handler = make_handler(lambda env: False)
    assert handler(serialize(make_envelope()), redelivered=True) == "requeue"


def test_success_acks():
    handler = make_handler(lambda env: True)
    assert handler(serialize(make_envelope()), redelivered=False) == "ack"


def test_bad_json_acks_and_does_not_crash():
    handler = make_handler(lambda env: True)
    assert handler(b"broken", redelivered=False) == "ack"


def test_handler_crash_counts_as_failure():
    def boom(env):
        raise RuntimeError("boom")

    handler = make_handler(boom)
    assert handler(serialize(make_envelope()), redelivered=False) == "requeue"


def test_duplicate_event_is_skipped():
    calls = []
    handler = make_handler(lambda env: calls.append(env) or True,
                           is_processed=lambda event_id: True)
    assert handler(serialize(make_envelope()), redelivered=False) == "ack"
    assert calls == []


def test_permanent_error_drops_without_retry():
    from app.events.consumer import PermanentEventError

    def fatal(env):
        raise PermanentEventError("bad payload shape")

    handler = make_handler(fatal)
    assert handler(serialize(make_envelope()), redelivered=False) == "ack"


def test_async_handler_runs_sync_callback_off_loop():
    """同步回调必须落在工作线程：它内部起自己的 loop 也不能撞 Already running。"""
    seen = {}

    def sync_callback(env):
        seen["thread"] = threading.get_ident()
        try:
            asyncio.get_running_loop()
            seen["has_loop"] = True
        except RuntimeError:
            seen["has_loop"] = False
        return True

    handler = make_async_handler(sync_callback)
    decision = asyncio.run(handler(serialize(make_envelope()), False))
    assert decision == "ack"
    assert seen["thread"] != threading.get_ident()
    assert seen["has_loop"] is False


def test_async_handler_supports_coroutine_callback():
    async def callback(env):
        return True

    handler = make_async_handler(callback)
    assert asyncio.run(handler(serialize(make_envelope()), False)) == "ack"


def test_consumer_disabled_without_mq_host(monkeypatch):
    from app.config import settings
    from app.events.consumer import start_consumer

    monkeypatch.setattr(settings, "mq_host", "")
    assert asyncio.run(start_consumer(lambda env: True)) is None
