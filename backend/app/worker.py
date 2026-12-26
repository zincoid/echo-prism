"""Standalone RabbitMQ async worker consuming dataset ingestion and LangGraph analysis queues."""

import asyncio
import contextlib
import signal
from typing import Any

from app.api.deps import AppContainer
from app.config import get_settings
from app.infra.mq.consumer import MqConsumer
from app.logging import configure_logging, get_logger

logger = get_logger(__name__)


async def run_worker() -> None:
    """Start RabbitMQ consumers and run until SIGINT/SIGTERM."""
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.app_env == "production")
    container = AppContainer(settings)

    async def _handle_ingest(payload: dict[str, Any], final_attempt: bool) -> None:
        dataset_id = int(payload["dataset_id"])
        await container.dataset_service.process_ingestion(dataset_id, final_attempt=final_attempt)

    async def _handle_analyze(payload: dict[str, Any], final_attempt: bool) -> None:
        task_id = str(payload["task_id"])
        await container.analysis_service.execute_task(task_id, final_attempt=final_attempt)

    consumer = MqConsumer(
        settings.rabbitmq_url,
        prefetch_count=settings.mq_prefetch_count,
        retry_delay_ms=settings.mq_retry_delay_ms,
        max_attempts=settings.mq_max_attempts,
        on_dead_letter=container.admin_service.record_dead_letter,
    )
    await consumer.start(on_ingest=_handle_ingest, on_analyze=_handle_analyze)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    logger.info("worker_ready")
    try:
        await stop_event.wait()
    finally:
        logger.info("worker_shutting_down")
        await consumer.close()
        await container.shutdown()


if __name__ == "__main__":
    asyncio.run(run_worker())
