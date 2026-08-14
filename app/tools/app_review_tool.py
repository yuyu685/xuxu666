"""App Store 评论抓取工具 — 抓取 App Store / Google Play 用户评论。

实现方式：通过 Firecrawl 抓取应用商店页面，提取评分和评论内容。
支持 Apple App Store 和 Google Play Store。
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.tools.firecrawl_tool import _get_firecrawl_client

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Tool 参数 Schema
# ---------------------------------------------------------------------------


class AppReviewInput(BaseModel):
    """App Store 评论抓取参数。"""

    app_name: str = Field(
        ...,
        description="应用名称（如 'Notion'、'Slack'）",
        examples=["Notion"],
    )
    platform: str = Field(
        default="ios",
        description="应用商店平台: ios / android",
        examples=["ios", "android"],
    )
    app_id: str | None = Field(
        default=None,
        description="App Store 的应用 ID（iOS 为数字 ID，Android 为包名）。不提供则自动搜索。",
    )


# ---------------------------------------------------------------------------
# 辅助函数：构造商店 URL
# ---------------------------------------------------------------------------


def _build_app_store_url(app_name: str, platform: str, app_id: str | None = None) -> str | None:
    """根据平台和参数构造应用商店页面 URL。

    Args:
        app_name: 应用名称。
        platform: 'ios' 或 'android'。
        app_id: 可选，已知的应用 ID 或包名。

    Returns:
        str | None: 构造的 URL，失败返回 None。
    """
    if platform == "ios":
        if app_id and app_id.isdigit():
            return f"https://apps.apple.com/app/id{app_id}"
        else:
            # Apple App Store 搜索页
            encoded = quote(app_name)
            return f"https://apps.apple.com/search?term={encoded}&country=us&limit=1"
    elif platform == "android":
        if app_id:
            return f"https://play.google.com/store/apps/details?id={app_id}"
        else:
            encoded = quote(app_name)
            return f"https://play.google.com/store/search?q={encoded}&c=apps"
    return None


# ---------------------------------------------------------------------------
# Tool 工厂函数
# ---------------------------------------------------------------------------


def create_app_review_tool() -> Any:
    """创建「App Store 评论抓取」LangChain Tool。

    抓取竞品在 App Store / Google Play 上的评分、评论数量和代表性评论。
    """

    @tool(args_schema=AppReviewInput)
    async def app_review_scraper(
        app_name: str,
        platform: str = "ios",
        app_id: str | None = None,
    ) -> str:
        """抓取竞品应用的评分和用户评论。

        适用场景:
        - 获取竞品 App 的用户总体评分
        - 提取最近 50 条用户评论的关键内容
        - 对比不同竞品的用户满意度

        Args:
            app_name: 应用名称（如 'Notion'、'Slack'）。
            platform: 平台，'ios' (App Store) 或 'android' (Google Play)。
            app_id: 可选，App Store 数字 ID 或 Google Play 包名。

        Returns:
            str: 评分与评论信息（JSON 字符串）。
        """
        url = _build_app_store_url(app_name, platform, app_id)
        if url is None:
            return f"不支持的平台: {platform}"

        # 接入熔断器：Firecrawl 额度耗尽时快速降级，避免反复调用
        from app.services.circuit_breaker import firecrawl_breaker

        if not firecrawl_breaker.allow():
            return "评论抓取服务不可用（Firecrawl 额度用尽或熔断），请改用其他数据源。"

        client = _get_firecrawl_client()
        try:
            result = client.scrape_url(url, formats=["markdown"])
            firecrawl_breaker.record_success()
            # V1FirecrawlApp returns objects with attributes, not dicts
            markdown_content = getattr(result, "markdown", "") or str(result)
            if hasattr(result, "model_dump"):
                markdown_content = result.model_dump().get("markdown", str(result))
            elif not isinstance(result, str):
                markdown_content = str(result)

            # 从 Markdown 中提取评分和评论统计
            rating_match = re.search(r"(\d+\.?\d*)\s*(?:stars?|out of|⭐)", markdown_content, re.IGNORECASE)
            rating = rating_match.group(1) if rating_match else "N/A"

            reviews_match = re.findall(r"(\d+[,\d]*)\s*(?:ratings?|reviews?)", markdown_content, re.IGNORECASE)
            review_count = reviews_match[0] if reviews_match else "N/A"

            extracted = {
                "app_name": app_name,
                "platform": platform,
                "url": url,
                "rating": rating,
                "review_count": review_count,
                "raw_markdown_preview": markdown_content[:3000],
            }
            logger.info("App review scraped: %s (%s) — rating=%s", app_name, platform, rating)
            return str(extracted)
        except Exception as exc:
            firecrawl_breaker.record_failure()
            logger.error("App review scrape failed for %s (%s): %s", app_name, platform, exc)
            return f"评论抓取失败: {exc}"

    return app_review_scraper
