"""Firecrawl 备用方案（Tavily 回退）单元测试。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.tools.firecrawl_tool import _quota_error_hint, create_web_fetch_tool


class TestQuotaErrorHint:
    def test_detects_quota_error(self):
        """额度类错误返回明确的 Tavily 替代提示。"""
        hint = _quota_error_hint(Exception("Error 429: Quota exceeded for this request"))
        assert hint is not None
        assert "Tavily" in hint
        assert "Firecrawl" in hint

    def test_detects_payment_error(self):
        """计费/余额类错误同样识别。"""
        hint = _quota_error_hint(Exception("402 Payment Required: insufficient credit"))
        assert hint is not None

    def test_ignores_normal_errors(self):
        """普通网络错误不误判为额度问题。"""
        assert _quota_error_hint(Exception("Connection timeout")) is None


class TestWebFetchFallback:
    @pytest.mark.asyncio
    async def test_uses_firecrawl_when_available(self, monkeypatch):
        """Firecrawl 可用时优先用它。"""
        monkeypatch.setattr("app.config.settings.firecrawl_enabled", True)
        fake_firecrawl = MagicMock()
        fake_result = MagicMock()
        fake_result.markdown = "Firecrawl 抓取的内容"
        fake_firecrawl.scrape_url.return_value = fake_result

        with patch("app.tools.firecrawl_tool._get_firecrawl_client", return_value=fake_firecrawl):
            tool = create_web_fetch_tool()
            result = await tool.ainvoke({"url": "https://example.com"})

        assert "Firecrawl 抓取的内容" in result
        assert "tavily_fallback" not in result
        fake_firecrawl.scrape_url.assert_called_once()

    @pytest.mark.asyncio
    async def test_falls_back_to_tavily_when_firecrawl_disabled(self, monkeypatch):
        """Firecrawl 禁用时自动回退 Tavily extract。"""
        monkeypatch.setattr("app.config.settings.firecrawl_enabled", False)

        fake_tavily = MagicMock()
        fake_tavily.extract.return_value = {"results": [{"raw_content": "Tavily 提取的页面内容"}]}

        with patch("tavily.TavilyClient", return_value=fake_tavily):
            tool = create_web_fetch_tool()
            result = await tool.ainvoke({"url": "https://example.com"})

        assert "Tavily 提取的页面内容" in result
        assert "tavily_fallback" in result
        fake_tavily.extract.assert_called_once()

    @pytest.mark.asyncio
    async def test_falls_back_when_firecrawl_raises(self, monkeypatch):
        """Firecrawl 报错（如额度）时自动回退 Tavily。"""
        monkeypatch.setattr("app.config.settings.firecrawl_enabled", True)
        fake_firecrawl = MagicMock()
        fake_firecrawl.scrape_url.side_effect = Exception("429 quota exceeded")

        fake_tavily = MagicMock()
        fake_tavily.extract.return_value = {"results": [{"raw_content": "备用抓取内容"}]}

        with (
            patch("app.tools.firecrawl_tool._get_firecrawl_client", return_value=fake_firecrawl),
            patch("tavily.TavilyClient", return_value=fake_tavily),
        ):
            tool = create_web_fetch_tool()
            result = await tool.ainvoke({"url": "https://example.com"})

        assert "备用抓取内容" in result
        assert "tavily_fallback" in result

    @pytest.mark.asyncio
    async def test_all_sources_unavailable_returns_error(self, monkeypatch):
        """Firecrawl 禁用 + Tavily 空 + 本地直抓 + playwright 全失败 → 返回明确错误。"""
        monkeypatch.setattr("app.config.settings.firecrawl_enabled", False)
        fake_tavily = MagicMock()
        fake_tavily.extract.return_value = {"results": []}

        with (
            patch("tavily.TavilyClient", return_value=fake_tavily),
            patch("httpx.get", side_effect=Exception("network error")),
            patch("playwright.async_api.async_playwright", side_effect=Exception("browser unavailable")),
        ):
            tool = create_web_fetch_tool()
            result = await tool.ainvoke({"url": "https://example.com"})

        assert "未能提取" in result

    @pytest.mark.asyncio
    async def test_local_httpx_fallback_used_when_tavily_empty(self, monkeypatch):
        """Tavily 空结果时本地 httpx 直抓兜底成功。"""
        monkeypatch.setattr("app.config.settings.firecrawl_enabled", False)
        fake_tavily = MagicMock()
        fake_tavily.extract.return_value = {"results": []}

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.text = "<html><body><h1>Example Domain</h1><p>This domain is for documentation.</p></body></html>"

        with (
            patch("tavily.TavilyClient", return_value=fake_tavily),
            patch("httpx.get", return_value=fake_resp),
        ):
            tool = create_web_fetch_tool()
            result = await tool.ainvoke({"url": "https://example.com"})

        assert "Example Domain" in result
        assert "local_fetch" in result
