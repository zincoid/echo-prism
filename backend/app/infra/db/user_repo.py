"""User persistence repository."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.dataset import UserAccount, UserRole
from app.domain.errors import ValidationFailedError
from app.infra.db.models import UserModel


def _to_account(row: UserModel) -> UserAccount:
    return UserAccount(
        id=row.id,
        username=row.username,
        role=UserRole(row.role),
        created_at=row.created_at,
    )


class UserRepository:
    """Aggregate repository for user accounts and password hashes."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, user_id: int) -> UserAccount | None:
        async with self._session_factory() as session:
            row = await session.get(UserModel, user_id)
            return _to_account(row) if row else None

    async def get_with_password(self, username: str) -> tuple[UserAccount, str] | None:
        async with self._session_factory() as session:
            stmt = select(UserModel).where(UserModel.username == username)
            row = await session.scalar(stmt)
            if row is None:
                return None
            return _to_account(row), row.password_hash

    async def create_user(
        self,
        *,
        username: str,
        password_hash: str,
        role: UserRole = UserRole.USER,
    ) -> UserAccount:
        async with self._session_factory() as session:
            entity = UserModel(
                username=username,
                password_hash=password_hash,
                role=role.value,
            )
            session.add(entity)
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise ValidationFailedError(f"Username '{username}' is already taken") from exc
            await session.refresh(entity)
            return _to_account(entity)

    async def ensure_admin(self, *, username: str, password_hash: str) -> UserAccount:
        existing = await self.get_with_password(username)
        if existing is not None:
            return existing[0]
        return await self.create_user(
            username=username,
            password_hash=password_hash,
            role=UserRole.ADMIN,
        )
