"""响应 Schema — API 出参及结构化分析结果。

包含 6 个分析维度的 Pydantic 模型，用于 LangChain PydanticOutputParser 校验。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


# =============================================================================
# API 响应
# =============================================================================


class AnalyzeResponse(BaseModel):
    """POST /api/v1/analyze 的即时响应。"""

    task_id: str = Field(..., description="分析任务 ID (UUID)")
    status: str = Field(default="pending", description="任务初始状态")
    report_id: str | None = Field(
        default=None,
        description="R4.1 缓存命中时，直接指向已有报告",
    )


class TaskStatusResponse(BaseModel):
    """GET /api/v1/analyze/{task_id} 的响应。"""

    status: str = Field(..., description="pending | running | completed | failed")
    progress: float = Field(default=0.0, ge=0.0, le=100.0, description="进度百分比")
    stage_message: str = Field(default="", description="当前阶段描述")
    report_id: str | None = Field(default=None, description="完成后的报告 ID")
    error: str | None = Field(default=None, description="失败时的错误信息")


class ReportListItem(BaseModel):
    """报告列表项（简要信息）。"""

    id: str
    title: str
    created_at: datetime
    model_config = {"from_attributes": True}


class ReportListResponse(BaseModel):
    """报告分页列表。"""

    items: list[ReportListItem]
    total: int
    page: int = 1
    page_size: int = 20


class ReportDetailResponse(BaseModel):
    """报告详情（含 Markdown 内容和结构化数据）。"""

    id: str
    task_id: str | None
    title: str
    content: str = Field(..., description="Markdown 格式完整报告")
    structured_data: dict = Field(default_factory=dict, description="结构化分析 JSON")
    pdf_url: str | None = Field(default=None, description="PDF 下载链接")
    created_at: datetime
    model_config = {"from_attributes": True}


# =============================================================================
# 结构化分析结果（PydanticOutputParser 校验目标）
# =============================================================================


class FeatureComparison(BaseModel):
    """产品功能对比 — 单个功能维度的横向比较。"""

    feature: str = Field(..., description="功能名称")
    description: str = Field(default="", description="功能说明")
    our_product: str = Field(default="—", description="我方产品该功能状态")
    competitors: dict[str, str] = Field(
        default_factory=dict,
        description="各竞品该功能状态，key=竞品名, value=状态描述",
    )


class PricingPlan(BaseModel):
    """单个定价方案。"""

    name: str = Field(..., description="方案名称（如 Free / Pro / Enterprise）")
    price: str = Field(..., description="价格描述（如 $10/月/用户）")
    features: list[str] = Field(default_factory=list, description="该方案包含的核心功能")


class PricingAnalysis(BaseModel):
    """定价策略分析 — 单个竞品的定价信息。"""

    competitor_name: str = Field(..., description="竞品名称")
    plans: list[PricingPlan] = Field(default_factory=list, description="定价方案列表")
    summary: str = Field(default="", description="定价策略总结")


class SentimentAnalysis(BaseModel):
    """用户口碑情感分析。"""

    competitor_name: str = Field(..., description="竞品名称")
    positive_pct: float = Field(default=0.0, ge=0.0, le=100.0, description="正面评价占比 (%)")
    neutral_pct: float = Field(default=0.0, ge=0.0, le=100.0, description="中性评价占比 (%)")
    negative_pct: float = Field(default=0.0, ge=0.0, le=100.0, description="负面评价占比 (%)")
    key_pain_points: list[str] = Field(
        default_factory=list,
        description="用户提及最多的关键痛点 (Top 5)",
    )
    sample_reviews: list[str] = Field(
        default_factory=list,
        description="代表性用户评价原文摘录",
    )


class SwotItem(BaseModel):
    """单个竞品的 SWOT 分析。"""

    competitor_name: str = Field(..., description="竞品名称")
    strengths: list[str] = Field(default_factory=list, description="优势")
    weaknesses: list[str] = Field(default_factory=list, description="劣势")
    opportunities: list[str] = Field(default_factory=list, description="机会")
    threats: list[str] = Field(default_factory=list, description="威胁")


class DifferentiationOpportunity(BaseModel):
    """差异化机会识别。"""

    area: str = Field(..., description="差异化领域（如 AI 能力、移动端体验）")
    description: str = Field(..., description="机会描述")
    feasibility: str = Field(default="中", description="可行性: 高 / 中 / 低")
    impact: str = Field(default="中", description="预期影响: 高 / 中 / 低")


class ActionItem(BaseModel):
    """行动建议（按优先级排序）。"""

    priority: int = Field(..., ge=1, description="优先级序号，1 为最高")
    action: str = Field(..., description="建议采取的行动")
    rationale: str = Field(default="", description="行动依据")
    effort: str = Field(default="中", description="预估投入: 高 / 中 / 低")
    impact: str = Field(default="中", description="预期效果: 高 / 中 / 低")


class AnalysisResult(BaseModel):
    """完整分析结果 — LangChain PydanticOutputParser 的目标 Schema。

    包含 6 个分析维度，由 analyzer_agent 产出并强校验。
    """

    overview: str = Field(default="", description="分析总览摘要 (200 字以内)")
    feature_comparison: list[FeatureComparison] = Field(
        default_factory=list, description="维度 1: 产品功能对比矩阵"
    )
    pricing_analysis: list[PricingAnalysis] = Field(
        default_factory=list, description="维度 2: 定价策略分析"
    )
    sentiment_analysis: list[SentimentAnalysis] = Field(
        default_factory=list, description="维度 3: 用户口碑情感分析"
    )
    swot_analysis: list[SwotItem] = Field(
        default_factory=list, description="维度 4: SWOT 分析（每竞品独立）"
    )
    differentiation_opportunities: list[DifferentiationOpportunity] = Field(
        default_factory=list, description="维度 5: 差异化机会识别"
    )
    action_items: list[ActionItem] = Field(
        default_factory=list, description="维度 6: 行动建议（按优先级排序）"
    )
    data_sources: list[str] = Field(
        default_factory=list, description="数据来源 URL 列表（附录）"
    )
