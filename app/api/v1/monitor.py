"""定时监控接口 — 创建、查询、删除监控任务。

POST   /api/v1/monitor       — 创建定时监控任务
GET    /api/v1/monitor       — 列出所有活跃监控
DELETE /api/v1/monitor/{id}  — 删除监控任务
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query

from app.schemas.request import MonitorRequest
from app.services.scheduler_service import MonitorConfig, SchedulerService

logger = logging.getLogger(__name__)

router = APIRouter()

# 模块级调度器单例（与 FastAPI app 生命周期绑定）
_scheduler: SchedulerService | None = None


def get_scheduler() -> SchedulerService:
    """获取调度器单例。

    Returns:
        SchedulerService 实例。

    Raises:
        RuntimeError: 调度器未初始化（应用启动时会自动初始化）。
    """
    global _scheduler
    if _scheduler is None:
        _scheduler = SchedulerService()
        _scheduler.start()
        logger.info("Scheduler auto-initialized")
    return _scheduler


@router.post("/monitor", status_code=201)
async def create_monitor(body: MonitorRequest) -> dict:
    """创建定时监控任务。

    Args:
        body: 监控配置（竞品列表、Cron 表达式、通知渠道）。

    Returns:
        dict: {"job_id": "...", "message": "..."}

    Raises:
        HTTPException 400: Cron 表达式无效。
    """
    config = MonitorConfig(
        competitors=[c.model_dump() for c in body.competitors],
        schedule_cron=body.schedule_cron,
        notify_channels=body.notify_channels,
        priority=body.priority,
    )

    try:
        scheduler = get_scheduler()
        job_id = await scheduler.add_monitor(config)
        return {
            "job_id": job_id,
            "message": "监控任务已创建（已持久化，重启后自动恢复）",
            "next_run": "由 Cron 表达式决定",
            "schedule": body.schedule_cron,
        }
    except Exception as exc:
        logger.error("Failed to create monitor: %s", exc)
        # 把 APScheduler 的技术错误转成友好提示
        if "Wrong number of fields" in str(exc):
            detail = "Cron 表达式格式错误：应为 5 个空格分隔的字段（分 时 日 月 周），如 '0 9 * * 1'"
        else:
            detail = f"创建监控任务失败: {exc}"
        raise HTTPException(status_code=400, detail=detail)


@router.get("/monitor")
async def list_monitors() -> dict:
    """列出所有活跃的监控任务。

    Returns:
        dict: {"monitors": [...], "count": N}
    """
    scheduler = get_scheduler()
    monitors = await scheduler.list_monitors()
    return {"monitors": monitors, "count": len(monitors)}


@router.get("/monitor/alerts")
async def list_monitor_alerts(
    limit: int = 50,
    competitor: str | None = Query(default=None, description="按竞品名过滤（R2.3 变化轨迹）"),
) -> dict:
    """列出最近的监控警报（支持按竞品过滤，形成单竞品的变化轨迹）。

    Args:
        limit: 返回的警报数量上限。
        competitor: 可选，只返回该竞品的变化记录。

    Returns:
        dict: {"alerts": [...], "count": N}
    """
    from app.database import async_session_factory
    from app.models.monitor_alert import MonitorAlert
    from sqlalchemy import select

    async with async_session_factory() as session:
        stmt = (
            select(MonitorAlert)
            .order_by(MonitorAlert.created_at.desc())
            .limit(limit)
        )
        if competitor:
            stmt = (
                select(MonitorAlert)
                .where(MonitorAlert.competitor_name == competitor)
                .order_by(MonitorAlert.created_at.desc())
                .limit(limit)
            )
        result = await session.execute(stmt)
        alerts = result.scalars().all()

        items = [
            {
                "id": str(a.id),
                "competitor_name": a.competitor_name,
                "change_type": a.change_type,
                "detail": a.detail,
                "severity": a.severity,
                "created_at": a.created_at.isoformat(),
            }
            for a in alerts
        ]
        return {"alerts": items, "count": len(items)}


@router.post("/monitor/weekly-report")
async def trigger_weekly_report(
    days: int = Query(default=7, ge=1, le=30, description="统计最近 N 天"),
) -> dict:
    """手动触发竞品周报生成与推送（R5.1）。

    Args:
        days: 统计最近 N 天的竞品活动。

    Returns:
        dict: {"sent": bool, "message": str}
    """
    from app.services.weekly_report import send_weekly_report

    sent = await send_weekly_report(days=days)
    return {
        "sent": sent,
        "message": "周报已推送" if sent else "无活动或推送失败（详见日志）",
    }


@router.delete("/monitor/{job_id}")
async def delete_monitor(job_id: str) -> dict:
    """删除指定的监控任务。

    Args:
        job_id: 监控任务 ID。

    Returns:
        dict: {"job_id": "...", "deleted": true}

    Raises:
        HTTPException 404: 任务不存在。
    """
    scheduler = get_scheduler()
    success = await scheduler.remove_monitor(job_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"监控任务不存在: {job_id}")
    return {"job_id": job_id, "deleted": True}
