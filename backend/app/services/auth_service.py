"""Argon2id (`pwdlib`) user registration, login, and Redis session lifecycle service."""

import asyncio
import re

from pwdlib import PasswordHash

from app.domain.dataset import UserAccount, UserRole
from app.domain.errors import AuthenticationError, ValidationFailedError
from app.infra.db.user_repo import UserRepository
from app.infra.redis.session_store import SessionStore

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
_PASSWORD_HASHER = PasswordHash.recommended()


class AuthService:
    """Manages user authentication with off-loop Argon2id hashing and opaque Redis sessions."""

    def __init__(self, *, user_repo: UserRepository, session_store: SessionStore) -> None:
        self._users = user_repo
        self._sessions = session_store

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

    async def bootstrap_admin(self, *, username: str, password: str) -> None:
        if not username.strip() or len(password) < 8:
            return
        pw_hash = await asyncio.to_thread(_PASSWORD_HASHER.hash, password)
        await self._users.ensure_admin(username=username.strip(), password_hash=pw_hash)
