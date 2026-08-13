"""AnalyzerAgent 单元测试。

覆盖: 分析执行、PydanticOutputParser 校验、行业知识检索、多轮追问。
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.analyzer_agent import AnalyzerAgent
from app.schemas.response import AnalysisResult


class TestAnalyzerAgentInit:
    """测试初始化。"""

    def test_default_output_parser(self, mock_llm):
        """未指定 output_parser 时使用 AnalysisResult Schema。"""
        agent = AnalyzerAgent(llm=mock_llm)
        assert agent.output_parser is not None
        assert agent.output_parser.pydantic_object == AnalysisResult


class TestAnalysisExecution:
    """测试分析执行。"""

    @pytest.mark.asyncio
    async def test_analyze_with_valid_output(self, mock_llm, sample_collected_data):
        """使用有效 JSON 输出的 mock LLM 测试分析流程。"""
        from tests.conftest import SAMPLE_ANALYSIS_JSON

        mock_llm.response_text = SAMPLE_ANALYSIS_JSON

        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(return_value={
            "messages": [MagicMock(content=SAMPLE_ANALYSIS_JSON, type="ai")],
        })

        with patch("app.agents.analyzer_agent.create_react_agent", return_value=mock_agent):
            with patch.object(AnalyzerAgent, "_retrieve_industry_context", new_callable=AsyncMock, return_value="(Mock 行业背景知识)"):
                agent = AnalyzerAgent(llm=mock_llm)
                result = await agent.analyze(
                    collected_data=sample_collected_data,
                    focus="产品功能与定价对比",
                )

        assert isinstance(result, AnalysisResult)
        assert result.overview != ""
        assert len(result.feature_comparison) >= 2
        assert len(result.pricing_analysis) >= 1
        assert len(result.action_items) >= 1
        # 验证优先级排序
        priorities = [a.priority for a in result.action_items]
        assert priorities == sorted(priorities)

    @pytest.mark.asyncio
    async def test_analyze_handles_parsing_error(self, mock_llm):
        """LLM 返回无法解析的内容时，返回带错误信息的 AnalysisResult。"""
        mock_llm.response_text = "This is not valid JSON at all."

        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(return_value={
            "messages": [MagicMock(content="This is not valid JSON at all.", type="ai")],
        })

        with patch("app.agents.analyzer_agent.create_react_agent", return_value=mock_agent):
            with patch.object(AnalyzerAgent, "_retrieve_industry_context", new_callable=AsyncMock, return_value=""):
                agent = AnalyzerAgent(llm=mock_llm)
                result = await agent.analyze(
                    collected_data={"Test": {}},
                    focus="测试",
                )

        # 即使解析失败也返回 AnalysisResult（不抛异常）
        assert isinstance(result, AnalysisResult)
        assert "错误" in result.overview or "error" in result.overview.lower()


class TestIndustryContextRetrieval:
    """测试行业知识检索。"""

    @pytest.mark.asyncio
    async def test_retrieve_context_with_results(self, mock_llm):
        """向量库有结果时返回格式化文本。"""
        mock_results = [
            {"payload": {"title": "SaaS 报告 2024", "content": "SaaS market growing at 18% CAGR"}},
        ]

        with patch(
            "app.services.vector_store_service.VectorStoreService.search",
            new_callable=AsyncMock,
            return_value=mock_results,
        ):
            agent = AnalyzerAgent(llm=mock_llm)
            context = await agent._retrieve_industry_context(
                focus="SaaS",
                competitor_names=["Notion"],
            )

        assert "SaaS" in context or "SaaS" in context or len(context) > 0

    @pytest.mark.asyncio
    async def test_retrieve_context_empty(self, mock_llm):
        """向量库无结果时返回占位文本。"""
        with patch(
            "app.services.vector_store_service.VectorStoreService.search",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = AnalyzerAgent(llm=mock_llm)
            context = await agent._retrieve_industry_context(
                focus="未知行业",
                competitor_names=["UnknownProduct"],
            )

        assert "无相关" in context


class TestFollowUp:
    """测试多轮追问。"""

    @pytest.mark.asyncio
    async def test_follow_up_returns_response(self, mock_llm):
        """追问返回非空回复。"""
        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(return_value={
            "messages": [MagicMock(content="根据历史分析，Notion 在 AI 方面...", type="ai")],
        })

        with patch("app.agents.analyzer_agent.create_react_agent", return_value=mock_agent):
            agent = AnalyzerAgent(llm=mock_llm)
            response = await agent.follow_up(
                question="Notion 的 AI 能力如何影响市场格局？",
                thread_id="test-thread-123",
            )

        assert "Notion" in response or len(response) > 0


class TestAnalysisResultSchema:
    """验证 AnalysisResult 的 Pydantic Schema 完整性。"""

    def test_schema_fields_match_spec(self):
        """确保 6 个分析维度字段都在 Schema 中。"""
        fields = AnalysisResult.model_fields
        required_dims = [
            "overview",
            "feature_comparison",
            "pricing_analysis",
            "sentiment_analysis",
            "swot_analysis",
            "differentiation_opportunities",
            "action_items",
            "data_sources",
        ]
        for dim in required_dims:
            assert dim in fields, f"缺少字段: {dim}"

    def test_schema_from_json(self):
        """验证 AnalysisResult 可以从 conftest 的 SAMPLE_ANALYSIS_JSON 构造。"""
        from tests.conftest import SAMPLE_ANALYSIS_JSON

        data = json.loads(SAMPLE_ANALYSIS_JSON)
        result = AnalysisResult(**data)
        assert result.overview
        assert len(result.feature_comparison) == 3
        assert len(result.swot_analysis) == 2
        assert result.action_items[0].priority == 1
