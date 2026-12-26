"""SQLAlchemy 2.0 async engine and session factory configuration."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_db_engine(database_url: str, *, echo: bool = False) -> AsyncEngine:
    """Create a pooled SQLAlchemy AsyncEngine for PostgreSQL (`asyncpg`)."""
    return create_async_engine(
        database_url,
        echo=echo,
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory with `expire_on_commit=False`."""
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def check_db_health(session_factory: async_sessionmaker[AsyncSession]) -> bool:
    """Verify PostgreSQL connectivity via a lightweight `SELECT 1` probe."""
    try:
        async with session_factory() as session:
            result = await session.scalar(text("SELECT 1"))
            return result == 1
    except Exception:
        return False
