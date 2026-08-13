"""知识库检索工具 — 基于 Qdrant 的 RAG 检索。

从向量数据库中检索行业报告、竞品历史数据、内部文档等背景知识，
用于增强分析 Agent 的上下文。
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 延迟加载 VectorStoreService（模块可能尚未创建）
# ---------------------------------------------------------------------------
_vector_service: Any = None  # type: ignore[assignment]


async def _get_vector_service() -> Any:
    """获取 VectorStoreService 单例（延迟初始化，首次调用时才 import）。

    延迟导入策略确保在 Services 层就绪前 Tools 层可独立加载。
    """
    global _vector_service
    if _vector_service is None:
        from app.services.vector_store_service import VectorStoreService  # noqa: PLC0415

        _vector_service = VectorStoreService()
        await _vector_service.ensure_collection()
    return _vector_service


# ---------------------------------------------------------------------------
# Tool 参数 Schema
# ---------------------------------------------------------------------------


class KnowledgeBaseInput(BaseModel):
    """知识库检索参数。"""

    query: str = Field(
        ...,
        description="检索查询，如 'SaaS 行业定价趋势'、'竞品 Notion 的功能更新历史'",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="返回最相关的 top_k 条记录",
    )
    filters: dict | None = Field(
        default=None,
        description="可选的 Qdrant 过滤条件，如 {'source': 'industry_report'}。"
        "支持的 source 类型: industry_report / competitor_profile / user_feedback / internal_doc",
    )


# ---------------------------------------------------------------------------
# Tool 工厂函数
# ---------------------------------------------------------------------------


def create_knowledge_base_tool() -> Any:
    """创建「知识库 RAG 检索」LangChain Tool。

    从 Qdrant 向量库中检索与查询相关的背景知识，用于增强分析深度。
    """

    @tool(args_schema=KnowledgeBaseInput)
    async def knowledge_base_search(
        query: str,
        top_k: int = 5,
        filters: dict | None = None,
    ) -> str:
        """从竞品知识库中检索相关的行业报告、竞品资料和历史分析记录。

        适用场景:
        - 查找行业报告中的市场数据和分析观点
        - 检索之前存储的竞品信息（避免重复抓取）
        - 获取公司内部的分析文档和最佳实践

        Args:
            query: 检索查询文本。
            top_k: 返回最相关的记录数，默认 5。
            filters: 可选的 Qdrant payload 过滤条件。

        Returns:
            str: 检索结果列表（JSON 字符串，含 score + payload）。
        """
        try:
            service = await _get_vector_service()
            results = await service.search(
                query=query,
                top_k=top_k,
                filters=filters,
            )
            logger.info("Knowledge base search: '%s' → %d results", query, len(results))
            if not results:
                return "未找到相关知识库记录。建议先用 Firecrawl 或 Tavily 采集数据。"

            formatted = [
                {
                    "score": round(r.get("score", 0), 4),
                    "source": r.get("payload", {}).get("source", "unknown"),
                    "title": r.get("payload", {}).get("title", ""),
                    "content": r.get("payload", {}).get("content", ""),
                }
                for r in results
            ]
            return str(formatted)
        except Exception as exc:
            logger.error("Knowledge base search failed: %s", exc)
            return f"知识库检索失败: {exc}。请使用 Tavily 搜索作为替代。"

    return knowledge_base_search
