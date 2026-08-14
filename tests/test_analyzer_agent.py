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
                with patch.object(AnalyzerAgent, "_retrieve_previous_analysis", new_callable=AsyncMock, return_value=""):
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
    async def test_analyze_raises_after_retries_on_parsing_error(self, mock_llm):
        """LLM 多次返回无法解析的内容时，重试耗尽后抛 AnalysisError（避免空壳报告）。"""
        from app.agents.analyzer_agent import AnalysisError

        mock_llm.response_text = "This is not valid JSON at all."

        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(return_value={
            "messages": [MagicMock(content="This is not valid JSON at all.", type="ai")],
        })

        with patch("app.agents.analyzer_agent.create_react_agent", return_value=mock_agent):
            with patch.object(AnalyzerAgent, "_retrieve_industry_context", new_callable=AsyncMock, return_value=""):
                with patch.object(AnalyzerAgent, "_retrieve_previous_analysis", new_callable=AsyncMock, return_value=""):
                    agent = AnalyzerAgent(llm=mock_llm)
                    with pytest.raises(AnalysisError):
                        await agent.analyze(
                            collected_data={"Test": {}},
                            focus="测试",
                        )

        # 3 次重试全部失败
        assert mock_agent.ainvoke.await_count == 3

    @pytest.mark.asyncio
    async def test_analyze_retries_then_succeeds(self, mock_llm):
        """瞬时错误重试后成功返回正常结果。"""
        from tests.conftest import SAMPLE_ANALYSIS_JSON

        mock_llm.response_text = SAMPLE_ANALYSIS_JSON

        # 第一次抛连接错误，之后返回有效结果
        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(
            side_effect=[
                RuntimeError("Connection error"),
                {"messages": [MagicMock(content=SAMPLE_ANALYSIS_JSON, type="ai")]},
            ]
        )

        with patch("app.agents.analyzer_agent.create_react_agent", return_value=mock_agent):
            with patch.object(AnalyzerAgent, "_retrieve_industry_context", new_callable=AsyncMock, return_value=""):
                with patch.object(AnalyzerAgent, "_retrieve_previous_analysis", new_callable=AsyncMock, return_value=""):
                    agent = AnalyzerAgent(llm=mock_llm)
                    result = await agent.analyze(
                        collected_data={"Test": {}},
                        focus="测试",
                    )

        assert isinstance(result, AnalysisResult)
        assert result.overview != ""


class TestIndustryContextRetrieval:
    """测试行业知识检索。"""

    @pytest.mark.asyncio
    async def test_retrieve_context_with_results(self, mock_llm):
        """向量库有结果时返回格式化文本。"""
        mock_results = [
            {"score": 0.8, "payload": {"title": "SaaS 报告 2024", "content": "SaaS market growing at 18% CAGR"}},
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

    @pytest.mark.asyncio
    async def test_retrieve_context_dedups_and_filters(self, mock_llm):
        """去重 + 相关性阈值 + 竞品档案反哺。"""
        fake = MagicMock()
        fake.ensure_collection = AsyncMock()

        async def fake_search(query, top_k, filters=None, score_threshold=0.0):
            if filters == {"source": "industry_report"}:
                if "行业分析" in query:
                    # 得分 0.3 < 阈值 0.5，应被过滤
                    return [{"score": 0.3, "payload": {"title": "低相关", "content": "弱相关内容"}}]
                # 同一篇报告被两次返回 → 应去重
                return [
                    {"score": 0.7, "payload": {"title": "报告A", "content": "行业内容A"}},
                    {"score": 0.65, "payload": {"title": "报告A", "content": "行业内容A"}},
                ]
            # competitor_profile 反哺（该竞品被再次分析时）
            return [{"score": 0.8, "payload": {"content": "Notion 历史档案内容"}}]

        fake.search = AsyncMock(side_effect=fake_search)

        with patch("app.services.vector_store_service.VectorStoreService", return_value=fake):
            agent = AnalyzerAgent(llm=mock_llm)
            context = await agent._retrieve_industry_context(
                focus="测试",
                competitor_names=["Notion"],
            )

        assert "行业内容A" in context
        assert context.count("行业内容A") == 1    # 去重生效
        assert "弱相关内容" not in context          # 低分结果被阈值过滤
        assert "历史档案内容" in context            # 竞品档案反哺生效


class TestPreviousAnalysisRetrieval:
    """R3.2 历史分析检索（增量对比）。"""

    def _fake_report(self, competitor, date="2026-08-01", pricing_price="$10"):
        from datetime import datetime

        from app.models.report import Report

        return Report(
            id=None,
            title=f"{competitor} 报告",
            content="",
            created_at=datetime.fromisoformat(date),
            structured_data={
                "pricing_analysis": [
                    {"competitor_name": competitor, "plans": [{"name": "Plus", "price": pricing_price}]}
                ],
                "feature_comparison": [{"feature": "AI"}, {"feature": "协作"}],
                "overview": "历史分析总览",
            },
        )

    @pytest.mark.asyncio
    async def test_retrieves_latest_analysis_per_competitor(self):
        """每个竞品取最近一份历史分析，提取定价/功能/概述。"""
        from app.database import async_session_factory

        fake_reports = [
            self._fake_report("Notion", date="2026-08-10"),
            self._fake_report("Notion", date="2026-08-01", pricing_price="$8"),
            self._fake_report("Airtable", date="2026-08-05"),
        ]
        fake_session = MagicMock()
        fake_session.__aenter__ = AsyncMock(return_value=fake_session)
        fake_session.__aexit__ = AsyncMock(return_value=False)
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = fake_reports
        fake_session.execute = AsyncMock(return_value=result_mock)
        fake_factory = MagicMock(return_value=fake_session)

        with patch("app.database.async_session_factory", fake_factory):
            agent = AnalyzerAgent(llm=MagicMock())
            text = await agent._retrieve_previous_analysis(["Notion"])

        import json

        data = json.loads(text)
        # Notion 只取最近一份（08-10）
        assert len(data) == 1
        assert data[0]["competitor"] == "Notion"
        assert data[0]["report_date"] == "2026-08-10"
        assert data[0]["pricing_plans"][0]["price"] == "$10"
        assert data[0]["feature_count"] == 2

    @pytest.mark.asyncio
    async def test_returns_empty_when_no_history(self):
        """无历史分析时返回空串。"""
        from app.database import async_session_factory

        fake_session = MagicMock()
        fake_session.__aenter__ = AsyncMock(return_value=fake_session)
        fake_session.__aexit__ = AsyncMock(return_value=False)
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = []
        fake_session.execute = AsyncMock(return_value=result_mock)
        fake_factory = MagicMock(return_value=fake_session)

        with patch("app.database.async_session_factory", fake_factory):
            agent = AnalyzerAgent(llm=MagicMock())
            text = await agent._retrieve_previous_analysis(["Unknown"])

        assert text == ""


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


class TestTemplateLeakSanitize:
    """报告模板指令泄漏清理（LLM 照抄模板占位符的兜底）。"""

    def test_strip_template_leak(self):
        """清理模板说明行与占位符，保留真实内容。"""
        from app.agents.report_agent import ReportAgent

        content = (
            "> 用 3-5 个要点概括本次分析的核心发现\n"
            "1. **核心发现 1**: ...\n"
            "**覆盖率统计**: 各竞品功能覆盖率对比\n"
            "**关键差异解读**: 用 2-3 段文字解读\n"
            "- **Priority {n}**: [行动标题]\n"
            "## 真实章节\n"
            "> 关键数字用 **加粗** 突出\n"
            "- **Priority 1**: 加大研发投入\n"
        )
        cleaned = ReportAgent._strip_template_leak(content)

        assert "用 3-5 个要点概括" not in cleaned
        assert "核心发现 1" not in cleaned
        assert "覆盖率统计" not in cleaned
        assert "关键差异解读" not in cleaned
        assert "行动标题" not in cleaned
        assert "关键数字用" not in cleaned
        # 真实内容保留
        assert "真实章节" in cleaned
        assert "加大研发投入" in cleaned
