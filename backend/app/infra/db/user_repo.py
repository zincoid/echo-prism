"""User persistence repository."""

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.analysis import TaskStatus
from app.domain.dataset import DatasetStatus, UserAccount, UserRole
from app.domain.errors import ValidationFailedError
from app.infra.db.models import AnalysisTaskModel, DatasetModel, UserModel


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

    async def get_with_password_by_id(self, user_id: int) -> tuple[UserAccount, str] | None:
        async with self._session_factory() as session:
            row = await session.get(UserModel, user_id)
            if row is None:
                return None
            return _to_account(row), row.password_hash

    async def update_password(self, *, user_id: int, password_hash: str) -> bool:
        async with self._session_factory() as session:
            stmt = (
                update(UserModel).where(UserModel.id == user_id).values(password_hash=password_hash)
            )
            res = await session.execute(stmt)
            await session.commit()
            return bool(res.rowcount)

    async def list_active_work_ids(self, user_id: int) -> tuple[list[int], list[str]]:
        async with self._session_factory() as session:
            ds_stmt = select(DatasetModel.id).where(
                DatasetModel.user_id == user_id,
                DatasetModel.status.in_(
                    (DatasetStatus.PENDING.value, DatasetStatus.PROCESSING.value)
                ),
            )
            task_stmt = select(AnalysisTaskModel.id).where(
                AnalysisTaskModel.user_id == user_id,
                AnalysisTaskModel.status.in_((TaskStatus.QUEUED.value, TaskStatus.RUNNING.value)),
            )
            ds_ids = list((await session.scalars(ds_stmt)).all())
            task_ids = list((await session.scalars(task_stmt)).all())
            return ds_ids, task_ids

    async def delete_user(self, user_id: int) -> bool:
        async with self._session_factory() as session:
            row = await session.get(UserModel, user_id)
            if row is None:
                return False
            if row.role == UserRole.ADMIN.value:
                admin_count = await session.scalar(
                    select(func.count(UserModel.id)).where(UserModel.role == UserRole.ADMIN.value)
                )
                if (admin_count or 0) <= 1:
                    raise ValidationFailedError("Cannot delete the last administrator account")
            res = await session.execute(delete(UserModel).where(UserModel.id == user_id))
            await session.commit()
            return bool(res.rowcount)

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
