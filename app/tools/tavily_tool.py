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


class TavilyExtractInput(BaseModel):
    """Tavily 页面提取参数（Firecrawl 抓取的替代方案）。"""

    url: str = Field(..., description="要提取内容的页面 URL")
    query: str = Field(
        default="",
        description="可选，提取时优先聚焦的内容描述",
    )


def create_tavily_extract_tool() -> Any:
    """创建「Tavily 页面提取」LangChain Tool。

    从指定 URL 提取页面正文内容（markdown），用于替代 Firecrawl 的
    scrape/extract —— 当 Firecrawl 额度用尽或被禁用时，采集仍可进行。
    """

    @tool(args_schema=TavilyExtractInput)
    async def tavily_extract(url: str, query: str = "") -> str:
        """抓取指定网页的正文内容（Markdown 格式）。

        适用场景（Firecrawl 不可用时的替代）:
        - 抓取竞品官网首页、定价页、功能页的文字内容
        - 提取产品介绍、更新日志等页面正文

        Args:
            url: 要抓取的页面 URL。
            query: 可选，指定提取时聚焦的内容，如 "定价信息"。

        Returns:
            str: 页面提取结果（markdown 正文，含来源 URL）。
        """
        client = _get_tavily_client()
        try:
            response = client.extract(
                urls=[url],
                format="markdown",
                extract_depth="basic",
                query=query or None,
                timeout=30,
            )
            results = response.get("results", [])
            logger.info("Tavily extract success: %s (%d results)", url, len(results))
            if not results:
                return f"未能从 {url} 提取到内容（页面可能被反爬或需登录）。"
            # 只返回正文与来源，控制 token
            simplified = {
                "url": url,
                "content": (results[0].get("raw_content", "") or "")[:8000],
            }
            return str(simplified)
        except Exception as exc:
            logger.error("Tavily extract failed for %s: %s", url, exc)
            return f"页面提取失败: {exc}"

    return tavily_extract
