"""Pytest 共享 Fixtures — mock 对象、测试数据、async client。"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.language_models import BaseChatModel


@pytest.fixture(scope="session")
def event_loop():
    """为 async 测试创建 session 级事件循环。"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# =============================================================================
# Mock LLM — 返回固定分析结果，避免真实 API 调用
# =============================================================================


class MockChatModel(BaseChatModel):
    """模拟 LangChain ChatModel — 返回预设的分析 JSON。"""

    response_text: str = ""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult

        return ChatResult(
            generations=[ChatGeneration(message=AIMessageStub(content=self.response_text))]
        )

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult

        return ChatResult(
            generations=[ChatGeneration(message=AIMessageStub(content=self.response_text))]
        )

    @property
    def _llm_type(self) -> str:
        return "mock-chat-model"

    @property
    def _identifying_params(self) -> dict:
        return {"mock": True}

    def bind_tools(self, tools, **kwargs):
        return self


class AIMessageStub:
    """模拟 LangChain AIMessage。"""

    def __init__(self, content: str = "") -> None:
        self.content = content
        self.type = "ai"
        self.additional_kwargs: dict = {}


@pytest.fixture
def mock_llm() -> MockChatModel:
    """返回一个返回有效 AnalysisResult JSON 的 mock LLM。"""
    model = MockChatModel()
    model.response_text = SAMPLE_ANALYSIS_JSON
    return model


# =============================================================================
# Mock HTTPX Transport — 模拟 FastAPI 内部请求
# =============================================================================


@pytest.fixture
def app():
    """创建 FastAPI app 实例（不连接外部服务）。"""
    from app.main import app as fastapi_app

    return fastapi_app


@pytest.fixture
async def async_client(app) -> AsyncGenerator[AsyncClient, None]:
    """创建异步 HTTP 测试客户端（测试环境关闭 API 鉴权，专注逻辑）。"""
    with patch("app.config.settings.api_auth_key", ""):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.fixture
def db_override(app):
    """用 mock 会话覆盖 get_db 依赖，测试完全不接触真实数据库。

    Yields:
        MagicMock: 模拟的数据库会话（commit/rollback/close/refresh 已是 AsyncMock）。
    """
    from app.database import get_db

    session = MagicMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    session.refresh = AsyncMock()
    session.execute = AsyncMock()

    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.pop(get_db, None)


# =============================================================================
# 测试数据
# =============================================================================


@pytest.fixture
def sample_competitors() -> list[dict[str, str]]:
    """示例竞品列表。"""
    return [
        {"name": "Notion", "url": "https://www.notion.so"},
        {"name": "Airtable", "url": "https://airtable.com"},
    ]


@pytest.fixture
def sample_analyze_request() -> dict[str, Any]:
    """示例分析请求体。"""
    return {
        "competitors": [
            {"name": "Notion", "url": "https://www.notion.so"},
            {"name": "Airtable", "url": "https://airtable.com"},
        ],
        "focus": "产品功能与定价对比",
        "model": "gpt-4o",
    }


@pytest.fixture
def sample_monitor_request() -> dict[str, Any]:
    """示例监控请求体。"""
    return {
        "competitors": [
            {"name": "Notion", "url": "https://www.notion.so"},
        ],
        "schedule_cron": "0 9 * * 1",
        "notify_channels": ["feishu"],
    }


@pytest.fixture
def sample_collected_data() -> dict[str, Any]:
    """模拟采集阶段产出的数据。"""
    return {
        "Notion": {
            "competitor_name": "Notion",
            "url": "https://www.notion.so",
            "collected_at": "2024-08-01T12:00:00Z",
            "company_info": {"founded": "2013", "headquarters": "San Francisco", "team_size": "500+", "funding": "$275M"},
            "products": [{"name": "Notion", "description": "All-in-one workspace", "key_features": ["Docs", "Wikis", "Projects", "Calendar"]}],
            "pricing": [{"plan": "Free", "price": "$0", "features": ["Unlimited pages", "10 guests"]}, {"plan": "Plus", "price": "$10/user/mo", "features": ["Unlimited file uploads", "30-day history"]}],
            "user_sentiment": {"avg_rating": 4.5, "review_count": 50000, "top_praise": ["Flexible", "Beautiful UI"], "top_complaints": ["Slow with large databases", "Mobile app limited"]},
            "latest_news": [{"title": "Notion launches AI features", "date": "2024-06", "summary": "Notion AI now available to all users"}],
            "data_sources": ["https://www.notion.so/pricing", "https://apps.apple.com/app/notion"],
        },
        "Airtable": {
            "competitor_name": "Airtable",
            "url": "https://airtable.com",
            "collected_at": "2024-08-01T12:00:00Z",
            "company_info": {"founded": "2012", "headquarters": "San Francisco", "team_size": "700+", "funding": "$1.3B"},
            "products": [{"name": "Airtable", "description": "Low-code platform", "key_features": ["Spreadsheet-DB hybrid", "Automations", "Interface Designer"]}],
            "pricing": [{"plan": "Free", "price": "$0", "features": ["Unlimited bases", "1,200 records/base"]}, {"plan": "Team", "price": "$20/user/mo", "features": ["50,000 records/base", "Gantt view"]}],
            "user_sentiment": {"avg_rating": 4.3, "review_count": 30000, "top_praise": ["Powerful automations", "Great integrations"], "top_complaints": ["Steep learning curve", "Per-seat pricing expensive"]},
            "latest_news": [],
            "data_sources": ["https://airtable.com/pricing"],
        },
    }


# =============================================================================
# 示例分析 JSON（用于 Mock LLM 返回）
# =============================================================================

SAMPLE_ANALYSIS_JSON = """{
  "overview": "Notion 和 Airtable 在生产力工具市场各有优势。Notion 以灵活性和 AI 能力领先，Airtable 在数据管理和自动化方面更强。我方产品在 AI 能力和移动端体验上有差异化空间。",
  "feature_comparison": [
    {
      "feature": "AI 助手",
      "description": "内置 AI 写作和数据分析能力",
      "our_product": "⚠️",
      "competitors": {"Notion": "✅", "Airtable": "⚠️"}
    },
    {
      "feature": "移动端体验",
      "description": "原生移动应用的完整度",
      "our_product": "❌",
      "competitors": {"Notion": "⚠️", "Airtable": "✅"}
    },
    {
      "feature": "实时协作",
      "description": "多人同时编辑的流畅度",
      "our_product": "✅",
      "competitors": {"Notion": "✅", "Airtable": "✅"}
    }
  ],
  "pricing_analysis": [
    {
      "competitor_name": "Notion",
      "plans": [
        {"name": "Free", "price": "$0", "features": ["Unlimited pages", "10 guests"]},
        {"name": "Plus", "price": "$10/用户/月", "features": ["Unlimited file uploads", "30-day history"]}
      ],
      "summary": "Freemium 模式，Plus 套餐性价比高"
    },
    {
      "competitor_name": "Airtable",
      "plans": [
        {"name": "Free", "price": "$0", "features": ["Unlimited bases", "1,200 records/base"]},
        {"name": "Team", "price": "$20/用户/月", "features": ["50,000 records/base", "Gantt view"]}
      ],
      "summary": "按用户数收费，团队版价格偏高"
    }
  ],
  "sentiment_analysis": [
    {
      "competitor_name": "Notion",
      "positive_pct": 70.0,
      "neutral_pct": 20.0,
      "negative_pct": 10.0,
      "key_pain_points": ["大数据库时性能下降", "移动端功能不完整", "离线支持弱"],
      "sample_reviews": ["最适合个人和团队的笔记工具", "AI 功能让人眼前一亮"]
    },
    {
      "competitor_name": "Airtable",
      "positive_pct": 60.0,
      "neutral_pct": 25.0,
      "negative_pct": 15.0,
      "key_pain_points": ["学习曲线陡峭", "按用户定价贵", "界面在小屏幕上拥挤"],
      "sample_reviews": ["数据管理能力一流", "自动化功能节省了大量时间"]
    }
  ],
  "swot_analysis": [
    {
      "competitor_name": "Notion",
      "strengths": ["极致灵活性", "AI 集成领先", "社区模板丰富"],
      "weaknesses": ["性能问题", "企业级安全功能弱", "API 生态不成熟"],
      "opportunities": ["企业市场扩张", "AI 深度集成"],
      "threats": ["垂直竞品崛起", "AI 成为标配后差异化消失"]
    },
    {
      "competitor_name": "Airtable",
      "strengths": ["数据管理强大", "自动化能力", "Integration 生态"],
      "weaknesses": ["定价高昂", "学习曲线", "文档能力弱于 Notion"],
      "opportunities": ["Low-code 市场增长", "AI 自动化"],
      "threats": ["被 Google Sheets + Apps Script 替代", "细分工具蚕食"]
    }
  ],
  "differentiation_opportunities": [
    {
      "area": "AI 原生体验",
      "description": "将 AI 深度嵌入工作流而非作为附加功能，实现'意图驱动'的操作体验",
      "feasibility": "中",
      "impact": "高"
    },
    {
      "area": "移动端重构",
      "description": "Notion 和 Airtable 移动端都是短板，打造原生移动体验可成为差异化点",
      "feasibility": "中",
      "impact": "高"
    }
  ],
  "action_items": [
    {
      "priority": 1,
      "action": "建立 AI 辅助内容生成能力，对标 Notion AI 的文档生成和摘要功能",
      "rationale": "用户在专业工具中也期望 AI 能力，且此为竞品最新发力点",
      "effort": "高",
      "impact": "高"
    },
    {
      "priority": 2,
      "action": "优化移动端核心流程，确保查看、评论、轻量编辑在手机上流畅",
      "rationale": "竞品移动端普遍有短板，抢先优化可获得口碑优势",
      "effort": "中",
      "impact": "中"
    },
    {
      "priority": 3,
      "action": "推出 Free 版（非 Trial），降低用户尝试门槛",
      "rationale": "竞品普遍有 Free 版，且可为付费版导流",
      "effort": "低",
      "impact": "中"
    }
  ],
  "data_sources": [
    "https://www.notion.so",
    "https://airtable.com",
    "https://www.notion.so/pricing",
    "https://airtable.com/pricing"
  ]
}"""
