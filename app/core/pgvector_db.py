"""
pgvector_db.py —— PostgreSQL + pgvector 异步引擎

独立于主 MySQL 引擎，专门用于候选人能力向量存储与相似度检索。
会话工厂：PGVectorSessionFactory
依赖注入：get_pgvector_db()
"""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


pg_engine = create_async_engine(
    settings.pgvector_url,
    echo=settings.debug,
    pool_size=5,
    max_overflow=10,
    pool_recycle=3600,
    pool_pre_ping=True,
)

PGVectorSessionFactory = async_sessionmaker(
    bind=pg_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class PGBase(DeclarativeBase):
    pass


async def init_pgvector_db() -> None:
    """启动时建表，并确保 pgvector 扩展已启用。"""
    from sqlalchemy import text
    async with pg_engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(PGBase.metadata.create_all)


async def close_pgvector_db() -> None:
    await pg_engine.dispose()


async def get_pgvector_db() -> AsyncGenerator[AsyncSession, None]:
    async with PGVectorSessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
