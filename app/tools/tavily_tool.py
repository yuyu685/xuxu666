"""Tavily 搜索工具 — 封装 Tavily Search API 用于互联网搜索。

用于采集竞品相关的新闻、融资动态、行业评价等公开信息。
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field
from tavily import TavilyClient

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tavily 客户端（模块级单例）
# ---------------------------------------------------------------------------
_tavily_client: TavilyClient | None = None


def _get_tavily_client() -> TavilyClient:
    """获取 Tavily 客户端单例。"""
    global _tavily_client
    if _tavily_client is None:
        _tavily_client = TavilyClient(api_key=settings.tavily_api_key)
    return _tavily_client


# ---------------------------------------------------------------------------
# Tool 参数 Schema
# ---------------------------------------------------------------------------


class TavilySearchInput(BaseModel):
    """Tavily 搜索参数。"""

    query: str = Field(..., description="搜索关键词", examples=["Notion AI 功能更新 2024"])
    max_results: int = Field(
        default=settings.tavily_max_results,
        description="返回结果数量上限",
    )


# ---------------------------------------------------------------------------
# Tool 工厂函数
# ---------------------------------------------------------------------------


def create_tavily_search_tool() -> Any:
    """创建「Tavily 搜索」LangChain Tool。

    用于搜索竞品相关的公开信息：新闻、融资、产品更新、用户评价等。
    """

    @tool(args_schema=TavilySearchInput)
    async def tavily_search(query: str, max_results: int | None = None) -> str:
        """在互联网上搜索竞品相关信息。

        适用场景:
        - 搜索竞品最近的新闻和动态
        - 查找竞品融资/并购信息
        - 搜索行业分析报告中的竞品评价
        - 发现竞品用户反馈和社区讨论

        Args:
            query: 搜索关键词，越具体越好。如 "Notion 2024 产品更新"、"Figma 融资新闻"。
            max_results: 返回结果数量上限，默认 10。

        Returns:
            str: 搜索结果列表（JSON 字符串，含 title/url/content 字段）。
        """
        client = _get_tavily_client()
        limit = max_results or settings.tavily_max_results
        try:
            response = client.search(
                query=query,
                max_results=limit,
                search_depth=settings.tavily_search_depth,
            )
            logger.info("Tavily search success: %s (%d results)", query, len(response.get("results", [])))
            # 只保留必要字段，减少 token 消耗
            simplified = {
                "query": query,
                "results": [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "content": r.get("content", ""),
                        "score": r.get("score", 0.0),
                    }
                    for r in response.get("results", [])
                ],
            }
            return str(simplified)
        except Exception as exc:
            logger.error("Tavily search failed for '%s': %s", query, exc)
            return f"搜索失败: {exc}"

    return tavily_search
