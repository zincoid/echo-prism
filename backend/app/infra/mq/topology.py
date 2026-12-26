"""Declarative RabbitMQ Direct + Fanout TTL/DLX + Dead-Letter topology."""

from aio_pika import ExchangeType
from aio_pika.abc import AbstractChannel, AbstractExchange, AbstractQueue

MAIN_EXCHANGE = "echoprism.direct"
RETRY_EXCHANGE = "echoprism.retry"
DEAD_EXCHANGE = "echoprism.dead"

RK_DATASET_INGEST = "dataset.ingest"
RK_AGENT_ANALYZE = "agent.analyze"

QUEUE_DATASET_INGEST = "q.dataset.ingest"
QUEUE_AGENT_ANALYZE = "q.agent.analyze"
QUEUE_RETRY_DELAY = "q.retry.delay"
QUEUE_DEAD_LETTER = "q.dead.letter"


class DeclaredTopology:
    """Holds references to declared exchanges and primary worker queues."""

    def __init__(
        self,
        *,
        main_exchange: AbstractExchange,
        retry_exchange: AbstractExchange,
        dead_exchange: AbstractExchange,
        ingest_queue: AbstractQueue,
        analyze_queue: AbstractQueue,
    ) -> None:
        self.main_exchange = main_exchange
        self.retry_exchange = retry_exchange
        self.dead_exchange = dead_exchange
        self.ingest_queue = ingest_queue
        self.analyze_queue = analyze_queue


async def declare_topology(
    channel: AbstractChannel, *, retry_delay_ms: int = 15000
) -> DeclaredTopology:
    """Idempotently declare main direct exchange, TTL retry fanout, and DLQ fanout."""
    main_ex = await channel.declare_exchange(MAIN_EXCHANGE, ExchangeType.DIRECT, durable=True)
    retry_ex = await channel.declare_exchange(RETRY_EXCHANGE, ExchangeType.FANOUT, durable=True)
    dead_ex = await channel.declare_exchange(DEAD_EXCHANGE, ExchangeType.FANOUT, durable=True)

    ingest_q = await channel.declare_queue(QUEUE_DATASET_INGEST, durable=True)
    await ingest_q.bind(main_ex, routing_key=RK_DATASET_INGEST)

    analyze_q = await channel.declare_queue(QUEUE_AGENT_ANALYZE, durable=True)
    await analyze_q.bind(main_ex, routing_key=RK_AGENT_ANALYZE)

    retry_q = await channel.declare_queue(
        QUEUE_RETRY_DELAY,
        durable=True,
        arguments={
            "x-message-ttl": retry_delay_ms,
            "x-dead-letter-exchange": MAIN_EXCHANGE,
        },
    )
    await retry_q.bind(retry_ex)

    dead_q = await channel.declare_queue(QUEUE_DEAD_LETTER, durable=True)
    await dead_q.bind(dead_ex)

    return DeclaredTopology(
        main_exchange=main_ex,
        retry_exchange=retry_ex,
        dead_exchange=dead_ex,
        ingest_queue=ingest_q,
        analyze_queue=analyze_q,
    )
