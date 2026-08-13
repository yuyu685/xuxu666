"""Celery 异步任务配置。

用于执行耗时的竞品采集和分析任务（与 FastAPI 请求生命周期解耦）。
"""

from __future__ import annotations

from celery import Celery

from app.config import settings

# ---------------------------------------------------------------------------
# Celery 应用实例
# ---------------------------------------------------------------------------

app = Celery(
    "competitor_radar",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "app.services.celery_tasks",
    ],
)

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=600,   # 10 分钟软超时
    task_time_limit=900,        # 15 分钟硬超时
    result_expires=3600 * 24,   # 结果保留 24 小时
)

logger = app.log.get_default_logger()

# ---------------------------------------------------------------------------
# 健康检查任务
# ---------------------------------------------------------------------------


@app.task(name="ping", bind=True)
def ping(self) -> str:
    """Celery 健康检查 — 简单的 ping/pong。"""
    return "pong"
