import time
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# 异步引擎
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,       # debug 模式下打印 SQL
    pool_size=10,              # 连接池大小
    max_overflow=20,           # 超出 pool_size 后最多再开的连接数
    pool_recycle=3600,         # 连接复用时间（秒），避免 MySQL 8 小时断连
    pool_pre_ping=True,        # 每次取连接前先 ping，自动剔除失效连接
)

# 异步会话工厂
AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,    # commit 后对象属性不过期，避免二次 await 刷新
)


# ORM 基类，所有 Model 继承此类
class Base(DeclarativeBase):
    pass


async def init_db() -> None:
    """应用启动时调用，自动建表（开发用）。生产环境建议改用 Alembic 迁移。"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """应用关闭时调用，释放连接池。"""
    await engine.dispose()


async def check_db_health() -> dict:
    """
    检查数据库连接是否正常。
    返回包含状态、响应时间、数据库版本的字典。
    正常返回示例：{"status": "ok",      "latency_ms": 3.21, "version": "8.0.32"}
    异常返回示例：{"status": "error",   "latency_ms": None, "detail": "..."}
    """
    start = time.perf_counter()
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT VERSION()"))
            version = result.scalar_one()
        latency = round((time.perf_counter() - start) * 1000, 2)
        return {"status": "ok", "latency_ms": latency, "version": version}
    except Exception as e:
        latency = round((time.perf_counter() - start) * 1000, 2)
        return {"status": "error", "latency_ms": latency, "detail": str(e)}


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI 依赖注入函数，供路由层通过 Depends(get_db) 获取异步会话。

    用法示例：
        from fastapi import Depends
        from sqlalchemy.ext.asyncio import AsyncSession
        from app.core.database import get_db

        @router.get("/items")
        async def list_items(db: AsyncSession = Depends(get_db)):
            result = await db.execute(select(Item))
            return result.scalars().all()
    """
    async with AsyncSessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
