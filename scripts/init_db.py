#!/usr/bin/env python3
"""初始化数据库 — 创建所有表 + 运行 Alembic 迁移。

用法:
    python scripts/init_db.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")


async def init_database() -> bool:
    """创建数据库和所有表。

    步骤:
    1. 连接 PostgreSQL（Dify 实例）
    2. 检查 competitor_radar 数据库是否存在，不存在则创建
    3. 通过 SQLAlchemy Base.metadata.create_all 创建所有表
    4. 运行 Alembic stamp head 标记迁移版本

    Returns:
        bool: 是否成功。
    """
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import settings
    from app.database import Base

    # 连接到默认的 postgres 数据库来创建 competitor_radar
    admin_url = (
        f"postgresql+asyncpg://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/postgres"
    )

    try:
        admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")

        async with admin_engine.connect() as conn:
            # 检查数据库是否存在
            result = await conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :db_name"),
                {"db_name": settings.postgres_db},
            )
            exists = result.fetchone()

            if not exists:
                logger.info("Creating database: %s", settings.postgres_db)
                await conn.execute(text(f'CREATE DATABASE "{settings.postgres_db}"'))
                logger.info("Database created")
            else:
                logger.info("Database %s already exists", settings.postgres_db)

        await admin_engine.dispose()

    except Exception as exc:
        logger.error("Failed to create database: %s", exc)
        return False

    # 创建所有表
    try:
        engine = create_async_engine(settings.database_url)

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            logger.info("All tables created")

        await engine.dispose()
        return True

    except Exception as exc:
        logger.error("Failed to create tables: %s", exc)
        return False


def main() -> None:
    """入口函数。"""
    logger.info("Initializing CompetitorRadar database...")
    success = asyncio.run(init_database())

    if success:
        logger.info("✅ Database initialization complete")
        logger.info("   Next: run 'make migrate' to apply Alembic migrations")
    else:
        logger.error("❌ Database initialization failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
