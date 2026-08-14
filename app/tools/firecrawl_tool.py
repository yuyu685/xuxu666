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
            api_url=settings.firecrawl_base_url,
        )
    return _firecrawl_app


# ---------------------------------------------------------------------------
# 额度/可用性处理
# ---------------------------------------------------------------------------

_QUOTA_MARKERS = (
    "429", "402", "quota", "credit", "billing", "payment",
    "rate limit", "insufficient", "额度", "余额", "充值", "计费",
)


def _quota_error_hint(exc: Exception) -> str | None:
    """检测 Firecrawl 额度/计费类错误。

    Returns:
        str | None: 命中额度错误时返回给 LLM 的明确提示，否则 None。
    """
    text = str(exc).lower()
    if any(m in text for m in _QUOTA_MARKERS):
        return (
            "Firecrawl 抓取服务不可用（额度已用尽或接口报错）。"
            "请改用 Tavily 搜索工具获取竞品信息，跳过网页抓取和截图。"
        )
    return None


def _disabled_hint() -> str:
    """Firecrawl 被禁用时的提示。"""
    return (
        "Firecrawl 抓取服务已禁用（FIRECRAWL_ENABLED=false）。"
        "请改用 Tavily 搜索等替代工具获取竞品信息。"
    )


def _firecrawl_available() -> bool:
    """Firecrawl 是否可用（配置启用 + 熔断器未打开）。"""
    from app.services.circuit_breaker import firecrawl_breaker

    return settings.firecrawl_enabled and firecrawl_breaker.allow()


def _html_to_text(html: str) -> str:
    """粗略的 HTML → 文本提取（本地直抓兜底用，无 bs4 依赖）。"""
    import re

    # 去掉 script/style 内容
    html = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    # 去掉标签
    text = re.sub(r"<[^>]+>", " ", html)
    # 常见换行标签转换行
    text = re.sub(r"\s+", " ", text)
    # 去首尾空白
    return text.strip()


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
        if not _firecrawl_available():
            return _disabled_hint()
        client = _get_firecrawl_client()
        fmt = formats or ["markdown"]
        try:
            result = client.scrape_url(url, formats=fmt)
            logger.info("Firecrawl scrape success: %s", url)
            return str(result)
        except Exception as exc:
            hint = _quota_error_hint(exc)
            if hint:
                logger.warning("Firecrawl scrape quota issue for %s: %s", url, exc)
                return hint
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
        if not _firecrawl_available():
            return _disabled_hint()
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
            hint = _quota_error_hint(exc)
            if hint:
                logger.warning("Firecrawl crawl quota issue for %s: %s", url, exc)
                return hint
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
        if not _firecrawl_available():
            return _disabled_hint()
        client = _get_firecrawl_client()
        try:
            result = client.extract(
                urls=[url],
                prompt=prompt,
            )
            logger.info("Firecrawl extract success: %s", url)
            return str(result)
        except Exception as exc:
            hint = _quota_error_hint(exc)
            if hint:
                logger.warning("Firecrawl extract quota issue for %s: %s", url, exc)
                return hint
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
        if not _firecrawl_available():
            return _disabled_hint()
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
            hint = _quota_error_hint(exc)
            if hint:
                logger.warning("Firecrawl screenshot quota issue for %s: %s", url, exc)
                return str({"screenshot_url": "", "page_url": url, "error": hint})
            logger.error("Firecrawl screenshot failed for %s: %s", url, exc)
            return str({"screenshot_url": "", "page_url": url, "error": str(exc)})

    return firecrawl_image


class WebFetchInput(BaseModel):
    """统一网页抓取参数。"""

    url: str = Field(..., description="要抓取的页面 URL")


def create_web_fetch_tool() -> Any:
    """创建「统一网页抓取」LangChain Tool — Firecrawl 为主，Tavily 为自动备用。

    调用方（LLM/采集 Agent）无需关心底层用哪个抓取服务：
    1. Firecrawl 可用时优先用它（单页 markdown）
    2. Firecrawl 额度用尽/禁用/失败时，自动回退到 Tavily extract
    """

    @tool(args_schema=WebFetchInput)
    async def web_fetch(url: str) -> str:
        """抓取单个网页正文内容（Markdown）。

        适用场景: 竞品官网首页、定价页、功能页、更新日志等页面内容。
        内部自动选择抓取服务（Firecrawl → Tavily 备用），无需指定。

        Args:
            url: 要抓取的页面 URL。

        Returns:
            str: 页面正文（markdown），失败时返回错误说明。
        """
        # ---- 1. 主源：Firecrawl ----
        from app.services.circuit_breaker import firecrawl_breaker, playwright_breaker, tavily_breaker

        if _firecrawl_available():
            try:
                result = _get_firecrawl_client().scrape_url(url, formats=["markdown"])
                # 从结果提取 markdown 正文
                content = ""
                if hasattr(result, "markdown"):
                    content = result.markdown or ""
                elif isinstance(result, dict):
                    content = result.get("markdown", "") or ""
                if not content and not isinstance(result, str):
                    content = str(result)
                if content and content.strip():
                    firecrawl_breaker.record_success()
                    logger.info("Web fetch via Firecrawl: %s", url)
                    return str({"url": url, "content": content[:12000]})
                logger.warning("Firecrawl returned empty for %s, falling back to Tavily", url)
            except Exception as exc:
                firecrawl_breaker.record_failure()
                logger.warning("Firecrawl fetch failed for %s (%s), falling back to Tavily", url, exc)

        # ---- 2. 备用源：Tavily extract ----
        if tavily_breaker.allow():
            try:
                from tavily import TavilyClient

                client = TavilyClient(api_key=settings.tavily_api_key)
                response = client.extract(
                    urls=[url],
                    format="markdown",
                    extract_depth="basic",
                    timeout=30,
                )
                results = response.get("results", [])
                if results:
                    content = results[0].get("raw_content", "") or ""
                    if content.strip():
                        tavily_breaker.record_success()
                        logger.info("Web fetch via Tavily fallback: %s", url)
                        return str({"url": url, "content": content[:12000], "source": "tavily_fallback"})
            except Exception as exc:
                tavily_breaker.record_failure()
                logger.warning("Tavily fallback failed for %s: %s", url, exc)

        # ---- 3. 兜底：本地 httpx 直抓（零成本，页面简单时可用） ----
        try:
            import httpx

            resp = httpx.get(
                url,
                timeout=15.0,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            if resp.status_code == 200 and resp.text:
                content = _html_to_text(resp.text)
                if content.strip():
                    logger.info("Web fetch via local httpx: %s", url)
                    return str({"url": url, "content": content[:12000], "source": "local_fetch"})
        except Exception as exc:
            logger.warning("Local httpx fetch failed for %s: %s", url, exc)

        # ---- 4. 兜底：playwright 渲染（JS 渲染 SPA，httpx 拿不到正文时） ----
        if playwright_breaker.allow():
            try:
                from playwright.async_api import async_playwright

                async with async_playwright() as p:
                    browser = await p.chromium.launch()
                    try:
                        page = await browser.new_page()
                        await page.goto(url, timeout=20000, wait_until="domcontentloaded")
                        await page.wait_for_timeout(1500)  # 等待 JS 渲染
                        text = await page.inner_text("body")
                    finally:
                        await browser.close()
                if text and text.strip():
                    playwright_breaker.record_success()
                    logger.info("Web fetch via playwright render: %s", url)
                    return str({"url": url, "content": text.strip()[:12000], "source": "playwright_render"})
            except Exception as exc:
                playwright_breaker.record_failure()
                logger.warning("Playwright render failed for %s: %s", url, exc)

        return f"未能提取 {url} 的内容（Firecrawl/Tavily/本地直抓/浏览器渲染均不可用）。"

    return web_fetch


def get_all_firecrawl_tools() -> list[Any]:
    """返回 Firecrawl 全部四个工具。"""
    return [
        create_firecrawl_scrape_tool(),
        create_firecrawl_crawl_tool(),
        create_firecrawl_extract_tool(),
        create_firecrawl_image_tool(),
    ]
