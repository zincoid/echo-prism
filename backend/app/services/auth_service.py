"""Argon2id (`pwdlib`) user registration, login, and Redis session lifecycle service."""

import asyncio
import re

from pwdlib import PasswordHash

from app.domain.dataset import UserAccount, UserRole
from app.domain.errors import AuthenticationError, ValidationFailedError
from app.infra.db.user_repo import UserRepository
from app.infra.redis.pubsub import EventBroadcaster
from app.infra.redis.session_store import SessionStore

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
_PASSWORD_HASHER = PasswordHash.recommended()


class AuthService:
    """Manages user authentication with off-loop Argon2id hashing and opaque Redis sessions."""

    def __init__(
        self,
        *,
        user_repo: UserRepository,
        session_store: SessionStore,
        broadcaster: EventBroadcaster | None = None,
    ) -> None:
        self._users = user_repo
        self._sessions = session_store
        self._broadcaster = broadcaster

    async def register(self, *, username: str, password: str) -> tuple[UserAccount, str]:
        clean_user = username.strip()
        if not _USERNAME_RE.fullmatch(clean_user):
            raise ValidationFailedError(
                "Username must be 3-32 characters (letters, digits, underscore, hyphen)"
            )
        if len(password) < 8:
            raise ValidationFailedError("Password must be at least 8 characters")

        pw_hash = await asyncio.to_thread(_PASSWORD_HASHER.hash, password)
        account = await self._users.create_user(
            username=clean_user, password_hash=pw_hash, role=UserRole.USER
        )
        token = await self._sessions.create_session(account.id)
        return account, token

    async def login(self, *, username: str, password: str) -> tuple[UserAccount, str]:
        found = await self._users.get_with_password(username.strip())
        if found is None:
            raise AuthenticationError("Invalid username or password")
        account, pw_hash = found
        valid = await asyncio.to_thread(_PASSWORD_HASHER.verify, password, pw_hash)
        if not valid:
            raise AuthenticationError("Invalid username or password")
        token = await self._sessions.create_session(account.id)
        return account, token

    async def authenticate_token(self, token: str | None) -> UserAccount:
        if not token:
            raise AuthenticationError("Missing session token")
        user_id = await self._sessions.resolve_user_id(token)
        if user_id is None:
            raise AuthenticationError("Session expired or invalid")
        account = await self._users.get_by_id(user_id)
        if account is None:
            raise AuthenticationError("Account no longer exists")
        return account

    async def logout(self, token: str | None) -> None:
        if token:
            await self._sessions.revoke_session(token)

    async def change_password(
        self,
        *,
        user_id: int,
        current_password: str,
        new_password: str,
        current_token: str | None = None,
    ) -> str:
        if len(new_password) < 8:
            raise ValidationFailedError("Password must be at least 8 characters")
        if new_password == current_password:
            raise ValidationFailedError("New password must differ from current password")

        found = await self._users.get_with_password_by_id(user_id)
        if found is None:
            raise AuthenticationError("Account no longer exists")
        _, pw_hash = found
        valid = await asyncio.to_thread(_PASSWORD_HASHER.verify, current_password, pw_hash)
        if not valid:
            raise AuthenticationError("Current password is incorrect")

        new_hash = await asyncio.to_thread(_PASSWORD_HASHER.hash, new_password)
        updated = await self._users.update_password(user_id=user_id, password_hash=new_hash)
        if not updated:
            raise AuthenticationError("Account no longer exists")

        await self._sessions.revoke_all_user_sessions(user_id)
        if current_token:
            await self._sessions.revoke_session(current_token)
        return await self._sessions.create_session(user_id)

    async def delete_account(
        self,
        *,
        user_id: int,
        password: str,
        current_token: str | None = None,
    ) -> None:
        found = await self._users.get_with_password_by_id(user_id)
        if found is None:
            raise AuthenticationError("Account no longer exists")
        _, pw_hash = found
        valid = await asyncio.to_thread(_PASSWORD_HASHER.verify, password, pw_hash)
        if not valid:
            raise AuthenticationError("Current password is incorrect")

        dataset_ids, task_ids = await self._users.list_active_work_ids(user_id)
        deleted = await self._users.delete_user(user_id)
        if not deleted:
            raise AuthenticationError("Account no longer exists")

        if self._broadcaster is not None:
            for did in dataset_ids:
                await self._broadcaster.signal_task_cancel(did, scope="dataset")
                await self._broadcaster.set_dataset_stage(did, "failed")
            for tid in task_ids:
                await self._broadcaster.signal_task_cancel(tid, scope="task")

        await self._sessions.revoke_all_user_sessions(user_id)
        if current_token:
            await self._sessions.revoke_session(current_token)

    async def bootstrap_admin(self, *, username: str, password: str) -> None:
        if not username.strip() or len(password) < 8:
            return
        pw_hash = await asyncio.to_thread(_PASSWORD_HASHER.hash, password)
        await self._users.ensure_admin(username=username.strip(), password_hash=pw_hash)
