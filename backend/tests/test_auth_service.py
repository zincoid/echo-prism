"""Unit tests for AuthService password rotation and account deletion lifecycle."""

from datetime import UTC, datetime

import pytest

from app.domain.dataset import UserAccount, UserRole
from app.domain.errors import AuthenticationError, ValidationFailedError
from app.services.auth_service import AuthService


class FakeUserRepo:
    def __init__(self) -> None:
        self._users: dict[int, tuple[UserAccount, str]] = {}
        self._next_id = 1
        self.active_datasets: dict[int, list[int]] = {}
        self.active_tasks: dict[int, list[str]] = {}

    async def get_by_id(self, user_id: int) -> UserAccount | None:
        row = self._users.get(user_id)
        return row[0] if row else None

    async def get_with_password(self, username: str) -> tuple[UserAccount, str] | None:
        for account, pw_hash in self._users.values():
            if account.username == username:
                return account, pw_hash
        return None

    async def get_with_password_by_id(self, user_id: int) -> tuple[UserAccount, str] | None:
        return self._users.get(user_id)

    async def create_user(
        self, *, username: str, password_hash: str, role: UserRole = UserRole.USER
    ) -> UserAccount:
        uid = self._next_id
        self._next_id += 1
        account = UserAccount(id=uid, username=username, role=role, created_at=datetime.now(UTC))
        self._users[uid] = (account, password_hash)
        return account

    async def update_password(self, *, user_id: int, password_hash: str) -> bool:
        row = self._users.get(user_id)
        if row is None:
            return False
        self._users[user_id] = (row[0], password_hash)
        return True

    async def list_active_work_ids(self, user_id: int) -> tuple[list[int], list[str]]:
        return list(self.active_datasets.get(user_id, [])), list(self.active_tasks.get(user_id, []))

    async def delete_user(self, user_id: int) -> bool:
        row = self._users.get(user_id)
        if row is None:
            return False
        if row[0].role == UserRole.ADMIN:
            admins = sum(1 for acc, _ in self._users.values() if acc.role == UserRole.ADMIN)
            if admins <= 1:
                raise ValidationFailedError("Cannot delete the last administrator account")
        del self._users[user_id]
        return True


class FakeSessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, int] = {}
        self._seq = 0

    async def create_session(self, user_id: int) -> str:
        self._seq += 1
        tok = f"tok-{self._seq}"
        self._sessions[tok] = user_id
        return tok

    async def resolve_user_id(self, token: str) -> int | None:
        return self._sessions.get(token)

    async def revoke_session(self, token: str) -> None:
        self._sessions.pop(token, None)

    async def revoke_all_user_sessions(self, user_id: int) -> None:
        for tok in [k for k, uid in self._sessions.items() if uid == user_id]:
            self._sessions.pop(tok, None)


class FakeBroadcaster:
    def __init__(self) -> None:
        self.cancelled: list[tuple[str, str | int]] = []
        self.stages: list[tuple[int, str]] = []

    async def signal_task_cancel(
        self, target_id: str | int, ttl_seconds: int = 3600, *, scope: str = "task"
    ) -> None:
        self.cancelled.append((scope, target_id))

    async def set_dataset_stage(
        self, dataset_id: int, stage: str, detail: str = "", ttl_seconds: int = 3600
    ) -> None:
        self.stages.append((dataset_id, stage))


async def test_change_password_rotates_sessions_and_rejects_invalid_inputs() -> None:
    repo = FakeUserRepo()
    sessions = FakeSessionStore()
    svc = AuthService(user_repo=repo, session_store=sessions)  # type: ignore[arg-type]

    user, tok1 = await svc.register(username="bob", password="oldpassword1")
    _, tok2 = await svc.login(username="bob", password="oldpassword1")

    with pytest.raises(AuthenticationError):
        await svc.change_password(
            user_id=user.id,
            current_password="wrongpassword",
            new_password="newpassword2",
            current_token=tok1,
        )

    with pytest.raises(ValidationFailedError):
        await svc.change_password(
            user_id=user.id,
            current_password="oldpassword1",
            new_password="oldpassword1",
            current_token=tok1,
        )

    new_tok = await svc.change_password(
        user_id=user.id,
        current_password="oldpassword1",
        new_password="newpassword2",
        current_token=tok1,
    )
    assert new_tok not in {tok1, tok2}
    assert await sessions.resolve_user_id(tok1) is None
    assert await sessions.resolve_user_id(tok2) is None
    assert (await svc.authenticate_token(new_tok)).id == user.id

    with pytest.raises(AuthenticationError):
        await svc.login(username="bob", password="oldpassword1")
    logged_in, _ = await svc.login(username="bob", password="newpassword2")
    assert logged_in.id == user.id


async def test_delete_account_cancels_active_work_and_protects_last_admin() -> None:
    repo = FakeUserRepo()
    sessions = FakeSessionStore()
    broadcaster = FakeBroadcaster()
    svc = AuthService(
        user_repo=repo,  # type: ignore[arg-type]
        session_store=sessions,  # type: ignore[arg-type]
        broadcaster=broadcaster,  # type: ignore[arg-type]
    )

    user, tok = await svc.register(username="carol", password="password123")
    repo.active_datasets[user.id] = [10, 11]
    repo.active_tasks[user.id] = ["task-a"]

    with pytest.raises(AuthenticationError):
        await svc.delete_account(user_id=user.id, password="wrong", current_token=tok)
    assert broadcaster.cancelled == []

    await svc.delete_account(user_id=user.id, password="password123", current_token=tok)
    assert ("dataset", 10) in broadcaster.cancelled
    assert ("dataset", 11) in broadcaster.cancelled
    assert ("task", "task-a") in broadcaster.cancelled
    assert await sessions.resolve_user_id(tok) is None
    assert await repo.get_by_id(user.id) is None

    admin = await repo.create_user(
        username="root",
        password_hash=(await svc.register(username="tmp", password="adminpassword"))[0].username,
        role=UserRole.ADMIN,
    )
    # Set a real Argon2id hash for the admin user
    _, admin_tok = await svc.register(username="admin2", password="adminpassword")
    tmp_hash = (await repo.get_with_password("admin2"))[1]  # type: ignore[index]
    await repo.update_password(user_id=admin.id, password_hash=tmp_hash)
    repo.active_tasks[admin.id] = ["task-admin"]

    with pytest.raises(ValidationFailedError, match="last administrator"):
        await svc.delete_account(
            user_id=admin.id, password="adminpassword", current_token=admin_tok
        )
    assert ("task", "task-admin") not in broadcaster.cancelled
