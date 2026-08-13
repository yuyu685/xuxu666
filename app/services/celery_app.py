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


@app.task(name="run_analysis_task", bind=True)
def run_analysis_task(
    self,
    competitors: list[dict[str, str]],
    focus: str = "全方位分析",
    model_name: str = "gpt-4o",
    task_id: str = "",
) -> dict:
    """异步执行竞品分析任务（Celery 任务入口）。

    Args:
        competitors: 竞品列表。
        focus: 分析重点。
        model_name: LLM 模型。
        task_id: 关联的任务 UUID。

    Returns:
        dict: 分析结果摘要。
    """
    # Celery 任务内部使用 asyncio
    import asyncio

    async def _run() -> dict:
        from app.agents.orchestrator import CompetitorAnalysisOrchestrator

        orchestrator = CompetitorAnalysisOrchestrator()
        result = await orchestrator.run(
            competitors=competitors,
            focus=focus,
            model_name=model_name,
        )
        return {
            "task_id": task_id,
            "status": result.get("status", "unknown"),
            "report_id": result.get("report_id"),
        }

    return asyncio.run(_run())
