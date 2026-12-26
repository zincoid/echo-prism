"""RabbitMQ Publisher with Publisher Confirms and automatic trace-id propagation."""

import json
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractRobustChannel, AbstractRobustConnection

from app.infra.mq.topology import DeclaredTopology, declare_topology
from app.logging import export_trace_headers


class MqPublisher:
    """Publishes durable JSON messages with Publisher Confirm and trace context headers."""

    def __init__(self, rabbitmq_url: str, *, retry_delay_ms: int = 15000) -> None:
        self._url = rabbitmq_url
        self._retry_delay_ms = retry_delay_ms
        self._conn: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None
        self._topology: DeclaredTopology | None = None

    async def connect(self) -> None:
        if self._conn is not None and not self._conn.is_closed:
            return
        self._conn = await aio_pika.connect_robust(self._url)
        self._channel = await self._conn.channel(publisher_confirms=True)
        self._topology = await declare_topology(self._channel, retry_delay_ms=self._retry_delay_ms)

    async def publish(
        self,
        routing_key: str,
        payload: dict[str, Any],
        *,
        attempt: int = 1,
    ) -> None:
        await self.connect()
        assert self._topology is not None
        headers: dict[str, Any] = {**export_trace_headers(), "x-attempt": attempt}
        msg = Message(
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
            delivery_mode=DeliveryMode.PERSISTENT,
            headers=headers,
        )
        await self._topology.main_exchange.publish(msg, routing_key=routing_key)

    async def ping(self) -> bool:
        try:
            await self.connect()
            return self._conn is not None and not self._conn.is_closed
        except Exception:
            return False

    async def close(self) -> None:
        if self._channel and not self._channel.is_closed:
            await self._channel.close()
        if self._conn and not self._conn.is_closed:
            await self._conn.close()
