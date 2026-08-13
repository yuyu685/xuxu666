"""Schema 包 — 统一导出请求和响应 Pydantic 模型。"""

from app.schemas.request import (
    CompetitorInput,
    AnalyzeRequest,
    MonitorRequest,
)
from app.schemas.response import (
    AnalyzeResponse,
    TaskStatusResponse,
    ReportListItem,
    ReportListResponse,
    ReportDetailResponse,
    AnalysisResult,
    FeatureComparison,
    PricingAnalysis,
    SentimentAnalysis,
    SwotItem,
    DifferentiationOpportunity,
    ActionItem,
)

__all__ = [
    # Request
    "CompetitorInput",
    "AnalyzeRequest",
    "MonitorRequest",
    # Response — API
    "AnalyzeResponse",
    "TaskStatusResponse",
    "ReportListItem",
    "ReportListResponse",
    "ReportDetailResponse",
    # Response — 结构化分析结果
    "AnalysisResult",
    "FeatureComparison",
    "PricingAnalysis",
    "SentimentAnalysis",
    "SwotItem",
    "DifferentiationOpportunity",
    "ActionItem",
]
