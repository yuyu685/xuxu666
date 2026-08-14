"""周期竞品周报（R5.1）— 汇总一段时间内的竞品变化，生成周报推送到通知渠道。

定时汇总监控警报 + 新报告，用 LLM 生成结构化周报摘要，推送飞书/钉钉。
可手动触发，或接入调度器定时执行。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)


async def _collect_week_activity(days: int = 7) -> dict[str, Any]:
    """收集最近 N 天的监控警报与新报告。

    Returns:
        {"alerts": [...], "new_reports": [...], "alert_count": N, "report_count": M}
    """
    from app.database import async_session_factory
    from app.models.monitor_alert import MonitorAlert
    from app.models.report import Report
    from sqlalchemy import desc, select

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    async with async_session_factory() as session:
        alert_result = await session.execute(
            select(MonitorAlert).where(MonitorAlert.created_at >= cutoff).order_by(desc(MonitorAlert.created_at))
        )
        alerts = alert_result.scalars().all()

        report_result = await session.execute(
            select(Report).where(Report.created_at >= cutoff).order_by(desc(Report.created_at))
        )
        reports = report_result.scalars().all()

    return {
        "alerts": [
            {
                "competitor": a.competitor_name,
                "type": a.change_type,
                "detail": a.detail,
                "severity": a.severity,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in alerts
        ],
        "new_reports": [
            {"title": r.title, "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in reports
        ],
        "alert_count": len(alerts),
        "report_count": len(reports),
    }


async def generate_weekly_summary(days: int = 7) -> str:
    """生成周报摘要文本（LLM 汇总变化）。

    Returns:
        str: Markdown 格式的周报；无活动时返回空串。
    """
    activity = await _collect_week_activity(days)
    if activity["alert_count"] == 0 and activity["report_count"] == 0:
        return ""

    try:
        import json

        from langchain_core.messages import HumanMessage, SystemMessage

        from app.services.llm_service import get_llm

        prompt = (
            "你是竞品情报周报撰写助手。基于以下一周内的竞品活动数据，"
            "生成一份简洁的竞品周报（Markdown），包含：\n"
            "1. 本周关键变化（竞品动态、价格、功能等，最多 5 条）\n"
            "2. 值得关注的风险与机会\n"
            "3. 建议行动（1-2 条）\n"
            "控制 300 字以内，用要点，不要空话。\n\n"
            f"活动数据（JSON）：\n{json.dumps(activity, ensure_ascii=False, default=str)[:6000]}"
        )
        llm = get_llm(None)
        response = await llm.ainvoke([SystemMessage(content=prompt)])
        return str(response.content).strip()
    except Exception as exc:
        logger.warning("Weekly summary generation failed: %s", exc)
        return ""


async def send_weekly_report(days: int = 7, notify_channels: list[str] | None = None) -> bool:
    """生成并推送竞品周报。

    Args:
        days: 统计最近 N 天。
        notify_channels: 通知渠道列表；None 时用配置里可用的渠道。

    Returns:
        bool: 是否成功推送（无活动视为成功，无需推送）。
    """
    from app.config import settings
    from app.services.scheduler_service import SchedulerService

    summary = await generate_weekly_summary(days)
    if not summary:
        logger.info("Weekly report: no activity in last %d days", days)
        return True

    title = f"📊 竞品周报（最近 {days} 天）\n\n" + summary
    channels = notify_channels or []
    sent = False

    if ("feishu" in channels or not channels) and settings.feishu_webhook_url:
        await SchedulerService._send_feishu(settings.feishu_webhook_url, title)
        sent = True
    if ("dingtalk" in channels or not channels) and settings.dingtalk_webhook_url:
        await SchedulerService._send_dingtalk(settings.dingtalk_webhook_url, title)
        sent = True

    logger.info("Weekly report sent: %s", sent)
    return sent
