"""ORM 模型包 — 统一导出所有模型以便 Alembic 自动发现。"""

from app.models.competitor import Competitor
from app.models.analysis_task import AnalysisTask, TaskStatus
from app.models.report import Report
from app.models.monitor_alert import MonitorAlert

__all__ = [
    "Competitor",
    "AnalysisTask",
    "TaskStatus",
    "Report",
    "MonitorAlert",
]
