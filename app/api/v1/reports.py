"""报告查询接口 — 历史报告列表、详情、PDF 下载。

GET  /api/v1/reports           — 历史报告列表（分页）
GET  /api/v1/reports/{id}      — 报告详情（含 Markdown 内容）
GET  /api/v1/reports/{id}/pdf  — 下载 PDF 报告
"""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.report import Report
from app.schemas.response import ReportDetailResponse, ReportListItem, ReportListResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/reports", response_model=ReportListResponse)
async def list_reports(
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页条数"),
    competitor: str | None = Query(default=None, description="按竞品名过滤（R3.1 竞品档案）"),
    db: AsyncSession = Depends(get_db),
) -> ReportListResponse:
    """获取历史报告列表（按生成时间倒序，可选按竞品过滤）。

    Args:
        page: 页码，从 1 开始。
        page_size: 每页条数，默认 20。
        competitor: 可选，只返回包含该竞品的报告。
        db: 数据库会话。

    Returns:
        ReportListResponse: {items, total, page, page_size}
    """
    from sqlalchemy import String, cast, or_
    from sqlalchemy.dialects.postgresql import JSONB

    # 基础过滤条件
    filters = []
    if competitor:
        comp_like = f'%"{competitor}"%'
        filters.append(
            or_(
                cast(Report.structured_data, String).ilike(comp_like),
                Report.title.ilike(f"%{competitor}%"),
            )
        )

    # 查询总数
    count_stmt = select(func.count(Report.id))
    if filters:
        count_stmt = count_stmt.where(*filters)
    total_result = await db.execute(count_stmt)
    total = total_result.scalar() or 0

    # 分页查询
    offset = (page - 1) * page_size
    stmt = (
        select(Report)
        .order_by(Report.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    if filters:
        stmt = stmt.where(*filters)
    result = await db.execute(stmt)
    reports = result.scalars().all()

    items = [
        ReportListItem(
            id=str(r.id),
            title=r.title,
            created_at=r.created_at,
        )
        for r in reports
    ]

    return ReportListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/competitors")
async def list_competitors(
    db: AsyncSession = Depends(get_db),
) -> dict:
    """列出所有被分析过的竞品名（R3.1 竞品档案下拉用）。

    Returns:
        dict: {"competitors": [...], "count": N}
    """
    from sqlalchemy import text

    stmt = text(
        """
        SELECT DISTINCT
            jsonb_array_elements(structured_data->'pricing_analysis')->>'competitor_name' AS name
        FROM reports
        WHERE structured_data ? 'pricing_analysis'
        ORDER BY name
        """
    )
    result = await db.execute(stmt)
    names = [row[0] for row in result.all() if row[0]]
    return {"competitors": names, "count": len(names)}


@router.get("/reports/{report_id}", response_model=ReportDetailResponse)
async def get_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
) -> ReportDetailResponse:
    """获取报告详情（含完整 Markdown 内容和结构化数据）。

    Args:
        report_id: 报告 UUID。
        db: 数据库会话。

    Returns:
        ReportDetailResponse: 报告完整内容。

    Raises:
        HTTPException 404: 报告不存在。
    """
    try:
        uid = UUID(report_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效的 report_id 格式")

    stmt = select(Report).where(Report.id == uid)
    result = await db.execute(stmt)
    report = result.scalar_one_or_none()

    if report is None:
        raise HTTPException(status_code=404, detail="报告不存在")

    pdf_url = f"/api/v1/reports/{report_id}/pdf" if report.pdf_path else None

    return ReportDetailResponse(
        id=str(report.id),
        task_id=str(report.task_id) if report.task_id else None,
        title=report.title,
        content=report.content,
        structured_data=report.structured_data,
        pdf_url=pdf_url,
        created_at=report.created_at,
    )


@router.delete("/reports/{report_id}")
async def delete_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除指定报告。

    Args:
        report_id: 报告 UUID。
        db: 数据库会话。

    Returns:
        dict: {"deleted": true, "report_id": "..."}

    Raises:
        HTTPException 404: 报告不存在。
    """
    try:
        uid = UUID(report_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效的 report_id 格式")

    from sqlalchemy import delete as sql_delete

    stmt = sql_delete(Report).where(Report.id == uid)
    result = await db.execute(stmt)
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="报告不存在")

    logger.info("Report deleted: %s", report_id)
    return {"deleted": True, "report_id": report_id}


@router.get("/reports/{report_id}/pdf")
async def download_report_pdf(
    report_id: str,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """下载报告的 PDF 版本。

    如果 PDF 尚未生成，会实时生成并返回。

    Args:
        report_id: 报告 UUID。
        db: 数据库会话。

    Returns:
        FileResponse: PDF 文件。

    Raises:
        HTTPException 404: 报告不存在。
        HTTPException 503: PDF 生成失败。
    """
    try:
        uid = UUID(report_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效的 report_id 格式")

    stmt = select(Report).where(Report.id == uid)
    result = await db.execute(stmt)
    report = result.scalar_one_or_none()

    if report is None:
        raise HTTPException(status_code=404, detail="报告不存在")

    # 如果已有 PDF，直接返回
    if report.pdf_path:
        from pathlib import Path
        if Path(report.pdf_path).exists():
            return FileResponse(
                report.pdf_path,
                media_type="application/pdf",
                filename=f"{report.title}.pdf",
            )

    # 实时生成 PDF
    try:
        from app.services.llm_service import get_llm

        llm = get_llm("gpt-4o-mini")
        from app.agents.report_agent import ReportAgent

        agent = ReportAgent(llm=llm)
        pdf_path = await agent.export_pdf(
            markdown_content=report.content,
            filename=f"report_{report_id}",
        )

        # 更新数据库中的 pdf_path
        report.pdf_path = pdf_path
        await db.commit()

        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            filename=f"{report.title}.pdf",
        )

    except Exception as exc:
        logger.error("PDF generation failed for %s: %s", report_id, exc)
        raise HTTPException(status_code=503, detail=f"PDF 生成失败: {exc}")


@router.get("/reports/{report_id}/images/{filename}")
async def serve_report_image(report_id: str, filename: str) -> FileResponse:
    """提供报告本地化图片（图片下载自远程后存于本地 reports_data 卷）。

    Args:
        report_id: 报告 UUID。
        filename: 图片文件名。

    Returns:
        FileResponse: 图片文件。

    Raises:
        HTTPException 404: 图片不存在或路径非法。
    """
    from pathlib import Path

    # 路径穿越防护：只允许单层文件名
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="图片不存在")

    image_path = Path(settings.reports_dir) / "images" / report_id / filename
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")

    return FileResponse(image_path)
