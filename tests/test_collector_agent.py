"""CollectorAgent 单元测试。

覆盖: 工具构建、单竞品采集、并发控制、结果解析、JSON 容错。
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.collector_agent import CollectorAgent


class TestCollectorAgentInit:
    """测试 CollectorAgent 初始化。"""

    def test_agent_creation_with_llm(self, mock_llm):
        """验证 Agent 可以使用 mock LLM 创建。"""
        agent = CollectorAgent(llm=mock_llm)
        assert agent.llm is mock_llm
        assert agent._tools is None  # 工具延迟构建

    def test_build_tools_returns_list(self, mock_llm):
        """验证 _build_tools 返回工具列表。"""
        agent = CollectorAgent(llm=mock_llm)
        tools = agent._build_tools()
        assert isinstance(tools, list)
        assert len(tools) >= 4  # 至少 4 个工具: 3 firecrawl + tavily + app_review + kb


class TestOutputParsing:
    """测试 Agent 输出解析。"""

    def test_parse_valid_json(self, mock_llm):
        """解析合法 JSON 输出。"""
        agent = CollectorAgent(llm=mock_llm)
        raw = json.dumps({"competitor_name": "Test", "url": "https://test.com"})
        result = agent._parse_collection_output(raw, {"name": "Test", "url": "https://test.com"})
        assert result["competitor_name"] == "Test"

    def test_parse_json_block_in_markdown(self, mock_llm):
        """从 Markdown 代码块中提取 JSON。"""
        agent = CollectorAgent(llm=mock_llm)
        raw = 'Sure! Here is the data:\n```json\n{"competitor_name":"Test","url":"https://test.com"}\n```\nHope it helps!'
        result = agent._parse_collection_output(raw, {"name": "Test", "url": "https://test.com"})
        assert result["competitor_name"] == "Test"

    def test_parse_fallback_to_raw_text(self, mock_llm):
        """无法解析 JSON 时回退到原始文本。"""
        agent = CollectorAgent(llm=mock_llm)
        raw = "This is just plain text, no JSON here."
        result = agent._parse_collection_output(raw, {"name": "Test", "url": "https://test.com"})
        assert "raw_text" in result
        assert result["raw_text"] == raw
        assert "parse_error" in result


class TestUrlExtraction:
    """测试 URL 提取。"""

    def test_extract_urls_from_messages(self, mock_llm):
        """从工具调用消息中提取 URL。"""
        agent = CollectorAgent(llm=mock_llm)

        # 模拟一条 tool_calls 消息
        msg = MagicMock()
        msg.additional_kwargs = {
            "tool_calls": [
                {
                    "function": {
                        "arguments": json.dumps({"url": "https://www.notion.so"}),
                    }
                }
            ]
        }

        urls = agent._extract_urls_from_messages([msg])
        assert "https://www.notion.so" in urls

    def test_extract_urls_empty(self, mock_llm):
        """无工具调用时返回空列表。"""
        agent = CollectorAgent(llm=mock_llm)
        urls = agent._extract_urls_from_messages([])
        assert urls == []


class TestCollectMethod:
    """测试 collect 方法（集成流程）。"""

    @pytest.mark.asyncio
    async def test_collect_single_competitor(self, mock_llm, sample_competitors):
        """测试单个竞品的采集流程 — mock 掉内部 Agent 调用。"""
        mock_agent_result = {
            "messages": [
                MagicMock(
                    content=json.dumps({
                        "competitor_name": "Notion",
                        "url": "https://www.notion.so",
                        "data_sources": ["https://www.notion.so"],
                    }),
                    type="ai",
                ),
            ],
        }

        with patch(
            "app.agents.collector_agent.create_react_agent",
            return_value=MagicMock(ainvoke=AsyncMock(return_value=mock_agent_result)),
        ):
            with patch.object(CollectorAgent, "_persist_results", new_callable=AsyncMock):
                # 需要 mock 掉 database 导入
                agent = CollectorAgent(llm=mock_llm)
                result = await agent.collect(
                    competitors=[sample_competitors[0]],
                    focus="测试",
                )

        assert "collected_data" in result
        assert "Notion" in result["collected_data"]
        assert "errors" in result
        assert "data_sources" in result

    @pytest.mark.asyncio
    async def test_collect_all_failure_graceful(self, mock_llm):
        """全部竞品采集失败时不抛异常，记录到 errors。"""
        mock_agent = MagicMock()
        mock_agent.ainvoke = AsyncMock(side_effect=RuntimeError("Firecrawl API 超时"))

        with patch("app.agents.collector_agent.create_react_agent", return_value=mock_agent):
            with patch.object(CollectorAgent, "_persist_results", new_callable=AsyncMock):
                agent = CollectorAgent(llm=mock_llm)
                result = await agent.collect(
                    competitors=[{"name": "BadSite", "url": "https://bad.example.com"}],
                    focus="测试",
                )

        assert "BadSite" in result["errors"]
        assert result["errors"]["BadSite"] != ""


class TestConcurrency:
    """测试并发控制。"""

    def test_semaphore_max_concurrent(self):
        """验证信号量上限为 5。"""
        from app.agents.collector_agent import _MAX_CONCURRENT, _semaphore
        assert _MAX_CONCURRENT == 5
        assert _semaphore._value == 5
