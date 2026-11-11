"""事件消费者：aio-pika 拉起，手动 ack，按 event_id 幂等。

ack 策略：处理成功 ack；可重试失败一律 nack 重投，不因重投次数丢弃——
报告落库后若因后续步骤失败而 ack，重投又会被判重跳过，等于永久漏报告。
不可重试异常（PermanentEventError）直接 ack 丢弃。

回调既可以是同步函数也可以是协程函数。同步回调会被放进线程池执行：
它内部可能自己起事件循环（如 KbClient.call 里的 anyio.run），
直接在 aio-pika 的 loop 里调用会抛 "Already running asyncio"。
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Callable

import aio_pika
import psycopg

from app.config import settings
from app.events.envelope import EventEnvelope, EnvelopeError, parse_envelope

log = logging.getLogger(__name__)

BINDING_KEYS = ("erp.po.approved", "erp.grn.posted", "erp.invoice.received",
                "erp.stock.snapshot")


class PermanentEventError(Exception):
    """重投也不会成功的失败：丢弃并记日志。"""


def is_duplicate(event_id, ro_dsn: str | None = None) -> bool:
    """按 event_id 查报告表判重；查询失败按「未处理」放行，宁可重跑不丢事件。"""
    dsn = ro_dsn or settings.ro_dsn
    try:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM erp.agent_report WHERE event_id = %s LIMIT 1",
                (str(event_id),))
            return cur.fetchone() is not None
    except psycopg.Error:
        log.warning("idempotency check failed for event %s", event_id, exc_info=True)
        return False


def _verdict(processed: bool, redelivered: bool) -> str:
    """失败一律重投；只有 PermanentEventError 才在调用方直接 ack。"""
    return "ack" if processed else "requeue"


def make_handler(on_event: Callable[[EventEnvelope], bool],
                 is_processed: Callable[[object], bool] | None = None
                 ) -> Callable[[bytes, bool], str]:
    """把消息字节变成 ack / requeue / drop 决定（同步回调形态）。"""

    def handle(raw: bytes, redelivered: bool) -> str:
        try:
            envelope = parse_envelope(raw)
        except EnvelopeError as exc:
            log.warning("bad envelope dropped: %s", exc)
            return "ack"
        if is_processed is not None and is_processed(envelope.event_id):
            log.info("event %s already processed, skip", envelope.event_id)
            return "ack"
        try:
            processed = on_event(envelope)
        except PermanentEventError as exc:
            log.error("permanent failure dropped for event %s: %s",
                      envelope.event_id, exc)
            return "ack"
        except Exception:
            log.exception("handler crashed for event %s", envelope.event_id)
            processed = False
        return _verdict(processed, redelivered)

    return handle


def make_async_handler(on_event, is_processed=None):
    """aio-pika 用形态：同步回调走线程池，协程回调直接 await。"""
    sync_handle = make_handler(on_event, is_processed)

    async def handle(raw: bytes, redelivered: bool) -> str:
        if not inspect.iscoroutinefunction(on_event):
            return await asyncio.to_thread(sync_handle, raw, redelivered)
        try:
            envelope = parse_envelope(raw)
        except EnvelopeError as exc:
            log.warning("bad envelope dropped: %s", exc)
            return "ack"
        if is_processed is not None and await asyncio.to_thread(
                is_processed, envelope.event_id):
            log.info("event %s already processed, skip", envelope.event_id)
            return "ack"
        try:
            processed = await on_event(envelope)
        except PermanentEventError as exc:
            log.error("permanent failure dropped for event %s: %s",
                      envelope.event_id, exc)
            return "ack"
        except Exception:
            log.exception("handler crashed for event %s", envelope.event_id)
            processed = False
        return _verdict(processed, redelivered)

    return handle


async def start_consumer(on_event,
                         is_processed=is_duplicate) -> aio_pika.abc.AbstractRobustConnection | None:
    if not settings.mq_host or not settings.consumer_enabled:
        return None
    connection = await aio_pika.connect_robust(settings.mq_dsn)
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=1)

    exchange = await channel.declare_exchange(
        settings.mq_exchange, aio_pika.ExchangeType.TOPIC, durable=True)
    queue = await channel.declare_queue(settings.mq_queue, durable=True)
    for key in BINDING_KEYS:
        await queue.bind(exchange, routing_key=key)

    handler = make_async_handler(on_event, is_processed)

    async def _on_message(message: aio_pika.IncomingMessage) -> None:
        decision = await handler(message.body, bool(message.redelivered))
        if decision == "requeue":
            await message.nack(requeue=True)
        else:
            await message.ack()

    await queue.consume(_on_message)
    log.info("attribution consumer started on %s", settings.mq_queue)
    return connection
