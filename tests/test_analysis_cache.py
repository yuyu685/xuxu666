"""分析结果缓存（R4.1）单元测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.analysis_cache import cache_key, find_cached_report


def _report(id, competitors, created_dt):
    from app.models.report import Report

    return Report(
        id=id,
        task_id=None,
        title="test",
        content="",
        created_at=created_dt,
        structured_data={
            "pricing_analysis": [
                {"competitor_name": c} for c in competitors
            ]
        },
    )


class TestCacheKey:
    def test_key_sorted_names_and_focus(self):
        k1 = cache_key([{"name": "Figma"}, {"name": "Canva"}], "定价对比")
        k2 = cache_key([{"name": "Canva"}, {"name": "Figma"}], "定价对比")
        assert k1 == k2  # 顺序无关


class TestFindCachedReport:
    def _setup_factory(self, reports):
        fake_session = MagicMock()
        fake_session.__aenter__ = AsyncMock(return_value=fake_session)
        fake_session.__aexit__ = AsyncMock(return_value=False)
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = reports
        fake_session.execute = AsyncMock(return_value=result_mock)
        fake_factory = MagicMock(return_value=fake_session)
        return fake_factory

    @pytest.mark.asyncio
    async def test_hit_when_same_competitors_recent(self, monkeypatch):
        """相同竞品集合的近期报告命中缓存。"""
        now = datetime.now(timezone.utc)
        recent = _report("r-1", ["Figma", "Canva"], now - timedelta(hours=1))
        factory = self._setup_factory([recent])

        monkeypatch.setattr("app.config.settings.analysis_cache_hours", 24)
        with patch("app.database.async_session_factory", factory):
            result = await find_cached_report(
                [{"name": "Figma", "url": ""}, {"name": "Canva", "url": ""}],
                "定价对比",
            )

        assert result is not None
        assert result["report_id"] == "r-1"

    @pytest.mark.asyncio
    async def test_miss_when_old_report(self, monkeypatch):
        """过期报告不命中。"""
        now = datetime.now(timezone.utc)
        old = _report("r-old", ["Figma"], now - timedelta(hours=48))
        factory = self._setup_factory([old])

        monkeypatch.setattr("app.config.settings.analysis_cache_hours", 24)
        with patch("app.database.async_session_factory", factory):
            result = await find_cached_report([{"name": "Figma", "url": ""}], "定价对比")

        assert result is None

    @pytest.mark.asyncio
    async def test_miss_when_different_competitors(self, monkeypatch):
        """不同竞品集合不命中。"""
        now = datetime.now(timezone.utc)
        recent = _report("r-other", ["Airtable"], now - timedelta(hours=1))
        factory = self._setup_factory([recent])

        monkeypatch.setattr("app.config.settings.analysis_cache_hours", 24)
        with patch("app.database.async_session_factory", factory):
            result = await find_cached_report([{"name": "Figma", "url": ""}], "定价对比")

        assert result is None

    @pytest.mark.asyncio
    async def test_cache_disabled_when_hours_zero(self, monkeypatch):
        """analysis_cache_hours=0 时禁用缓存。"""
        monkeypatch.setattr("app.config.settings.analysis_cache_hours", 0)
        with patch("app.database.async_session_factory") as factory:
            result = await find_cached_report([{"name": "Figma", "url": ""}], "定价对比")

        assert result is None
        factory.assert_not_called()
