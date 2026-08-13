"""分析任务模型 — 记录每次竞品分析的生命周期。"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TaskStatus(str, enum.Enum):
    """分析任务状态枚举。"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisTask(Base):
    """分析任务。

    每个任务对应一次用户触发的竞品分析请求。记录状态、进度、使用的模型及结果引用。
    """

    __tablename__ = "analysis_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    status: Mapped[TaskStatus] = mapped_column(
        String(32),
        nullable=False,
        default=TaskStatus.PENDING,
        index=True,
        comment="任务状态: pending / running / completed / failed",
    )
    focus: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        default="",
        comment="用户指定的分析重点（如定价策略、功能对比等）",
    )
    model_name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="gpt-4o",
        comment="本次分析使用的 LLM 模型",
    )
    competitors: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="竞品列表 [{\"name\": \"...\", \"url\": \"...\"}]",
    )
    progress: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        comment="进度百分比 0.0 ~ 100.0",
    )
    stage_message: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        default="",
        comment="当前阶段描述，如「正在采集 Notion 数据...」",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="失败时的错误信息",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="任务创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="最后更新时间",
    )

    def __repr__(self) -> str:
        return f"<AnalysisTask(id={self.id}, status={self.status.value!r})>"
