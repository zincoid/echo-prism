"""Explicit constructor dependency wiring and Cookie/Bearer authentication extraction."""

from fastapi import Depends, Request

from app.config import Settings
from app.datasources.bilibili import BilibiliPublicAdapter
from app.datasources.csv_package import GenericCsvPackageAdapter
from app.datasources.registry import DataSourceRegistry
from app.domain.dataset import DatasetSummary, UserAccount, UserRole
from app.domain.errors import AuthorizationError
from app.infra.db.analytics_reader import SqlAnalyticsReader
from app.infra.db.dataset_repo import DatasetRepository
from app.infra.db.failed_task_repo import FailedTaskRepository
from app.infra.db.session import check_db_health, create_db_engine, create_session_factory
from app.infra.db.task_repo import TaskRepository
from app.infra.db.user_repo import UserRepository
from app.infra.llm.client import OpenAICompatibleLLMGateway
from app.infra.mq.publisher import MqPublisher
from app.infra.redis.client import RedisClient
from app.infra.redis.pubsub import EventBroadcaster
from app.infra.redis.rate_limit import SlidingWindowRateLimiter
from app.infra.redis.session_store import SessionStore
from app.services.admin_service import AdminService
from app.services.analysis_service import AnalysisService
from app.services.auth_service import AuthService
from app.services.dataset_service import DatasetService


class AppContainer:
    """Explicit root dependency container shared by `main.py` and `worker.py`."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine = create_db_engine(settings.database_url)
        self.session_factory = create_session_factory(self.engine)

        self.redis_client = RedisClient(settings.redis_url)
        self.session_store = SessionStore(
            self.redis_client, ttl_seconds=settings.session_ttl_seconds
        )
        self.rate_limiter = SlidingWindowRateLimiter(
            settings.redis_url,
            user_per_minute=settings.rate_limit_user_per_minute,
            global_per_minute=settings.rate_limit_global_per_minute,
        )
        self.broadcaster = EventBroadcaster(self.redis_client)
        self.publisher = MqPublisher(
            settings.rabbitmq_url, retry_delay_ms=settings.mq_retry_delay_ms
        )
        self.llm = OpenAICompatibleLLMGateway(settings)

        self.registry = DataSourceRegistry()
        self.registry.register(
            BilibiliPublicAdapter(
                cookie=settings.bilibili_cookie,
                max_comments=settings.bilibili_max_comments,
                request_delay_sec=settings.bilibili_request_delay_sec,
            )
        )
        self.registry.register(GenericCsvPackageAdapter(max_bytes=settings.max_upload_bytes))

        self.user_repo = UserRepository(self.session_factory)
        self.dataset_repo = DatasetRepository(self.session_factory)
        self.task_repo = TaskRepository(self.session_factory)
        self.failed_repo = FailedTaskRepository(self.session_factory)

        self.auth_service = AuthService(
            user_repo=self.user_repo,
            session_store=self.session_store,
            broadcaster=self.broadcaster,
        )
        self.dataset_service = DatasetService(
            registry=self.registry,
            dataset_repo=self.dataset_repo,
            publisher=self.publisher,
            broadcaster=self.broadcaster,
            rate_limiter=self.rate_limiter,
            llm=self.llm,
            embedding_dim=settings.llm_embedding_dim,
        )
        self.analysis_service = AnalysisService(
            dataset_repo=self.dataset_repo,
            task_repo=self.task_repo,
            reader_factory=self._make_reader,
            redis_client=self.redis_client,
            broadcaster=self.broadcaster,
            rate_limiter=self.rate_limiter,
            publisher=self.publisher,
            llm=self.llm,
            max_tool_steps=settings.agent_max_tool_steps,
            max_critic_rounds=settings.agent_max_critic_rounds,
        )
        self.admin_service = AdminService(
            failed_repo=self.failed_repo,
            dataset_repo=self.dataset_repo,
            task_repo=self.task_repo,
            publisher=self.publisher,
        )

    def _make_reader(self, summary: DatasetSummary) -> SqlAnalyticsReader:
        return SqlAnalyticsReader(self.session_factory, summary)

    async def health_status(self) -> dict[str, bool]:
        return {
            "postgres": await check_db_health(self.session_factory),
            "redis": await self.redis_client.ping(),
            "rabbitmq": await self.publisher.ping(),
        }

    async def shutdown(self) -> None:
        await self.publisher.close()
        await self.redis_client.close()
        await self.engine.dispose()


def get_container(request: Request) -> AppContainer:
    container: AppContainer = request.app.state.container
    return container


def extract_request_token(request: Request, cookie_name: str) -> str | None:
    cookie_token = request.cookies.get(cookie_name)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


async def get_current_user(
    request: Request, container: AppContainer = Depends(get_container)
) -> UserAccount:
    token = extract_request_token(request, container.settings.session_cookie_name)
    return await container.auth_service.authenticate_token(token)


async def require_admin_user(user: UserAccount = Depends(get_current_user)) -> UserAccount:
    if user.role != UserRole.ADMIN:
        raise AuthorizationError("Administrator access required")
    return user
