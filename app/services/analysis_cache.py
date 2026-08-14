"""分析结果缓存（R4.1）— 相同竞品集合在缓存期内重复触发时复用已有报告。

竞品分析每次触发都消耗 LLM + 采集成本。短时间内反复分析同一组竞品
往往得到接近的结果。在缓存期内命中时，直接返回已有报告，跳过完整分析。

缓存键：竞品名称集合（排序后）+ 分析重点；缓存期由 config 配置。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


def cache_key(competitors: list[dict[str, str]], focus: str) -> str:
    """计算缓存键：排序后的竞品名 + 分析重点。"""
    names = sorted(c["name"] for c in competitors)
    return f"{'|'.join(names)}|{focus.strip()}" if focus.strip() else "|".join(names)


def _report_competitor_names(structured: dict[str, Any]) -> list[str]:
    """从报告结构化数据中提取竞品名集合。"""
    pricing = structured.get("pricing_analysis") or []
    return sorted(p.get("competitor_name") for p in pricing if p.get("competitor_name"))


def _to_naive_utc(dt: datetime | None) -> datetime | None:
    """统一时间比较基准：aware → naive UTC；naive 保持不变。

    asyncpg 读取 timezone=True 列返回 naive UTC，而 Python 层 cutoff 是 aware，
    直接比较会抛 TypeError。统一为 naive UTC 后即可安全比较。
    """
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


async def find_cached_report(
    competitors: list[dict[str, str]],
    focus: str,
) -> dict[str, Any] | None:
    """查找缓存期内对相同竞品集合的分析报告。

    Args:
        competitors: 请求的竞品列表。
        focus: 分析重点。

    Returns:
        dict | None: 命中的报告信息 {report_id, task_id, created_at}；未命中返回 None。
    """
    from app.database import async_session_factory
    from app.models.report import Report
    from sqlalchemy import desc, select

    target = sorted(c["name"] for c in competitors)
    ttl_hours = settings.analysis_cache_hours
    if ttl_hours <= 0:
        return None
    cutoff = _to_naive_utc(datetime.now(timezone.utc) - timedelta(hours=ttl_hours))

    try:
        async with async_session_factory() as session:
            result = await session.execute(
                select(Report)
                .where(Report.created_at >= cutoff)
                .order_by(desc(Report.created_at))
                .limit(50)
            )
            reports = result.scalars().all()

        for r in reports:
            # 双保险：SQL 层 + Python 层都校验时效（报告按时间倒序，超时即 break）
            created = _to_naive_utc(r.created_at)
            if created is None or created < cutoff:
                break
            names = _report_competitor_names(r.structured_data or {})
            if names == target:
                logger.info("Analysis cache hit: competitors=%s, report=%s", target, r.id)
                return {
                    "report_id": str(r.id),
                    "task_id": str(r.task_id) if r.task_id else None,
                    "created_at": r.created_at.isoformat(),
                }
    except Exception as exc:
        logger.warning("Cache lookup failed (falling through to new analysis): %s", exc)

    return None
