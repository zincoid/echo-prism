"""RabbitMQ async consumer routing transient retries to TTL fanout and poison jobs to DLQ."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection

from app.domain.errors import PermanentError, TransientError
from app.infra.mq.topology import (
    RK_AGENT_ANALYZE,
    RK_DATASET_INGEST,
    DeclaredTopology,
    declare_topology,
)
from app.logging import (
    clear_trace_context,
    export_trace_headers,
    get_logger,
    restore_trace_from_headers,
)

logger = get_logger(__name__)

MessageHandler = Callable[[dict[str, Any], bool], Awaitable[None]]
DeadLetterHandler = Callable[[str, dict[str, Any], str, str, int], Awaitable[None]]


class MqConsumer:
    """Consumes `q.dataset.ingest` and `q.agent.analyze` with bounded TTL retry and DLQ."""

    def __init__(
        self,
        rabbitmq_url: str,
        *,
        prefetch_count: int = 2,
        retry_delay_ms: int = 15000,
        max_attempts: int = 3,
        on_dead_letter: DeadLetterHandler,
    ) -> None:
        self._url = rabbitmq_url
        self._prefetch = prefetch_count
        self._retry_delay_ms = retry_delay_ms
        self._max_attempts = max_attempts
        self._on_dead_letter = on_dead_letter
        self._conn: AbstractRobustConnection | None = None

    async def start(
        self,
        *,
        on_ingest: MessageHandler,
        on_analyze: MessageHandler,
    ) -> None:
        self._conn = await aio_pika.connect_robust(self._url)
        channel = await self._conn.channel(publisher_confirms=True)
        await channel.set_qos(prefetch_count=self._prefetch)
        topology = await declare_topology(channel, retry_delay_ms=self._retry_delay_ms)

        await topology.ingest_queue.consume(
            lambda msg: self._handle(msg, RK_DATASET_INGEST, on_ingest, topology)
        )
        await topology.analyze_queue.consume(
            lambda msg: self._handle(msg, RK_AGENT_ANALYZE, on_analyze, topology)
        )
        logger.info("mq_consumer_started", prefetch=self._prefetch)

    async def _handle(
        self,
        incoming: AbstractIncomingMessage,
        routing_key: str,
        handler: MessageHandler,
        topology: DeclaredTopology,
    ) -> None:
        restore_trace_from_headers(incoming.headers)
        attempt = int((incoming.headers or {}).get("x-attempt") or 1)
        is_final = attempt >= self._max_attempts
        payload: dict[str, Any] = {}
        try:
            payload = json.loads(incoming.body.decode("utf-8"))
            await handler(payload, is_final)
            await incoming.ack()
        except TransientError as exc:
            if not is_final:
                await self._send_retry(topology, routing_key, payload, attempt + 1)
            else:
                await self._send_dead(topology, routing_key, payload, exc, attempt)
            await incoming.ack()
        except (PermanentError, json.JSONDecodeError, Exception) as exc:
            await self._send_dead(topology, routing_key, payload, exc, attempt)
            await incoming.ack()
        finally:
            clear_trace_context()

    async def _send_retry(
        self,
        topology: DeclaredTopology,
        routing_key: str,
        payload: dict[str, Any],
        next_attempt: int,
    ) -> None:
        logger.warning("mq_task_scheduled_retry", routing_key=routing_key, attempt=next_attempt)
        msg = Message(
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
            delivery_mode=DeliveryMode.PERSISTENT,
            headers={**export_trace_headers(), "x-attempt": next_attempt},
        )
        await topology.retry_exchange.publish(msg, routing_key=routing_key)

    async def _send_dead(
        self,
        topology: DeclaredTopology,
        routing_key: str,
        payload: dict[str, Any],
        exc: Exception,
        attempts: int,
    ) -> None:
        err_type = type(exc).__name__
        logger.error(
            "mq_task_dead_lettered",
            routing_key=routing_key,
            error_type=err_type,
            error=str(exc),
            attempts=attempts,
        )
        msg = Message(
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
            delivery_mode=DeliveryMode.PERSISTENT,
            headers={**export_trace_headers(), "x-attempt": attempts, "x-error-type": err_type},
        )
        await topology.dead_exchange.publish(msg, routing_key=routing_key)
        await self._on_dead_letter(routing_key, payload, err_type, str(exc), attempts)

    async def close(self) -> None:
        if self._conn and not self._conn.is_closed:
            await self._conn.close()
