"""监控任务模型 — 持久化定时监控配置与历史快照。

解决两个问题:
1. APScheduler 默认内存 JobStore 导致容器重启后监控任务丢失
2. 变化检测依赖的历史快照只在内存中，重启后首轮检测静默失效
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.database import Base


class MonitorJob(Base):
    """定时监控任务。

    由 POST /api/v1/monitor 创建，应用启动时批量加载并重新注册到调度器。
    last_snapshot 保存上一轮采集结果，供变化检测做前后对比。
    """

    __tablename__ = "monitor_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="监控任务 ID（与 APScheduler job_id 一致）",
    )
    competitors: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        comment='竞品列表 [{"name": "...", "url": "..."}]',
    )
    schedule_cron: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="Cron 表达式，如 0 9 * * 1",
    )
    notify_channels: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment='通知渠道 ["feishu", "dingtalk"]',
    )
    focus: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="变化监控",
        comment="分析重点",
    )
    model_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default=lambda: settings.llm_primary_model,
        comment="监控任务使用的 LLM 模型",
    )
    # R2.2 频率分层：高价值竞品可配更高频率
    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="normal",
        comment="竞品重要度: high / normal",
    )
    last_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="上一轮采集结果快照 {竞品名: 采集数据}，用于变化对比",
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最近一次执行时间",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="创建时间",
    )

    def __repr__(self) -> str:
        return f"<MonitorJob(id={self.id}, cron={self.schedule_cron!r}, competitors={len(self.competitors or [])})>"
