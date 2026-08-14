"""Alembic 迁移环境配置。

自动发现 app.models 中的所有 ORM 模型，基于变化生成迁移脚本。
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

# 加载 .env（确保环境变量在 Alembic 上下文可用）
load_dotenv()

# Alembic Config 对象
config = context.config

# 从环境变量覆盖 sqlalchemy.url
database_url_sync = os.getenv(
    "DATABASE_URL_SYNC",
    "postgresql+psycopg2://postgres:CHANGE_ME@db_postgres:5432/competitor_radar",
)
config.set_main_option("sqlalchemy.url", database_url_sync)

# 日志配置
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ---------------------------------------------------------------------------
# 导入所有模型 — Alembic 通过 Base.metadata 自动检测表结构变化
# ---------------------------------------------------------------------------
from app.database import Base
from app.models import Competitor, AnalysisTask, Report, MonitorAlert, MonitorJob  # noqa: F401

target_metadata = Base.metadata


# ---------------------------------------------------------------------------
# 迁移执行
# ---------------------------------------------------------------------------

def run_migrations_offline() -> None:
    """离线模式 — 生成 SQL 脚本而非直接执行。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式 — 直接连接数据库执行 DDL。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
