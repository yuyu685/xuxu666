"""分析报告模型 — 存储生成的结构化报告和 Markdown 内容。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Report(Base):
    """分析报告。

    每行代表一次竞品分析的最终输出，包含 Markdown 文本和结构化 JSON 数据。
    """

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analysis_tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="关联的分析任务 ID",
    )
    title: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        comment="报告标题",
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        comment="Markdown 格式的完整报告内容",
    )
    structured_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="通过 PydanticOutputParser 校验后的结构化分析结果 JSON",
    )
    pdf_path: Mapped[str | None] = mapped_column(
        String(1024),
        nullable=True,
        comment="导出的 PDF 文件路径",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="报告生成时间",
    )

    # 关系（可选，便于 ORM 级联查询）
    task: Mapped["AnalysisTask | None"] = relationship(  # noqa: F821
        "AnalysisTask",
        backref="report",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Report(id={self.id}, title={self.title!r})>"
