"""报告生成 Agent — 将结构化分析结果渲染为 Markdown 报告并支持 PDF 导出。

- 将 AnalysisResult 渲染为专业 Markdown 格式
- 支持导出 PDF (weasyprint)
- 报告模板：封面 → 目录 → 执行摘要 → 详细分析 → 附录
- 自动生成图表描述文本（供后续可视化）
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel

from app.config import settings
from app.prompts.report_prompt import REPORT_MARKDOWN_TEMPLATE, REPORT_SYSTEM_PROMPT, REPORT_TASK_TEMPLATE
from app.schemas.response import (
    ActionItem,
    AnalysisResult,
    DifferentiationOpportunity,
    FeatureComparison,
    PricingAnalysis,
    SentimentAnalysis,
    SwotItem,
)

logger = logging.getLogger(__name__)

# 报告输出目录（容器内为 /app/reports，reports_data 数据卷）
REPORTS_DIR = Path(settings.reports_dir)


def _build_image_markdown(product_images: dict[str, list[str]]) -> str:
    """构建竞品图片的 Markdown 片段。

    Args:
        product_images: {竞品名: [图片URL列表]}。

    Returns:
        str: Markdown 格式的图片区域。
    """
    if not product_images:
        return ""
    lines = ["## 🏢 竞品产品图\n"]
    for name, urls in product_images.items():
        lines.append(f"### {name}\n")
        for url in urls[:2]:  # 每个竞品最多 2 张图
            lines.append(f"![{name}]({url})\n")
    return "\n".join(lines)


def _insert_image_section(content: str, image_md: str) -> str:
    """将「竞品产品图」章节插入正文开头(首个二级标题前),避免出现在封面(#标题)之前。

    Args:
        content: LLM/模板生成的报告 Markdown。
        image_md: 由 _build_image_markdown 生成的图片章节。

    Returns:
        str: 插入后的 Markdown。
    """
    m = re.search(r"\n## ", content)
    if m:
        return content[: m.start()] + "\n\n" + image_md + content[m.start():]
    return content + "\n\n" + image_md


class ReportAgent:
    """报告生成 Agent。

    负责将 AnalysisResult 转化为：
    1. Markdown 格式的专业分析报告
    2. 可选：PDF 文件（通过 weasyprint）

    Usage:
        agent = ReportAgent(llm=llm)
        report = await agent.generate(analysis_result=..., title="...")
        pdf_path = await agent.export_pdf(report_content=report)
    """

    def __init__(self, llm: BaseChatModel) -> None:
        """初始化报告生成 Agent。

        Args:
            llm: LangChain BaseChatModel 实例。
        """
        self.llm = llm
        os.makedirs(REPORTS_DIR, exist_ok=True)

    async def generate(
        self,
        analysis_result: AnalysisResult,
        title: str = "竞品分析报告",
        focus: str = "全方位分析",
        product_images: dict[str, list[str]] | None = None,
        data_quality: dict | None = None,
    ) -> str:
        """生成 Markdown 格式的完整分析报告。

        Args:
            analysis_result: 经 Pydantic 校验的结构化分析结果。
            title: 报告标题。
            focus: 分析重点描述。
            product_images: 可选，{竞品名: [图片URL列表]}，用于在报告中展示产品图片。
            data_quality: 可选，采集质量评估，用于在报告开头标注数据完整度。

        Returns:
            str: Markdown 格式的完整报告文本。
        """
        logger.info("Generating report: %s", title)

        analysis_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        quality_note = ""
        if data_quality:
            from app.services.data_quality import format_quality_note

            quality_note = format_quality_note(data_quality)

        try:
            content = await self._generate_with_llm(
                analysis_result=analysis_result,
                title=title,
                focus=focus,
                analysis_date=analysis_date,
                product_images=product_images,
            )
        except Exception as exc:
            logger.warning("LLM report generation failed (%s), falling back to template", exc)
            content = self._generate_from_template(
                analysis_result=analysis_result,
                title=title,
                focus=focus,
                analysis_date=analysis_date,
                product_images=product_images,
            )

        # 数据完整度标注放在报告最前（采集源受限时明确提示，避免误导）
        if quality_note:
            content = f"> {quality_note}\n\n---\n\n{content}"
        return content

    async def _generate_with_llm(
        self,
        analysis_result: AnalysisResult,
        title: str,
        focus: str,
        analysis_date: str,
        product_images: dict[str, list[str]] | None = None,
    ) -> str:
        """使用 LLM 生成报告。"""
        from langchain_core.messages import SystemMessage, HumanMessage

        # 提取竞品名称列表
        competitor_names = [
            p.competitor_name for p in analysis_result.pricing_analysis
        ] or list(
            {k for fc in analysis_result.feature_comparison for k in fc.competitors}
        )

        # 构建图片 Markdown
        image_md = _build_image_markdown(product_images) if product_images else ""

        task_content = REPORT_TASK_TEMPLATE.format(
            report_title=title,
            analysis_date=analysis_date,
            focus=focus,
            analysis_json=analysis_result.model_dump_json(indent=2, ensure_ascii=False),
            competitor_names=" / ".join(competitor_names) if competitor_names else "竞品",
            competitor_headers=" | ".join(f"竞品: {n}" for n in competitor_names) if competitor_names else "竞品",
        )

        messages = [
            SystemMessage(content=REPORT_SYSTEM_PROMPT),
            HumanMessage(content=task_content),
        ]

        response = await self.llm.ainvoke(messages)
        content = str(response.content)
        # 兜底：移除 LLM 偶尔照抄模板的说明行/占位符（主要靠 prompt 约束）
        content = self._strip_template_leak(content)
        if image_md:
            content = _insert_image_section(content, image_md)
        return content

    @staticmethod
    def _strip_template_leak(markdown: str) -> str:
        """移除报告中照抄任务模板的说明行与占位符（安全网）。

        Args:
            markdown: LLM 生成的原始报告。

        Returns:
            str: 清理后的报告。
        """
        lines = markdown.split("\n")
        kept: list[str] = []
        for line in lines:
            s = line.strip()
            # 1) 模板说明型块引用（如 "> 用 3-5 个要点概括..."）
            if re.match(r"^>\s*(用|关键|各竞品|每个竞品|列出|按优先级)", s):
                continue
            # 2) 编号/列表占位符（以 ... 结尾，如 "1. **核心发现 1**: ..."）
            if re.match(r"^(\d+\.|-)\s+.*:\s*\.\.\.\s*$", s):
                continue
            # 3) 模板内嵌说明（"**XX**: 用/各/为每个/按..."）
            if re.match(r"^\*\*[^*]+\*\*:\s*(用|各|为每个|按|将)", s):
                continue
            # 4) Priority 占位符（"**Priority {n}**: [行动标题]"）
            if re.match(r"^-?\s*\*\*Priority\s*\{?\w+\}?\*\*:\s*\[行动标题\]", s):
                continue
            kept.append(line)
        return "\n".join(kept)

    def _generate_from_template(
        self,
        analysis_result: AnalysisResult,
        title: str,
        focus: str,
        analysis_date: str,
        product_images: dict[str, list[str]] | None = None,
    ) -> str:
        """使用 Python 模板直接填充报告（不需要 LLM，更快更稳定）。"""
        image_md = _build_image_markdown(product_images) if product_images else ""
        content = REPORT_MARKDOWN_TEMPLATE.format(
            report_title=title,
            analysis_date=analysis_date,
            focus=focus,
            executive_summary=self._render_executive_summary(analysis_result),
            feature_table=self._render_feature_table(analysis_result),
            feature_insights=self._render_feature_insights(analysis_result),
            pricing_section=self._render_pricing_section(analysis_result),
            sentiment_section=self._render_sentiment_section(analysis_result),
            swot_section=self._render_swot_section(analysis_result),
            differentiation_section=self._render_differentiation_section(analysis_result),
            action_items_section=self._render_action_items(analysis_result),
            data_sources=self._render_data_sources(analysis_result),
            generation_time=analysis_date,
        )
        if image_md:
            content = _insert_image_section(content, image_md)
        return content

    async def export_pdf(self, markdown_content: str, filename: str | None = None) -> str:
        """将 Markdown 报告导出为 PDF。

        Args:
            markdown_content: Markdown 格式的报告内容。
            filename: 输出文件名（不含扩展名）。默认使用时间戳。

        Returns:
            str: 生成的 PDF 文件路径。

        Raises:
            ImportError: 如果 weasyprint 未安装。
        """
        try:
            import markdown as md_lib
            from weasyprint import HTML
        except ImportError as exc:
            raise ImportError(
                "PDF 导出需要 weasyprint 和 markdown 库。请运行: pip install weasyprint markdown"
            ) from exc

        fname = filename or f"report_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        pdf_path = REPORTS_DIR / f"{fname}.pdf"

        # 本地图片接口路径 → 相对文件路径（weasyprint 无法访问 HTTP 接口，
        # 通过 base_url=REPORTS_DIR 从文件系统加载）
        markdown_for_pdf = re.sub(
            r"/api/v1/reports/([0-9a-f-]+)/images/([\w.\-]+)",
            r"images/\1/\2",
            markdown_content,
        )

        # Markdown → HTML
        html_content = md_lib.markdown(
            markdown_for_pdf,
            extensions=["tables", "toc", "fenced_code", "codehilite"],
        )

        # HTML → PDF（内联样式）
        styled_html = f"""
        <html>
        <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 12pt; line-height: 1.8; max-width: 800px; margin: 0 auto; padding: 40px; }}
            h1 {{ font-size: 24pt; border-bottom: 3px solid #2563eb; padding-bottom: 12px; }}
            h2 {{ font-size: 18pt; margin-top: 36px; border-bottom: 1px solid #e5e7eb; }}
            h3 {{ font-size: 14pt; margin-top: 24px; }}
            table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
            th, td {{ border: 1px solid #d1d5db; padding: 8px 12px; text-align: left; }}
            th {{ background-color: #f3f4f6; font-weight: bold; }}
            blockquote {{ border-left: 4px solid #2563eb; padding-left: 16px; color: #4b5563; margin: 16px 0; }}
            code {{ background: #f3f4f6; padding: 2px 6px; border-radius: 4px; }}
            pre {{ background: #1f2937; color: #f9fafb; padding: 16px; border-radius: 8px; overflow-x: auto; }}
        </style>
        </head>
        <body>
        {html_content}
        </body>
        </html>
        """

        # WeasyPrint 渲染是 CPU 密集的同步操作，放到线程池执行，
        # 避免在 async 端点内阻塞整个事件循环（期间所有请求无响应）
        import asyncio

        def _write_pdf(html: str, path: str) -> None:
            HTML(string=html, base_url=str(REPORTS_DIR)).write_pdf(path)

        await asyncio.to_thread(_write_pdf, styled_html, str(pdf_path))
        logger.info("PDF exported: %s", pdf_path)
        return str(pdf_path)

    # -----------------------------------------------------------------------
    # 各章节渲染辅助方法
    # -----------------------------------------------------------------------

    @staticmethod
    def _render_executive_summary(result: AnalysisResult) -> str:
        if result.overview:
            return f"> {result.overview}"

        num_competitors = len(result.pricing_analysis)
        total_actions = len(result.action_items)
        top_actions = sorted(result.action_items, key=lambda x: x.priority)[:3]
        top_text = "; ".join(a.action for a in top_actions)

        return (
            f"> 本次分析了 **{num_competitors}** 个竞品，"
            f"共识别 **{len(result.differentiation_opportunities)}** 个差异化机会，"
            f"提出 **{total_actions}** 条行动建议。\n\n"
            f"> **最优先行动**: {top_text}"
        )

    @staticmethod
    def _render_feature_table(result: AnalysisResult) -> str:
        if not result.feature_comparison:
            return "*（无功能对比数据）*"

        features = result.feature_comparison
        competitors = list(features[0].competitors.keys()) if features else []

        lines = []
        header = "| 功能维度 | 我方产品 | " + " | ".join(competitors) + " |"
        sep = "|" + "|".join(["---"] * (2 + len(competitors))) + "|"
        lines.append(header)
        lines.append(sep)

        for fc in features:
            comp_vals = " | ".join(fc.competitors.get(c, "—") for c in competitors)
            lines.append(f"| {fc.feature} | {fc.our_product} | {comp_vals} |")

        return "\n".join(lines)

    @staticmethod
    def _render_feature_insights(result: AnalysisResult) -> str:
        if not result.feature_comparison:
            return "暂无功能对比数据。"
        total = len(result.feature_comparison)
        supported = sum(1 for fc in result.feature_comparison if fc.our_product == "✅")
        return (
            f"在 {total} 个核心功能维度中，我方产品已覆盖 **{supported}** 项"
            f"（覆盖率 {supported / total * 100:.0f}%）。"
        )

    @staticmethod
    def _render_pricing_section(result: AnalysisResult) -> str:
        if not result.pricing_analysis:
            return "*（无定价数据）*"

        sections = []
        for pa in result.pricing_analysis:
            lines = [f"### {pa.competitor_name}"]
            if pa.summary:
                lines.append(f"> {pa.summary}")
            if pa.plans:
                lines.append("| 套餐 | 价格 | 主要功能 |")
                lines.append("|------|------|----------|")
                for plan in pa.plans:
                    features_str = ", ".join(plan.features[:5])
                    lines.append(f"| {plan.name} | {plan.price} | {features_str} |")
            sections.append("\n".join(lines))
        return "\n\n".join(sections)

    @staticmethod
    def _render_sentiment_section(result: AnalysisResult) -> str:
        if not result.sentiment_analysis:
            return "*（无用户口碑数据）*"

        sections = []
        for sa in result.sentiment_analysis:
            sections.append(
                f"### {sa.competitor_name}\n\n"
                f"| 正面 | 中性 | 负面 |\n"
                f"|------|------|------|\n"
                f"| {sa.positive_pct:.0f}% | {sa.neutral_pct:.0f}% | {sa.negative_pct:.0f}% |\n\n"
                f"**关键痛点**:\n" +
                "\n".join(f"- {p}" for p in sa.key_pain_points) +
                "\n\n**代表评价**:\n" +
                "\n".join(f"> \"{r}\"" for r in sa.sample_reviews)
            )
        return "\n\n".join(sections)

    @staticmethod
    def _render_swot_section(result: AnalysisResult) -> str:
        if not result.swot_analysis:
            return "*（无 SWOT 数据）*"

        sections = []
        for sw in result.swot_analysis:
            sections.append(
                f"### {sw.competitor_name}\n\n"
                f"|  |  |\n|------|------|\n"
                f"| **💪 优势 (S)** | **😰 劣势 (W)** |\n"
                f"| " + "<br>".join(f"- {s}" for s in sw.strengths) + " | " + "<br>".join(f"- {w}" for w in sw.weaknesses) + " |\n"
                f"| **🚀 机会 (O)** | **⚠️ 威胁 (T)** |\n"
                f"| " + "<br>".join(f"- {o}" for o in sw.opportunities) + " | " + "<br>".join(f"- {t}" for t in sw.threats) + " |"
            )
        return "\n\n".join(sections)

    @staticmethod
    def _render_differentiation_section(result: AnalysisResult) -> str:
        if not result.differentiation_opportunities:
            return "*（未识别到差异化机会）*"

        lines = [
            "| 机会领域 | 描述 | 可行性 | 预期影响 |",
            "|----------|------|--------|----------|",
        ]
        for do in result.differentiation_opportunities:
            lines.append(f"| {do.area} | {do.description} | {do.feasibility} | {do.impact} |")
        return "\n".join(lines)

    @staticmethod
    def _render_action_items(result: AnalysisResult) -> str:
        if not result.action_items:
            return "*（无行动建议）*"

        items = sorted(result.action_items, key=lambda x: x.priority)
        lines = []
        for a in items:
            lines.append(
                f"**Priority {a.priority}**: {a.action}\n\n"
                f"- 依据: {a.rationale}\n"
                f"- 预估投入: {a.effort} | 预期效果: {a.impact}\n"
            )
        return "\n".join(lines)

    @staticmethod
    def _render_data_sources(result: AnalysisResult) -> str:
        if not result.data_sources:
            return "*（未记录数据来源）*"
        return "\n".join(f"- [{url}]({url})" for url in result.data_sources)
