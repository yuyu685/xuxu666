"""Celery 异步任务 — 分析任务与监控任务的真正执行入口。

worker 启动: celery -A app.services.celery_app worker --loglevel=info

任务职责:
- run_analysis_task: 一次性竞品分析（监控触发时投递）
- run_monitor_task: 完整监控一轮（采集 + 分析 + 变化检测 + 快照落库 + 通知）
"""

from __future__ import annotations

import asyncio
import logging

from app.services.celery_app import app

logger = logging.getLogger(__name__)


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
        competitors: 竞品列表 [{"name": "...", "url": "..."}]。
        focus: 分析重点。
        model_name: LLM 模型。
        task_id: 关联的任务 UUID（可选，为空则自动生成）。

    Returns:
        dict: 分析结果摘要。
    """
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


@app.task(name="run_monitor_task", bind=True)
def run_monitor_task(self, config: dict) -> dict:
    """执行一轮完整的定时监控（在 worker 进程中）。

    与调度器进程解耦：调度器只负责按时投递，真正的
    采集 → 分析 → 变化检测 → 快照落库 → 通知 全部在 worker 完成。
    历史快照直接从数据库读取，避免跨进程共享内存状态。

    Args:
        config: MonitorConfig.model_dump() 序列化后的配置。

    Returns:
        dict: 本轮执行摘要。
    """
    async def _run() -> dict:
        from app.agents.orchestrator import CompetitorAnalysisOrchestrator
        from app.services.scheduler_service import MonitorConfig, SchedulerService

        cfg = MonitorConfig(**config)
        logger.info("Monitor %s executing (job=%s)", cfg.job_id, cfg.schedule_cron)

        orchestrator = CompetitorAnalysisOrchestrator()
        result = await orchestrator.run(
            competitors=cfg.competitors,
            focus=cfg.focus,
            model_name=cfg.model_name,
        )

        if result.get("status") != "completed":
            logger.warning("Monitor %s: collection incomplete", cfg.job_id)
            return {"job_id": cfg.job_id, "status": "incomplete"}

        # 变化检测：以数据库中的历史快照为基线
        current_data = result.get("collected_data", {})
        previous_data = await SchedulerService._load_snapshot(cfg.job_id)

        changes = SchedulerService._detect_changes(current_data, previous_data)

        if changes:
            # R2.1：用轻量 LLM 生成"影响判断 + 建议动作"，随通知推送
            from app.services.change_advice import generate_change_advice

            advice = await generate_change_advice(changes, cfg.focus)

            await SchedulerService._save_alerts(cfg.job_id, changes)
            await SchedulerService._send_notifications(
                config=cfg,
                changes=changes,
                job_id=cfg.job_id,
                advice=advice,
            )
            logger.info("Monitor %s: %d change(s) detected & notified", cfg.job_id, len(changes))
        else:
            logger.info("Monitor %s: no significant changes", cfg.job_id)

        # 更新基线快照
        await SchedulerService._update_snapshot(cfg.job_id, current_data)

        return {
            "job_id": cfg.job_id,
            "status": "completed",
            "changes": len(changes),
            "report_id": result.get("report_id"),
        }

    return asyncio.run(_run())
