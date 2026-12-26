"""HTTP & SSE protocol layer tests via `httpx.ASGITransport` with zero external services."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import Settings
from app.domain.analysis import (
    AnalysisMode,
    AnalysisReport,
    AnalysisTaskRecord,
    FailedTaskRecord,
    FollowupTurn,
    TaskStatus,
)
from app.domain.dataset import (
    DatasetStats,
    DatasetStatus,
    DatasetSummary,
    SourceSpec,
    UserAccount,
    UserRole,
)
from app.domain.errors import AuthenticationError, AuthorizationError
from app.main import create_app


class StubContainer:
    """In-memory stub AppContainer exercising FastAPI cookies, SSE, and error mapping."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.valid_token = "tok-123"
        self.user = UserAccount(
            id=1, username="alice", role=UserRole.ADMIN, created_at=datetime.now(UTC)
        )
        self.dataset = DatasetSummary(
            id=42,
            user_id=1,
            name="新品发布评论包",
            source_type="csv_package",
            status=DatasetStatus.READY,
            stats=DatasetStats(item_count=2, raw_feedback_count=13, unique_feedback_count=11),
            created_at=datetime.now(UTC),
        )
        self.task = AnalysisTaskRecord(
            id="task-001",
            dataset_id=42,
            user_id=1,
            user_goal="核心负面槽点是什么？",
            mode=AnalysisMode.TOPIC_MINING,
            status=TaskStatus.COMPLETED,
            current_stage="completed",
            report=AnalysisReport(
                resolved_mode=AnalysisMode.TOPIC_MINING,
                headline="续航与多口断连为两大核心痛点",
                executive_summary="已核验完成",
            ),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        self.auth_service = self
        self.dataset_service = self
        self.analysis_service = self
        self.admin_service = self

    async def health_status(self) -> dict[str, bool]:
        return {"postgres": True, "redis": True, "rabbitmq": True}

    async def shutdown(self) -> None:
        return None

    async def register(self, *, username: str, password: str) -> tuple[UserAccount, str]:
        return self.user.model_copy(update={"username": username}), "tok-123"

    async def login(self, *, username: str, password: str) -> tuple[UserAccount, str]:
        return self.user, "tok-123"

    async def authenticate_token(self, token: str | None) -> UserAccount:
        if token != self.valid_token:
            raise AuthenticationError("Invalid session")
        return self.user

    async def logout(self, token: str | None) -> None:
        return None

    async def change_password(
        self,
        *,
        user_id: int,
        current_password: str,
        new_password: str,
        current_token: str | None = None,
    ) -> str:
        self.valid_token = "tok-456"
        return self.valid_token

    async def delete_account(
        self,
        *,
        user_id: int,
        password: str,
        current_token: str | None = None,
    ) -> None:
        self.valid_token = ""
        return None

    def supported_sources(self) -> list[str]:
        return ["bilibili", "csv_package"]

    async def submit_dataset(
        self, *, user_id: int, spec: SourceSpec
    ) -> tuple[DatasetSummary, bool]:
        return self.dataset.model_copy(update={"name": spec.name or "Dataset"}), False

    async def list_datasets(self, *, user_id: int) -> list[DatasetSummary]:
        return [self.dataset]

    async def get_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        return self.dataset

    async def cancel_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        return self.dataset.model_copy(update={"status": DatasetStatus.CANCELLED})

    async def retry_dataset(self, dataset_id: int, *, user_id: int) -> DatasetSummary:
        return self.dataset.model_copy(update={"status": DatasetStatus.PENDING})

    async def delete_dataset(self, dataset_id: int, *, user_id: int) -> None:
        return None

    async def submit_task(self, **kwargs: Any) -> tuple[AnalysisTaskRecord, bool]:
        return self.task, False

    async def list_dataset_tasks(
        self, dataset_id: int, *, user_id: int
    ) -> list[AnalysisTaskRecord]:
        return [self.task]

    async def get_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        return self.task

    async def cancel_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        return self.task.model_copy(
            update={"status": TaskStatus.CANCELLED, "current_stage": "cancelled"}
        )

    async def retry_task(self, task_id: str, *, user_id: int) -> AnalysisTaskRecord:
        return self.task.model_copy(update={"status": TaskStatus.QUEUED, "current_stage": "queued"})

    async def delete_task(self, task_id: str, *, user_id: int) -> None:
        return None

    async def stream_task_events(
        self, task_id: str, *, user_id: int
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "snapshot", "data": self.task.model_dump_json()}

    async def rate_task(self, task_id: str, *, user_id: int, rating: int) -> None:
        return None

    async def ask_followup(self, task_id: str, *, user_id: int, question: str) -> FollowupTurn:
        return FollowupTurn(
            question=question,
            answer="续航问题集中在开启深度降噪场景 [C1]。",
            citation_ids=["C1"],
            created_at=datetime.now(UTC),
        )

    async def stream_followup(
        self, task_id: str, *, user_id: int, question: str
    ) -> AsyncIterator[dict[str, Any]]:
        turn = await self.ask_followup(task_id, user_id=user_id, question=question)

        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"event": "status", "data": '{"stage":"thinking","message":"正在分析..."}'}
            yield {"event": "token", "data": '{"delta":"续航问题集中在开启深度降噪场景 [C1]。"}'}
            yield {"event": "done", "data": turn.model_dump_json()}

        return _gen()

    async def list_dead_letters(
        self, *, actor: UserAccount, limit: int = 50
    ) -> list[FailedTaskRecord]:
        if actor.role != UserRole.ADMIN:
            raise AuthorizationError()
        return [
            FailedTaskRecord(
                id=7,
                task_type="agent_analyze",
                target_id="task-err",
                payload={"task_id": "task-err"},
                error_type="TransientError",
                error_message="Upstream timeout",
                attempts=3,
                status="dead_lettered",
                created_at=datetime.now(UTC),
            )
        ]

    async def replay_dead_letter(self, *, actor: UserAccount, failed_id: int) -> FailedTaskRecord:
        items = await self.list_dead_letters(actor=actor)
        return items[0].model_copy(update={"id": failed_id, "status": "replayed"})

    async def clear_dead_letters(self, *, actor: UserAccount) -> int:
        if actor.role != UserRole.ADMIN:
            raise AuthorizationError()
        return 1


async def test_fastapi_cookie_auth_dataset_task_sse_and_admin_flow() -> None:
    settings = Settings()
    stub = StubContainer(settings)
    app = create_app(settings, container=stub)  # type: ignore[arg-type]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/healthz")
        assert health.status_code == 200
        assert "X-Trace-Id" in health.headers

        unauth = await client.get("/api/v1/datasets")
        assert unauth.status_code == 401

        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "securepassword"},
        )
        assert login_resp.status_code == 200
        assert settings.session_cookie_name in login_resp.cookies

        sources = await client.get("/api/v1/datasets/sources")
        assert sources.json() == ["bilibili", "csv_package"]

        upload = await client.post(
            "/api/v1/datasets/upload",
            files={"file": ("comments.csv", b"comment_id,raw_text\n1,great\n", "text/csv")},
            data={"name": "测试集"},
        )
        assert upload.status_code == 202

        cancel_ds = await client.post("/api/v1/datasets/42/cancel")
        assert cancel_ds.status_code == 200
        assert cancel_ds.json()["status"] == "cancelled"

        retry_ds = await client.post("/api/v1/datasets/42/retry")
        assert retry_ds.status_code == 202
        assert retry_ds.json()["status"] == "pending"

        create_task = await client.post(
            "/api/v1/tasks",
            json={"dataset_id": 42, "user_goal": "核心负面槽点是什么？"},
        )
        assert create_task.status_code == 202

        sse_resp = await client.get("/api/v1/tasks/task-001/events")
        assert sse_resp.status_code == 200
        assert "event: snapshot" in sse_resp.text

        followup = await client.post(
            "/api/v1/tasks/task-001/followups",
            json={"question": "具体集中在哪个固件版本？"},
        )
        assert followup.status_code == 200
        assert followup.json()["citation_ids"] == ["C1"]

        followup_stream = await client.post(
            "/api/v1/tasks/task-001/followups/stream",
            json={"question": "具体集中在哪个固件版本？"},
        )
        assert followup_stream.status_code == 200
        assert "event: token" in followup_stream.text
        assert "event: done" in followup_stream.text

        dlq_replay = await client.post("/api/v1/admin/failed-tasks/7/replay")
        assert dlq_replay.status_code == 200
        assert dlq_replay.json()["status"] == "replayed"

        dlq_clear = await client.delete("/api/v1/admin/failed-tasks")
        assert dlq_clear.status_code == 204

        cancel_task = await client.post("/api/v1/tasks/task-001/cancel")
        assert cancel_task.status_code == 200
        assert cancel_task.json()["status"] == "cancelled"

        retry_task = await client.post("/api/v1/tasks/task-001/retry")
        assert retry_task.status_code == 202
        assert retry_task.json()["status"] == "queued"

        del_task = await client.delete("/api/v1/tasks/task-001")
        assert del_task.status_code == 204

        chg_pwd = await client.post(
            "/api/v1/auth/password",
            json={"current_password": "securepassword", "new_password": "newsecurepassword"},
        )
        assert chg_pwd.status_code == 200
        assert chg_pwd.json()["access_token"] == "tok-456"

        me_after = await client.get("/api/v1/auth/me")
        assert me_after.status_code == 200

        del_me = await client.request(
            "DELETE",
            "/api/v1/auth/me",
            json={"password": "newsecurepassword"},
        )
        assert del_me.status_code == 204

        me_gone = await client.get("/api/v1/auth/me")
        assert me_gone.status_code == 401
