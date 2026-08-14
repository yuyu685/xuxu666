"""竞品分析接口 — 触发分析任务并查询进度。

POST /api/v1/analyze       — 触发新的竞品分析
GET  /api/v1/analyze/{id}  — 查询任务状态和结果
"""

from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.analysis_task import AnalysisTask, TaskStatus
from app.schemas.request import AnalyzeRequest
from app.schemas.response import AnalyzeResponse, TaskStatusResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/analyze", response_model=AnalyzeResponse, status_code=201)
async def trigger_analysis(
    body: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> AnalyzeResponse:
    """触发一次竞品分析任务。

    接收竞品列表和分析参数，创建后台任务并立即返回 task_id。
    通过 GET /api/v1/analyze/{task_id} 轮询进度。

    Args:
        body: 分析请求体（竞品列表、分析重点、模型选择）。
        background_tasks: FastAPI 后台任务管理器。
        db: 数据库会话。

    Returns:
        AnalyzeResponse: {task_id, status}。
    """
    # R4.1 结果缓存：相同竞品集合在缓存期内重复触发时复用已有报告
    from app.services.analysis_cache import find_cached_report

    cached = await find_cached_report(
        [c.model_dump() for c in body.competitors], body.focus
    )
    if cached:
        logger.info(
            "Analysis cache hit for competitors=%s, reusing report=%s",
            [c.name for c in body.competitors],
            cached["report_id"],
        )
        return AnalyzeResponse(
            task_id=cached["task_id"] or cached["report_id"],
            status="cached",
            report_id=cached["report_id"],
        )

    # 创建任务记录
    task = AnalysisTask(
        id=uuid4(),
        status=TaskStatus.PENDING,
        focus=body.focus,
        model_name=body.model,
        competitors=[c.model_dump() for c in body.competitors],
        progress=0.0,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    task_id = str(task.id)
    logger.info("Analysis task created: %s (competitors=%d, model=%s)",
                 task_id, len(body.competitors), body.model)

    # 后台执行分析（不阻塞 HTTP 响应）
    background_tasks.add_task(
        _execute_analysis,
        task_id=task_id,
        competitors=[c.model_dump() for c in body.competitors],
        focus=body.focus,
        model_name=body.model,
    )

    return AnalyzeResponse(task_id=task_id, status="pending")


@router.get("/analyze/tasks")
async def list_analysis_tasks(
    status: str | None = Query(default=None, description="按状态过滤: pending / running / completed / failed"),
    limit: int = Query(default=20, ge=1, le=100, description="返回数量上限"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """列出分析任务（按创建时间倒序）。

    供 UI 在页面刷新后恢复进行中的任务、展示失败任务及错误原因。
    注意：此路由必须在 /analyze/{task_id} 之前注册，避免 task_id 参数把 "tasks" 当作 UUID。

    Args:
        status: 可选，按任务状态过滤。
        limit: 返回数量上限。
        db: 数据库会话。

    Returns:
        dict: {"items": [...], "count": N}

    Raises:
        HTTPException 400: 状态值非法。
    """
    from sqlalchemy import select as sql_select

    valid_statuses = ("pending", "running", "completed", "failed")
    if status is not None and status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"无效的状态: {status}（可选: {', '.join(valid_statuses)}）",
        )

    stmt = (
        sql_select(AnalysisTask)
        .order_by(AnalysisTask.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = (
            sql_select(AnalysisTask)
            .where(AnalysisTask.status == status)
            .order_by(AnalysisTask.created_at.desc())
            .limit(limit)
        )

    result = await db.execute(stmt)
    tasks = result.scalars().all()

    # 批量查询已完成任务的报告 ID（避免 N+1）
    report_ids: dict[str, str] = {}
    completed_ids = [t.id for t in tasks if t.status == TaskStatus.COMPLETED]
    if completed_ids:
        from app.models.report import Report

        rpt_result = await db.execute(
            sql_select(Report).where(Report.task_id.in_(completed_ids))
        )
        for rpt in rpt_result.scalars():
            report_ids[str(rpt.task_id)] = str(rpt.id)

    items = []
    for t in tasks:
        status_value = t.status.value if hasattr(t.status, "value") else str(t.status)
        items.append({
            "id": str(t.id),
            "status": status_value,
            "progress": t.progress,
            "stage_message": t.stage_message or "",
            "model_name": t.model_name,
            "competitors": [c.get("name", "") for c in (t.competitors or [])],
            "error_message": t.error_message,
            "report_id": report_ids.get(str(t.id)),
            "created_at": t.created_at.isoformat() if t.created_at else None,
        })

    return {"items": items, "count": len(items)}


@router.delete("/analyze/tasks/failed")
async def clear_failed_tasks(
    db: AsyncSession = Depends(get_db),
) -> dict:
    """清空所有失败任务记录（UI「最近失败的任务」清空按钮）。

    Returns:
        dict: {"deleted": N}
    """
    from sqlalchemy import delete as sql_delete

    result = await db.execute(
        sql_delete(AnalysisTask).where(AnalysisTask.status == TaskStatus.FAILED)
    )
    await db.commit()
    logger.info("Cleared %d failed tasks", result.rowcount)
    return {"deleted": result.rowcount}


@router.get("/analyze/{task_id}", response_model=TaskStatusResponse)
async def get_analysis_status(
    task_id: str,
    db: AsyncSession = Depends(get_db),
) -> TaskStatusResponse:
    """查询分析任务的状态和结果。

    Args:
        task_id: 任务 UUID。
        db: 数据库会话。

    Returns:
        TaskStatusResponse: {status, progress, report_id, error}。

    Raises:
        HTTPException 404: 任务不存在。
    """
    from uuid import UUID

    from sqlalchemy import select

    try:
        uid = UUID(task_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效的 task_id 格式")

    stmt = select(AnalysisTask).where(AnalysisTask.id == uid)
    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 查询关联的报告（直接查表，避免 relationship 因 FK 为 None 而查不到）
    report_id = None
    if task.status == TaskStatus.COMPLETED:
        from app.models.report import Report
        from sqlalchemy import select as sql_select
        rpt_stmt = sql_select(Report).where(Report.task_id == uid).order_by(Report.created_at.desc()).limit(1)
        rpt_result = await db.execute(rpt_stmt)
        rpt = rpt_result.scalar_one_or_none()
        if rpt:
            report_id = str(rpt.id)

    # SQLAlchemy 可能返回枚举值或字符串，兼容处理
    status_value = task.status.value if hasattr(task.status, "value") else str(task.status)

    return TaskStatusResponse(
        status=status_value,
        progress=task.progress,
        stage_message=task.stage_message or "",
        report_id=report_id,
        error=task.error_message,
    )


# ---------------------------------------------------------------------------
# 后台执行函数
# ---------------------------------------------------------------------------


async def _execute_analysis(
    task_id: str,
    competitors: list[dict[str, str]],
    focus: str,
    model_name: str,
) -> None:
    """后台执行完整分析流程（由 BackgroundTasks 触发）。

    Args:
        task_id: 任务 UUID。
        competitors: 竞品列表。
        focus: 分析重点。
        model_name: LLM 模型名称。
    """
    import traceback
    from uuid import UUID

    from app.agents.orchestrator import CompetitorAnalysisOrchestrator
    from app.database import async_session_factory
    from app.models.analysis_task import TaskStatus
    from sqlalchemy import select

    async with async_session_factory() as session:
        try:
            # 标记任务为 running
            stmt = select(AnalysisTask).where(AnalysisTask.id == UUID(task_id))
            result = await session.execute(stmt)
            task = result.scalar_one_or_none()
            if task is None:
                return
            task.status = TaskStatus.RUNNING
            task.progress = 5.0
            await session.commit()

            # 进度回调：实时更新数据库中的进度和阶段描述
            async def update_progress(progress: float, message: str) -> None:
                from app.database import async_session_factory as asf

                async with asf() as psession:
                    from sqlalchemy import select as s_select

                    pstmt = s_select(AnalysisTask).where(AnalysisTask.id == UUID(task_id))
                    presult = await psession.execute(pstmt)
                    ptask = presult.scalar_one_or_none()
                    if ptask:
                        ptask.progress = progress
                        ptask.stage_message = message
                        await psession.commit()

            # 执行编排（传入 API 的 task_id 保持一致性）
            orchestrator = CompetitorAnalysisOrchestrator()
            final_state = await orchestrator.run(
                competitors=competitors,
                focus=focus,
                model_name=model_name,
                task_id=task_id,
                progress_callback=update_progress,
            )

            # 更新任务状态
            status_str = final_state.get("status", "failed")
            task.status = TaskStatus(status_str) if status_str in (
                "pending", "running", "completed", "failed"
            ) else TaskStatus.FAILED
            task.progress = final_state.get("progress", 100.0)
            task.error_message = final_state.get("error_message")
            await session.commit()

            logger.info("Analysis task %s completed: %s", task_id, status_str)

        except Exception as exc:
            logger.error("Analysis task %s failed: %s\n%s", task_id, exc, traceback.format_exc())
            try:
                stmt = select(AnalysisTask).where(AnalysisTask.id == UUID(task_id))
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task:
                    task.status = TaskStatus.FAILED
                    task.error_message = str(exc)
                    await session.commit()
            except Exception as db_exc:
                logger.error("Failed to update task status: %s", db_exc)
