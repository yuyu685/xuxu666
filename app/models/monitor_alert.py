"""监控警报模型 — 存储定时监控检测到的竞品变化。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MonitorAlert(Base):
    """监控警报。

    每次定时监控检测到竞品变化（价格/新功能/舆情/融资）时写入一条记录。
    """

    __tablename__ = "monitor_alerts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    job_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="监控任务 ID",
    )
    competitor_name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        comment="发生变化的竞品名称",
    )
    change_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="变化类型: price_change / new_feature / sentiment_shift / funding_event",
    )
    detail: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="变化详情描述",
    )
    severity: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="medium",
        comment="严重程度: high / medium / low",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="检测时间",
    )

    def __repr__(self) -> str:
        return f"<MonitorAlert(id={self.id}, type={self.change_type!r}, competitor={self.competitor_name!r})>"
