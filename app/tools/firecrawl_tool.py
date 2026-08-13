"""Firecrawl 抓取工具 — 封装 Firecrawl SDK v4 的三种抓取模式。

使用 V1FirecrawlApp (兼容 API)，支持:
- scrape_url: 单页抓取，返回 Markdown / HTML
- crawl_url: 整站递归抓取，自动跟踪子链接
- extract: 结构化数据提取（基于 LLM 的 schema 提取）

所有工具返回 LangChain Tool 对象，供 Agent 通过 Tool Calling 调用。
"""

from __future__ import annotations

import logging
from typing import Any

from firecrawl import V1FirecrawlApp
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Firecrawl 客户端（模块级单例）
# ---------------------------------------------------------------------------
_firecrawl_app: V1FirecrawlApp | None = None


def _get_firecrawl_client() -> V1FirecrawlApp:
    """获取 Firecrawl V1 客户端单例。

    使用 V1FirecrawlApp 而非 FirecrawlApp (v4 已重构为文件解析)。
    """
    global _firecrawl_app
    if _firecrawl_app is None:
        _firecrawl_app = V1FirecrawlApp(
            api_key=settings.firecrawl_api_key,
        )
    return _firecrawl_app


# ---------------------------------------------------------------------------
# Tool 参数 Schema
# ---------------------------------------------------------------------------


class ScrapeUrlInput(BaseModel):
    """单页抓取的参数。"""

    url: str = Field(..., description="要抓取的页面 URL")
    formats: list[str] = Field(
        default=["markdown"],
        description="输出格式: markdown / html / rawHtml / screenshot",
    )


class CrawlInput(BaseModel):
    """整站抓取的参数。"""

    url: str = Field(..., description="抓取起始 URL（通常是竞品网站首页）")
    max_pages: int = Field(
        default=settings.firecrawl_max_pages,
        description="最大抓取页数",
    )


class ExtractInput(BaseModel):
    """结构化提取的参数。"""

    url: str = Field(..., description="要提取数据的页面 URL")
    prompt: str = Field(
        ...,
        description="自然语言描述要提取的数据结构，如'提取产品功能列表和定价信息'",
    )


# ---------------------------------------------------------------------------
# Tool 工厂函数
# ---------------------------------------------------------------------------


def create_firecrawl_scrape_tool() -> Any:
    """创建「单页抓取」LangChain Tool。"""

    @tool(args_schema=ScrapeUrlInput)
    async def firecrawl_scrape_url(url: str, formats: list[str] | None = None) -> str:
        """抓取单个网页内容并返回 Markdown / HTML。

        适用场景: 竞品官网首页、定价页、功能页、更新日志等。
        """
        client = _get_firecrawl_client()
        fmt = formats or ["markdown"]
        try:
            result = client.scrape_url(url, formats=fmt)
            logger.info("Firecrawl scrape success: %s", url)
            return str(result)
        except Exception as exc:
            logger.error("Firecrawl scrape failed for %s: %s", url, exc)
            return f"抓取失败: {exc}"

    return firecrawl_scrape_url


def create_firecrawl_crawl_tool() -> Any:
    """创建「整站递归抓取」LangChain Tool。"""

    @tool(args_schema=CrawlInput)
    async def firecrawl_crawl(url: str, max_pages: int | None = None) -> str:
        """递归抓取整个网站的子页面，自动跟踪内部链接。

        适用场景: 全面采集竞品网站、帮助文档、博客文章。
        """
        client = _get_firecrawl_client()
        pages_limit = max_pages or settings.firecrawl_max_pages
        try:
            result = client.crawl_url(
                url,
                limit=pages_limit,
                max_depth=settings.firecrawl_max_depth,
            )
            logger.info("Firecrawl crawl success: %s (%d pages)", url, pages_limit)
            return str(result)
        except Exception as exc:
            logger.error("Firecrawl crawl failed for %s: %s", url, exc)
            return f"整站抓取失败: {exc}"

    return firecrawl_crawl


def create_firecrawl_extract_tool() -> Any:
    """创建「结构化提取」LangChain Tool。"""

    @tool(args_schema=ExtractInput)
    async def firecrawl_extract(url: str, prompt: str) -> str:
        """从网页中提取结构化数据（基于 LLM 的智能提取）。

        适用场景: 从定价页提取套餐价格、从功能页提取功能列表、提取公司融资信息。
        """
        client = _get_firecrawl_client()
        try:
            result = client.extract(
                urls=[url],
                prompt=prompt,
            )
            logger.info("Firecrawl extract success: %s", url)
            return str(result)
        except Exception as exc:
            logger.error("Firecrawl extract failed for %s: %s", url, exc)
            return f"结构化提取失败: {exc}"

    return firecrawl_extract


class ImageInput(BaseModel):
    """截图抓取参数。"""

    url: str = Field(..., description="要截图的页面 URL")


def create_firecrawl_image_tool() -> Any:
    """创建「产品截图」LangChain Tool — 抓取竞品首页截图。"""

    @tool(args_schema=ImageInput)
    async def firecrawl_image(url: str) -> str:
        """抓取网页截图，获取竞品产品图片。

        适用场景: 获取竞品官网首页截图作为报告中产品展示图。
        返回截图图片 URL。
        """
        client = _get_firecrawl_client()
        try:
            result = client.scrape_url(url, formats=["screenshot"])
            screenshot_url = getattr(result, "screenshot", "") if hasattr(result, "screenshot") else ""
            if not screenshot_url and hasattr(result, "model_dump"):
                screenshot_url = result.model_dump().get("screenshot", "")
            if screenshot_url:
                logger.info("Firecrawl screenshot success: %s → %s", url, screenshot_url[:80])
                return str({"screenshot_url": screenshot_url, "page_url": url})
            return str({"screenshot_url": "", "page_url": url, "error": "截图不可用"})
        except Exception as exc:
            logger.error("Firecrawl screenshot failed for %s: %s", url, exc)
            return str({"screenshot_url": "", "page_url": url, "error": str(exc)})

    return firecrawl_image


def get_all_firecrawl_tools() -> list[Any]:
    """返回 Firecrawl 全部四个工具。"""
    return [
        create_firecrawl_scrape_tool(),
        create_firecrawl_crawl_tool(),
        create_firecrawl_extract_tool(),
        create_firecrawl_image_tool(),
    ]
