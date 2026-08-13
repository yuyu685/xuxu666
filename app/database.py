"""SQLAlchemy 异步引擎、Session 工厂及 Base 模型。

复用本地 Dify 的 PostgreSQL 实例，通过环境变量获取连接信息。
"""

from __future__ import annotations

import logging
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 异步引擎（connect_args 仅对 SQLite 生效，PostgreSQL 忽略）
# ---------------------------------------------------------------------------
engine = create_async_engine(
    settings.database_url,
    echo=settings.app_debug,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=3600,
)

# ---------------------------------------------------------------------------
# Session 工厂
# ---------------------------------------------------------------------------
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# ---------------------------------------------------------------------------
# 声明式基类
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""
    pass


# ---------------------------------------------------------------------------
# FastAPI 依赖 — 获取数据库会话
# ---------------------------------------------------------------------------
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI Depends: 为每个请求生成独立的数据库会话，请求结束时自动关闭。

    Yields:
        AsyncSession: SQLAlchemy 异步会话实例。
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_connection() -> bool:
    """检查数据库连接是否正常。

    Returns:
        bool: 连接成功返回 True，否则返回 False。
    """
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("Database connection OK")
        return True
    except Exception as exc:
        logger.error("Database connection failed: %s", exc)
        return False
