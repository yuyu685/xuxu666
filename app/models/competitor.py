"""竞品数据模型 — 存储采集到的原始数据和元信息。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Competitor(Base):
    """竞品信息。

    每行代表一个被采集的竞品，raw_data 存储 Firecrawl / Tavily 返回的原始 JSON。
    """

    __tablename__ = "competitors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        index=True,
        comment="竞品名称",
    )
    url: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        comment="竞品官网或主要页面 URL",
    )
    raw_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="采集到的原始数据 (Firecrawl / Tavily / App Store 返回内容)",
    )
    vector_id: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="Qdrant 中对应的向量 ID，用于 RAG 检索",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="最后更新时间",
    )

    def __repr__(self) -> str:
        return f"<Competitor(id={self.id}, name={self.name!r})>"
